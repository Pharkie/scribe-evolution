#!/usr/bin/env python3
"""
Build firmware releases for distribution.

    python3 scripts/bin/build_firmware_release.py [--env a,b] [--dry-run]
                                                  [--keep-temp]

What it does:
1. Copies the project into a temporary folder. Your working tree, and your
   private src/config/device_config.h, are never modified or moved.
2. Writes a cleaned device_config.h into that copy: every string value is
   replaced by a YOUR_* placeholder (scripts/lib/config_cleaner.py), and the
   run stops before building if anything that looks like a secret is left.
3. Builds the firmware and the LittleFS image there, for each release env.
4. Writes firmware/<env>/ in your project: firmware.bin, bootloader.bin,
   partitions.bin, littlefs.bin, a README, and scribe-<env>-complete.bin, one
   image flashed at 0x0.

Release envs come from [release] envs in platformio.ini (the PCB only);
--env overrides them, e.g. --env c3-4mb-prod. --dry-run prints the flash
layout it would merge for each env and builds nothing.

Every address in the merged image is read from the env's partition table, not
assumed. If the table has an OTA data partition, boot_app0.bin is merged at
its offset, as PlatformIO's own upload does.
"""

import argparse
import configparser
import csv
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Add scripts root to path for importing lib modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# pylint: disable=wrong-import-position
from lib.config_cleaner import clean_secrets_from_content

ROOT = Path(__file__).resolve().parents[2]
SECRETS_PATH = Path("src/config/device_config.h")
EXAMPLE_PATH = Path("src/config/device_config.h.example")

# Not copied into the build copy. device_config.h* is handled separately.
COPY_IGNORE = {
    ".git",
    ".pio",
    ".venv",
    ".claude",
    "node_modules",
    "data",
    "firmware",
    "__pycache__",
    "compile_commands.json",
    "platformio_override.ini",
}


def log(message, level="INFO"):
    """Simple logging function."""
    print(f"[{level}] {message}")


def fatal_error(message, code=1):
    """Log error and exit consistently."""
    log(message, "ERROR")
    raise SystemExit(code)


# ---------------------------------------------------------------------------
# platformio.ini and partition tables
# ---------------------------------------------------------------------------


def load_ini(ini_path):
    """Parse platformio.ini without interpolation (PlatformIO's ${} stays)."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    with open(ini_path, "r", encoding="utf-8") as f:
        parser.read_file(f)
    return parser


def resolve_option(parser, environment, option):
    """Return `option` for an env, following its `extends` chain.

    Fails if the option is not set anywhere on the chain (no silent default).
    """
    pending = [f"env:{environment}"]
    seen = set()
    while pending:
        section = pending.pop(0)
        if section in seen:
            continue
        seen.add(section)
        if not parser.has_section(section):
            fatal_error(f"platformio.ini has no [{section}]")
        if parser.has_option(section, option):
            return parser.get(section, option).strip()
        if parser.has_option(section, "extends"):
            for parent in parser.get(section, "extends").replace(
                "\n", ","
            ).split(","):
                if parent.strip():
                    pending.append(parent.strip())
    return fatal_error(
        f"'{option}' is not set for env {environment} or anything it extends"
    )


def release_environments(parser):
    """Envs listed in [release] envs."""
    if not parser.has_option("release", "envs"):
        fatal_error("platformio.ini needs a [release] section with 'envs ='")
    envs = [e.strip() for e in parser.get("release", "envs").split(",")]
    return [e for e in envs if e]


def read_partitions(csv_path):
    """Return the partition table as a list of dicts, in file order."""
    rows = []
    with csv_path.open("r", encoding="utf-8") as f:
        for row in csv.reader(f):
            if not row or row[0].strip().startswith("#"):
                continue
            row = [c.strip() for c in row]
            if len(row) < 5:
                fatal_error(f"Bad partition row in {csv_path}: {row}")
            rows.append(
                {
                    "name": row[0],
                    "type": row[1],
                    "subtype": row[2],
                    "offset": int(row[3], 0),
                    "size": int(row[4], 0),
                }
            )
    if not rows:
        fatal_error(f"No partitions found in {csv_path}")
    return rows


def flash_size_from_partitions(rows):
    """Flash size in MB: the end of the last partition, which these tables
    fill exactly (4MB and 8MB tables here)."""
    end = max(r["offset"] + r["size"] for r in rows)
    megabytes = end // (1024 * 1024)
    if end % (1024 * 1024) or megabytes not in (2, 4, 8, 16, 32):
        fatal_error(
            f"Partition table ends at {hex(end)}, which is not a whole "
            "flash size; refusing to guess"
        )
    return f"{megabytes}MB"


def boot_app0_path():
    """boot_app0.bin from the Arduino framework package."""
    core_dir = Path(
        os.environ.get("PLATFORMIO_CORE_DIR", str(Path.home() / ".platformio"))
    )
    path = (
        core_dir
        / "packages"
        / "framework-arduinoespressif32"
        / "tools"
        / "partitions"
        / "boot_app0.bin"
    )
    if not path.exists():
        fatal_error(f"boot_app0.bin not found at {path}")
    return path


def plan_merge(parser, environment, build_dir):
    """Work out the merged image layout for an env, from the partition table.

    Returns a dict: chip, flash_size, and `parts`, a list of
    (offset, Path, label) in address order.
    """
    if environment.startswith(("c3-", "s3-")):
        chip = "esp32c3" if environment.startswith("c3-") else "esp32s3"
        bootloader_offset = 0x0
    else:
        chip = "esp32"
        bootloader_offset = 0x1000

    partitions_name = resolve_option(parser, environment, "board_build.partitions")
    partitions_csv = ROOT / partitions_name
    if not partitions_csv.exists():
        fatal_error(f"{partitions_csv} not found")
    rows = read_partitions(partitions_csv)

    apps = [r for r in rows if r["type"] == "app"]
    if not apps:
        fatal_error(f"No app partition in {partitions_csv}")
    app = apps[0]  # factory, or ota_0: the slot the bootloader tries first

    # The ini's own upload offset must agree with the table.
    ini_offset = int(
        resolve_option(parser, environment, "board_upload.offset_address"), 0
    )
    if ini_offset != app["offset"]:
        fatal_error(
            f"{environment}: board_upload.offset_address {hex(ini_offset)} "
            f"does not match the app partition at {hex(app['offset'])} in "
            f"{partitions_csv.name}"
        )

    # LittleFS lives in the partition NAMED littlefs. Its subtype is "spiffs":
    # that is how ESP-IDF marks any filesystem partition, LittleFS included.
    filesystems = [r for r in rows if r["name"].lower() == "littlefs"]
    if len(filesystems) != 1:
        fatal_error(
            f"{partitions_csv.name} needs exactly one partition named 'littlefs'"
        )

    parts = [
        (bootloader_offset, build_dir / "bootloader.bin", "bootloader"),
        (0x8000, build_dir / "partitions.bin", "partition table"),
    ]
    otadata = [r for r in rows if r["type"] == "data" and r["subtype"] == "ota"]
    if otadata:
        parts.append((otadata[0]["offset"], boot_app0_path(), "boot_app0 (otadata)"))
    parts.append((app["offset"], build_dir / "firmware.bin", f"app ({app['name']})"))
    parts.append(
        (filesystems[0]["offset"], build_dir / "littlefs.bin", "littlefs")
    )
    parts.sort(key=lambda p: p[0])

    return {
        "chip": chip,
        "flash_size": flash_size_from_partitions(rows),
        "partitions_csv": partitions_csv,
        "parts": parts,
    }


def print_plan(environment, plan):
    log(
        f"{environment}: {plan['chip']}, {plan['flash_size']} flash, "
        f"table {plan['partitions_csv'].name}"
    )
    for offset, path, label in plan["parts"]:
        print(f"    {hex(offset):>10}  {label:<20} {path.name}")


# ---------------------------------------------------------------------------
# Build copy
# ---------------------------------------------------------------------------


def make_build_copy():
    """Copy the project to a temp folder with a cleaned device_config.h.

    Reads (never writes) your private device_config.h. Returns the copy's path.
    """
    secrets = ROOT / SECRETS_PATH
    source = secrets if secrets.exists() else ROOT / EXAMPLE_PATH
    if not source.exists():
        fatal_error(f"Neither {SECRETS_PATH} nor {EXAMPLE_PATH} exists")

    # Clean first: if a secret survives, stop before copying anything.
    cleaned = clean_secrets_from_content(source.read_text(encoding="utf-8"))

    tmp = Path(tempfile.mkdtemp(prefix="scribe-release-"))

    def ignore(directory, names):
        skip = {n for n in names if n in COPY_IGNORE}
        if Path(directory).resolve() == (ROOT / "src" / "config").resolve():
            skip |= {n for n in names if n.startswith("device_config.h")}
        return skip

    shutil.copytree(ROOT, tmp, ignore=ignore, dirs_exist_ok=True)
    (tmp / SECRETS_PATH).write_text(cleaned, encoding="utf-8")
    if (ROOT / "node_modules").exists():
        os.symlink(ROOT / "node_modules", tmp / "node_modules")
    log(f"Build copy with a cleaned device_config.h: {tmp}", "SUCCESS")
    return tmp


def run_pio(work_dir, args):
    """Run pio in the build copy; show its output only on failure."""
    result = subprocess.run(
        ["pio", "run", *args],
        cwd=work_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        log(f"pio run {' '.join(args)} failed ({result.returncode})", "ERROR")
        print(result.stdout[-4000:])
        print(result.stderr[-4000:])
        return False
    return True


def build_environment(work_dir, parser, environment):
    """Build firmware and filesystem in the copy, then package the outputs."""
    log(f"Building {environment} (firmware, then filesystem)...")
    if not run_pio(work_dir, ["-e", environment]):
        return False
    if not run_pio(work_dir, ["-e", environment, "--target", "buildfs"]):
        return False

    build_dir = work_dir / ".pio" / "build" / environment
    plan = plan_merge(parser, environment, build_dir)
    for _, path, _ in plan["parts"]:
        if not path.exists():
            log(f"Missing build output: {path}", "ERROR")
            return False

    out_dir = ROOT / "firmware" / environment
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in ("firmware.bin", "bootloader.bin", "partitions.bin", "littlefs.bin"):
        shutil.copy2(build_dir / name, out_dir / name)

    merged = out_dir / f"scribe-{environment}-complete.bin"
    command = [
        "esptool",
        "--chip",
        plan["chip"],
        "merge-bin",
        "-o",
        str(merged),
        # Keep what the build wrote into the bootloader header (qio on the
        # PCB, dio on the C3) instead of forcing one mode.
        "--flash-mode",
        "keep",
        "--flash-freq",
        "keep",
        "--flash-size",
        plan["flash_size"],
    ]
    for offset, path, _ in plan["parts"]:
        command += [hex(offset), str(path)]

    print_plan(environment, plan)
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        log(f"esptool merge-bin failed:\n{result.stdout}\n{result.stderr}", "ERROR")
        return False
    log(f"Created {merged} ({merged.stat().st_size / 1024:.1f} KB)", "SUCCESS")
    return True


def create_release_info(environments):
    """Write firmware/<env>/README.md from scripts/templates/firmware_readme.md."""
    import datetime

    template_path = ROOT / "scripts" / "templates" / "firmware_readme.md"
    template = template_path.read_text(encoding="utf-8")
    build_date = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for environment in environments:
        info = template.format(build_date=build_date, environment=environment)
        (ROOT / "firmware" / environment / "README.md").write_text(
            info, encoding="utf-8"
        )
        log(f"Created firmware/{environment}/README.md", "SUCCESS")


def main():
    """Main build process."""
    argp = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    argp.add_argument("--env", help="comma-separated envs; default [release] envs")
    argp.add_argument("--dry-run", action="store_true", help="print the merge layout, build nothing")
    argp.add_argument("--keep-temp", action="store_true", help="keep the build copy")
    args = argp.parse_args()

    ini_path = ROOT / "platformio.ini"
    if not ini_path.exists():
        fatal_error("platformio.ini not found")
    parser = load_ini(ini_path)

    if args.env:
        environments = [e.strip() for e in args.env.split(",") if e.strip()]
    else:
        environments = release_environments(parser)
    log(f"Release envs: {', '.join(environments)}")

    if args.dry_run:
        for environment in environments:
            build_dir = ROOT / ".pio" / "build" / environment
            print_plan(environment, plan_merge(parser, environment, build_dir))
        return

    work_dir = make_build_copy()
    success = True
    try:
        for environment in environments:
            if not build_environment(work_dir, parser, environment):
                success = False
                break
        if success:
            create_release_info(environments)
    finally:
        if args.keep_temp:
            log(f"Build copy kept at {work_dir}")
        else:
            shutil.rmtree(work_dir, ignore_errors=True)

    if not success:
        fatal_error("Firmware release build failed")
    log("Firmware release build completed. Files are in firmware/", "SUCCESS")


if __name__ == "__main__":
    main()
