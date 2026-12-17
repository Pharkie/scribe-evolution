# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Reproduce the distinct commissioning images with minimal binary fixtures."""
import os
import sys
from types import SimpleNamespace
from unittest.mock import patch
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from check_bench_image import check_image
from flash_bench_trace import flash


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

    def test_paper_only_is_not_a_lid_trace(self):
        paper = SAVED + b"READ PAPER\x00"
        with self.assertRaises(ValueError):
            check_image(paper, ["trace"])
        check_image(paper + b"READ LID\x00", ["rocker", "host", "trace"])

    def test_changed_artifact_after_queue_wait(self):
        reviewed = check_image(SAVED, ["rocker", "host"])
        check_image(SAVED, ["rocker", "host"], reviewed)
        with self.assertRaises(ValueError):
            check_image(SAVED + b"changed", ["rocker", "host"], reviewed)

    def test_scoped_upload(self):
        image = SAVED + b"READ PAPER\x00READ LID\x00"
        port = SimpleNamespace(vid=0x303a, pid=0x1001, serial_number="ABC", device="/fake")
        calls = []

        def record(args, check):
            self.assertTrue(check)
            self.assertEqual(Path(args[-1]).read_bytes(), image)
            calls.append(args[:-1])

        env = dict(BENCH_USB_SERIAL="abc", BENCH_SHA256=check_image(image, ["trace"]))
        with patch.dict(os.environ, env, clear=True), patch.object(Path, "read_bytes", return_value=image) as reader:
            with self.assertRaises(SystemExit):
                flash(lambda: [port], record)
            os.environ["BENCH_DC"] = "unplugged"
            for ports in ([], [port, port]):
                with self.assertRaises(SystemExit):
                    flash(lambda: ports, record)
            reader.return_value = image + b"changed"
            with self.assertRaises(ValueError):
                flash(lambda: [port], record)
        read_bytes = Path.read_bytes
        with patch.dict(os.environ, env, BENCH_DC="unplugged"), patch.object(
                Path, "read_bytes", autospec=True, side_effect=lambda p:
                image if p.name == "firmware.bin" else read_bytes(p)):
            flash(lambda: [port], record)
        self.assertEqual(calls, [["esptool", "--chip", "esp32s3", "--port", "/fake",
                                  "--baud", "460800", "write-flash", "0x20000"]])

    def test_wrong_file(self):
        for data in (b"", b"\xe9\x00ARM POWER ONLY\x00", PULSE[1:]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check_image(data, ["pulse"])


if __name__ == "__main__":
    unittest.main()
