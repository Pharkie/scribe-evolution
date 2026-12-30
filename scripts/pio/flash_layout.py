#!/usr/bin/env python3
# pylint: disable=undefined-variable
"""
Post script: keep what "pio run -t upload" writes in step with the partition
table.

PlatformIO's Arduino build flashes boot_app0.bin (the OTA data that picks
app0) at a fixed 0xe000, whatever the table says. Here that is inside NVS, the
board's saved settings. It is moved to the table's otadata partition, so an
upload leaves settings alone and boots the app0 it has just written.

The build also fails if any image it would flash overlaps NVS.
"""

import os
import sys

from SCons.Script import COMMAND_LINE_TARGETS  # pylint: disable=import-error

Import("env")  # type: ignore

sys.path.insert(0, os.path.join(env.subst("$PROJECT_DIR"), "scripts"))
# pylint: disable=wrong-import-position
from lib.partitions import data_partition, nvs_overlaps, read_partitions

TARGETS = set(COMMAND_LINE_TARGETS)
FS_TARGETS = {"buildfs", "uploadfs", "uploadfsota"}


def partition_rows():
    path = env.subst("$PARTITIONS_TABLE_CSV")
    return read_partitions(os.path.join(env.subst("$PROJECT_DIR"), path))


def is_boot_app0(path):
    return os.path.basename(env.subst(path)) == "boot_app0.bin"


def move_boot_app0():
    offset = hex(data_partition(partition_rows(), "ota")["offset"])
    images = env["FLASH_EXTRA_IMAGES"]
    if len([i for i in images if is_boot_app0(i[1])]) != 1:
        sys.exit("flash_layout.py: expected one boot_app0.bin in FLASH_EXTRA_IMAGES")
    env.Replace(
        FLASH_EXTRA_IMAGES=[
            (offset if is_boot_app0(path) else start, path) for start, path in images
        ]
    )
    # PlatformIO has already copied the old address into the esptool command
    # ("uploadfs" writes the filesystem image only, so has no copy).
    if "uploadfs" in TARGETS:
        return
    flags = list(env["UPLOADERFLAGS"])
    found = [i for i, flag in enumerate(flags) if is_boot_app0(str(flag))]
    if len(found) != 1:
        sys.exit("flash_layout.py: expected one boot_app0.bin in UPLOADERFLAGS")
    flags[found[0] - 1] = offset
    env.Replace(UPLOADERFLAGS=flags)


def flashed_images():
    """(offset, path) for everything this command builds to be flashed."""
    if TARGETS & FS_TARGETS:
        return [(env["FS_START"], env.subst("$BUILD_DIR/${ESP32_FS_IMAGE_NAME}.bin"))]
    images = [(int(start, 0), env.subst(path)) for start, path in env["FLASH_EXTRA_IMAGES"]]
    app = int(env.subst("$ESP32_APP_OFFSET"), 0)
    return images + [(app, env.subst("$BUILD_DIR/${PROGNAME}.bin"))]


def check_nvs(source, target, env):  # pylint: disable=unused-argument,redefined-outer-name
    problems = nvs_overlaps(partition_rows(), flashed_images())
    for problem in problems:
        sys.stderr.write(f"Error: {problem}\n")
    return 1 if problems else 0


# "-t nobuild" loads no framework, so there are no extra images to move or check.
if "nobuild" not in TARGETS:
    if env.subst("$UPLOAD_PROTOCOL") != "esptool":
        sys.exit("flash_layout.py: only the esptool upload protocol is supported")
    move_boot_app0()

    # Run once the images exist: after a plain build, and before any upload.
    check = env.Alias(
        "check_nvs",
        [path for _, path in flashed_images()],
        env.VerboseAction(check_nvs, "Checking flashed images against NVS"),
    )
    env.AlwaysBuild(check)
    if TARGETS & FS_TARGETS:
        env.Depends(["buildfs", "uploadfs", "uploadfsota"], check)
    else:
        env.Depends(["buildprog", "upload"], check)
        env.Default(check)
