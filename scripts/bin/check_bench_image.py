# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Offline mismatch check for the isolated A4L bench app. Never opens serial."""
import argparse
import hashlib
from pathlib import Path


# Check command literals in the actual app, even when the build directory was
# reused. Presence cannot prove that a handler works or is enabled at runtime.
MODES = {
    "pulse": (b"ARM POWER ONLY",),
    "manual": (b"ARM MANUAL",),
    "rocker": (b"STARTUP ON", b"STARTUP OFF"),
    "trace": (b"READ PAPER", b"READ LID"),
    "host": (b"ARM ONE LINE",),
}


def check_image(image, goals, expected_hash=None):
    digest = hashlib.sha256(image).hexdigest()
    if expected_hash is not None and digest != expected_hash:
        raise ValueError("App differs from the reviewed build")
    if not image.startswith(b"\xe9") or b"RAIL %s enable_pad=" not in image:
        raise ValueError("Unrecognised bench app")
    missing = [mode for mode in goals if any(
        command + b"\0" not in image for command in MODES[mode])]
    if missing:
        raise ValueError("Missing command literals for " + ", ".join(missing))
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("goals", nargs="+", choices=MODES)
    parser.add_argument("--sha256", help="Reject a changed app before writing")
    args = parser.parse_args()
    try:
        digest = check_image(args.image.read_bytes(), args.goals, args.sha256)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("Bench command literals present for", ", ".join(args.goals))
    print("File SHA256", digest)
    print("Offline only. Installation, settings and physical output are unverified.")


if __name__ == "__main__":
    main()
