# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Reproduce the distinct commissioning images with minimal binary fixtures."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from check_bench_image import check_image


PULSE = b"\xe9\x00RAIL %s enable_pad=%d\x00ARM POWER ONLY\x00"
LINE = PULSE + b"ARM ONE LINE\x00"
MANUAL = LINE + b"ARM MANUAL\x00"
SAVED = MANUAL + b"STARTUP ON\x00STARTUP OFF\x00"


class BenchImageTest(unittest.TestCase):
    def test_power_pulse_does_not_meet_paper_goals(self):
        check_image(PULSE, ["pulse"])
        for goal in ("manual", "rocker", "host"):
            with self.subTest(goal=goal), self.assertRaises(ValueError):
                check_image(PULSE, [goal])

    def test_host_does_not_imply_manual_or_saved_power(self):
        check_image(LINE, ["host"])
        with self.assertRaises(ValueError):
            check_image(LINE, ["manual", "host"])
        check_image(MANUAL, ["manual", "host"])
        with self.assertRaises(ValueError):
            check_image(MANUAL, ["rocker", "host"])

    def test_saved_power_needs_both_commands(self):
        check_image(SAVED, ["rocker", "host"])
        with self.assertRaises(ValueError):
            check_image(MANUAL + b"STARTUP ON\x00STARTUP OFFSET\x00", ["rocker"])

    def test_changed_artifact_after_queue_wait(self):
        reviewed = check_image(SAVED, ["rocker", "host"])
        check_image(SAVED, ["rocker", "host"], reviewed)
        with self.assertRaises(ValueError):
            check_image(SAVED + b"changed", ["rocker", "host"], reviewed)

    def test_wrong_file(self):
        for data in (b"", b"\xe9\x00ARM POWER ONLY\x00", PULSE[1:]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check_image(data, ["pulse"])


if __name__ == "__main__":
    unittest.main()
