# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Offline reference model for docs/mqtt-receipts.md. No transport or device."""
import hashlib
import unittest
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


if __name__ == "__main__":
    unittest.main()
