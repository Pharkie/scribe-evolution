# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Offline reference model for docs/mqtt-receipts.md. No transport or device."""
import hashlib
import random
import subprocess
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

TERMINAL = {"sent", "failed", "full", "conflict"}


class Receiver:
    def __init__(self):
        self.records = {}
        self.jobs = []

    def receive(self, key, data, now=0, *, held=False, retained=False, duplicate=False):
        if retained or duplicate:
            return None
        for old, (_, state, at) in list(self.records.items()):
            if state in TERMINAL and now - at >= 60:
                del self.records[old]
        digest = hashlib.sha256(data).digest()
        if key in self.records:
            previous, state, _ = self.records[key]
            return state if previous == digest else "conflict"
        if len(self.records) >= 16:
            return None
        state = "full"
        if len(self.jobs) < 8:
            self.jobs.append(key)
            state = "held" if held else "accepted"
        self.records[key] = digest, state, now
        return state

    def finish(self, now, *, failed=False):
        key = self.jobs.pop(0)
        self.records[key] = self.records[key][0], "failed" if failed else "sent", now
        return key


class Sender:
    def __init__(self, online=True):
        self.key = ("sender", uuid4())
        self.target = "receiver"
        self.state = "pending" if online else "offline"
        self.transmissions = int(online)

    def tick(self, elapsed):
        if elapsed >= 10 and self.state == "pending":
            self.state = "unconfirmed"

    def receipt(self, key, source, state):
        if key != self.key or source != self.target or self.state in TERMINAL | {"offline"}:
            return
        if state in TERMINAL or state == "held" or (
            state == "accepted" and self.state in {"pending", "unconfirmed"}
        ):
            self.state = state


class Receipts(unittest.TestCase):
    def test_no_automatic_retry_or_false_delivery(self):
        for online in (False, True):
            sender = Sender(online)
            sender.receipt(sender.key, "other", "sent")
            sender.receipt(Sender().key, sender.target, "sent")
            sender.tick(10)
            self.assertEqual(sender.state, "unconfirmed" if online else "offline")
            for state in ("held", "accepted", "sent", "held", "failed"):
                sender.receipt(sender.key, sender.target, state)
            self.assertEqual(sender.state, "sent" if online else "offline")
            self.assertEqual(sender.transmissions, int(online))

    def test_simultaneous_jobs_and_lost_receipts(self):
        receiver = Receiver()
        keys = [Sender().key for _ in range(9)]
        for key in keys[:8]:
            self.assertEqual(receiver.receive(key, b"slip", held=True), "held")
        self.assertEqual(receiver.receive(keys[8], b"slip"), "full")
        self.assertEqual(receiver.receive(keys[0], b"changed"), "conflict")
        for i, key in enumerate(keys[:8]):
            self.assertEqual(receiver.finish(i, failed=i == 7), key)
            self.assertEqual(receiver.receive(key, b"slip", i), "failed" if i == 7 else "sent")
        self.assertEqual(receiver.receive(keys[8], b"slip", 9), "full")
        self.assertFalse(receiver.jobs)

    def test_replay_filters_and_bounded_memory(self):
        receiver = Receiver()
        key = Sender().key
        self.assertIsNone(receiver.receive(key, b"x", retained=True))
        self.assertIsNone(receiver.receive(key, b"x", duplicate=True))
        self.assertFalse(receiver.jobs)
        for _ in range(16):
            receiver.receive(Sender().key, b"x")
        self.assertIsNone(receiver.receive(key, b"x", 59))
        self.assertEqual(receiver.receive(key, b"x", 60), "full")
        self.assertEqual(len(receiver.jobs), 8)
        self.assertEqual(len(receiver.records), 9)

    def test_firmware_agrees_with_the_model(self):
        """The same random scenarios through this model and receipt_protocol.h."""
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "receipts"
            source = Path(__file__).with_suffix(".cpp")
            subprocess.run(["c++", "-std=c++11", source, "-o", binary], check=True)
            seen = set()
            for seed in range(200):
                commands, expected = scenario(random.Random(seed))
                run = subprocess.run([binary, "--replay"], input="\n".join(commands),
                                     capture_output=True, text=True, check=True)
                answers = run.stdout.splitlines()
                self.assertEqual(len(answers), len(expected))
                for at, (got, want) in enumerate(zip(answers, expected)):
                    self.assertEqual(got, want, f"seed {seed}: {commands[:at + 1]}")
                seen.update(line.split()[0] for line in expected)
            # Every state was reached, so agreement means something
            self.assertLessEqual(TERMINAL | {"none", "accepted", "held", "pending", "unconfirmed", "offline"}, seen)


def scenario(rng):
    """Commands for mqtt_receipts.cpp --replay, and what the model answers."""
    commands, expected = [], []
    receiver, now = Receiver(), 0
    for _ in range(120):
        now += rng.choice((0, 1, 5, 20))
        if receiver.jobs and rng.random() < 0.3:
            sent = rng.random() < 0.7
            key = receiver.finish(now, failed=not sent)
            commands.append(f"finish {int(sent)} {now * 1000}")
            state = receiver.records[key][1]
        else:
            key, content = rng.randrange(30), rng.choice((1, 1, 1, 2))
            held, retained, duplicate = (rng.random() < chance for chance in (0.3, 0.05, 0.05))
            state = receiver.receive(key, bytes([content]), now, held=held, retained=retained, duplicate=duplicate)
            commands.append(f"recv {key} {content} {held:d} {retained:d} {duplicate:d} {now * 1000}")
        expected.append(f"{state or 'none'} {len(receiver.jobs)}")
    for _ in range(20):
        online = rng.random() < 0.8
        sender = Sender(online)
        commands.append(f"send {online:d}")
        expected.append(str(sender.transmissions))
        for _ in range(6):
            if rng.random() < 0.3:
                elapsed = rng.choice((0, 9, 10, 11))
                sender.tick(elapsed)
                commands.append(f"tick {elapsed * 1000}")
            else:
                own, right = rng.random() < 0.9, rng.random() < 0.9
                state = rng.choice(sorted(TERMINAL | {"accepted", "held"}))
                sender.receipt(sender.key if own else Sender().key, sender.target if right else "other", state)
                commands.append(f"receipt {own:d} {right:d} {state}")
            expected.append(sender.state)
    return commands, expected


if __name__ == "__main__":
    unittest.main()
