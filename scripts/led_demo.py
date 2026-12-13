"""Play one pass of the USB LED region demo on a Scribe Evolution dev board."""
import argparse
import time

import serial

parser = argparse.ArgumentParser()
parser.add_argument("port", help="USB serial device, e.g. /dev/cu.usbmodem…")
args = parser.parse_args()
with serial.Serial(port=None, baudrate=115200, timeout=0.25, write_timeout=2) as usb:
    usb.dtr = usb.rts = False
    usb.port = args.port
    usb.open()
    usb.reset_input_buffer()
    usb.write(b"\nLEDDEMO\n")
    deadline = time.monotonic() + 65
    steps = 0
    while time.monotonic() < deadline:
        line = usb.readline().decode(errors="replace")
        if "LEDDEMO " not in line:
            continue
        event = line.split("LEDDEMO ", 1)[1].strip()
        print(event, flush=True)
        if "could not start" in event:
            raise SystemExit(1)
        if "complete" in event:
            if steps != 6:
                raise SystemExit("Incomplete sequence")
            break
        if "pixels" in event:
            steps += 1
    else:
        raise SystemExit("Timed out waiting for the demo to finish")
