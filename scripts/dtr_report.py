# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Read one saved DTRTRACE or equivalent analyser export. No device access."""
import argparse
from pathlib import Path


def report(text, stopped_us=None):
    events = []
    complete = False
    for line in text.splitlines():
        if line.startswith("DTRTRACE INVALID"):
            raise ValueError("overflow or invalid capture")
        if line == "DTRTRACE complete":
            if complete:
                raise ValueError("supply one capture at a time")
            complete = True
        if not line.startswith("DTR,"):
            continue
        _, stamp, level, label = line.split(",")
        stamp, level = int(stamp), int(level)
        if complete or level not in (0, 1) or stamp < 0 or (events and stamp < events[-1][0]):
            raise ValueError("invalid sample or time order")
        if events and ((events[-1][1] != level) != (label == "edge")):
            raise ValueError("missed or inconsistent edge")
        events.append((stamp, level, label))
    if (not complete or len(events) < 2 or events[0][2] != "start"
            or events[-1][2] != "end" or events[0][0] != 0):
        raise ValueError("incomplete capture")
    if stopped_us is not None and not 0 <= stopped_us <= events[-1][0]:
        raise ValueError("paper stop outside capture")
    tx = [t for t, _, label in events if label == "tx_end"]
    if len(tx) > 1:
        raise ValueError("use one slip per capture")
    rows = ["time_ms,level,event,ms_from_last_byte,ms_from_paper_stop"]
    for t, level, label in events:
        delta = lambda ref: "" if ref is None else f"{(t-ref)/1000:.3f}"
        rows.append(f"{t/1000:.3f},{level},{label},{delta(tx[0] if tx else None)},{delta(stopped_us)}")
    return "\n".join(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--paper-stop-us", type=int, help="Observed stop in the same time base")
    args = parser.parse_args()
    try:
        print(report(args.capture.read_text(), args.paper_stop_us))
    except ValueError as exc:
        parser.error(str(exc))
