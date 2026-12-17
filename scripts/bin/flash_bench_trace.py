# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""App-only upload for the supervised RevA trace diagnostic. Disconnect DC first."""
import os
from pathlib import Path
import subprocess
import tempfile

from check_bench_image import check_image


def flash(comports, run):
    if os.environ.get("BENCH_DC") != "unplugged":
        raise SystemExit("Disconnect DC and confirm before submitting the flash")
    serial = os.environ["BENCH_USB_SERIAL"].strip().upper()
    if not serial:
        raise SystemExit("Expected a specific USB serial number")
    image = Path(".pio/build/rev-a-one-line/firmware.bin").read_bytes()
    digest = check_image(image, ["rocker", "host", "trace"], os.environ["BENCH_SHA256"])
    if len(image) > 0x280000:
        raise SystemExit("Image exceeds the verified RevA app partition")
    # Pass the exact bytes checked after the queue wait, even if a later
    # build replaces the source path while esptool is opening the port.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "trace.bin"
        path.write_bytes(image)
        ports = [p.device for p in comports()
                 if (p.vid, p.pid, (p.serial_number or "").upper()) == (0x303A, 0x1001, serial)]
        if len(ports) != 1:
            raise SystemExit("Expected exactly one matching RevA USB device")
        print("Verified trace image", digest, flush=True)
        run(["esptool", "--chip", "esp32s3", "--port", ports[0],
                        "--baud", "460800", "write-flash", "0x20000", str(path)], check=True)


if __name__ == "__main__":
    from serial.tools.list_ports import comports
    flash(comports, subprocess.run)
