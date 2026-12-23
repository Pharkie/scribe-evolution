"""Stable workload descriptions (RUN_KEY) and sizes (RUN_SIZE) for the shared Mac queue."""
import argparse
import os
from pathlib import Path
import re
import sys


# Sizes the queue understands: light (under 2 min), medium (2 to 10), heavy (over 10).
# Evidence is ~/.claude/machine-load/history.jsonl, project "scribe", read 17 Dec 2026.
# Runs before 17 Dec carry no key or command, so these are attributed by duration; a case
# with no row here has too little history, so no RUN_SIZE is set and the queue estimates
# it from that key's last 5 runs (else light), and a run that outgrows its size grows.
PIO_SIZES = {
    "clean": "medium",  # 1 measured clean s3-pcb-dev run, 124 s at load 98 (so a quiet Mac is nearer 2 min than 10); earlier unkeyed pio runs 38 to 114 s
    # No incremental run is measured. Light is inferred: 16 earlier pio builds with objects present
    # (bench and holder runs) took 2 to 114 s, median 9 s, and an incremental build only
    # relinks after the 124 s clean build. If wrong, the run grows to medium at 2 min and
    # `queue report` shows it at the Monday check.
    "objects": "light",
    # "upload" and "uploadfs" add a flash write of well under a minute to the build: an
    # "upload" with objects is light, with a clean tree it is a clean build. uploadfs
    # alone compiles nothing, so it is light (no recorded scribe uploadfs runs: reasoned,
    # not measured; the queue grows a run that proves longer).
}
MODEL_SIZES = {
    # 87 unkeyed scribe builds of 10 min or more (median 21 min, max 61 min) and no other
    # scribe command runs that long; enclosure/build.md says a full run executes every
    # geometry check even on a warm cache, so shapes or no-shapes does not split it.
    "all full": "heavy",
    # --only and --fast: nothing separates their runs in the history yet. Unset.
}


def _pio_modes_targets(args, default_env, build_dir):
    key = pio_key(args, default_env, build_dir)
    _, modes, targets = key.split(" ")
    return modes.split(","), targets.split(",")


def pio_size(args, default_env, build_dir):
    """RUN_SIZE for a pio run, or None when history is too thin to say."""
    modes, targets = _pio_modes_targets(args, default_env, build_dir)
    if targets == ["uploadfs"]:
        return "light"  # no firmware compile, only the web image and the flash write
    sizes = {PIO_SIZES["objects" if m.endswith("+objects") else "clean"] for m in modes}
    order = ["light", "medium", "heavy"]
    return max(sizes, key=order.index)


def model_size(args, root):
    key = model_key(args, root)
    for case, size in MODEL_SIZES.items():
        if key.startswith("model " + case + " "):
            return size
    return None


def pio_key(args, default_env, build_dir):
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("-e", "--environment", action="append")
    parser.add_argument("-t", "--target", action="append")
    options, _ = parser.parse_known_args(args)
    envs = options.environment or [default_env]
    targets = sorted(set(options.target or ["buildprog"]) - {"monitor"}) or ["buildprog"]
    # The first SCons child holds one place for all selected environments.
    # Object files survive ordinary incremental builds and disappear on clean.
    modes = []
    for name in envs:
        src = Path(build_dir) / name / "src"
        modes.append(name + ("+objects" if any(src.rglob("*.o")) else "+clean"))
    return "pio " + ",".join(modes) + " " + ",".join(targets)


def pio_jobs(args, cores):
    """scons's job count for a build told QUEUE_CORES=cores, or None to leave pio's."""
    if cores is None:
        return None
    if not (cores.isascii() and cores.isdigit() and int(cores) > 0):
        raise ValueError(f"QUEUE_CORES is not a positive whole number: {cores!r}")
    # The person's own -j wins: "-j 3", "-j3", "-vj3", "--jobs=3"
    for arg in args:
        if re.match(r"-[sv]*j|--jobs(=|$)", arg):
            return None
    return int(cores)


def model_key(args, root):
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--only")
    parser.add_argument("--fast", action="store_true")
    options, _ = parser.parse_known_args(args)
    # Presence is a hint. Only cad_cache can validate individual entries.
    shapes = any((root / "enclosure-shapes").glob("*.zip"))
    checks = any((root / "enclosure-checks").glob("*.json"))
    return " ".join(["model", options.only or "all", "fast" if options.fast else "full",
                     "shapes" if shapes else "no-shapes", "checks" if checks else "no-checks"])


if __name__ == "__main__":
    # enclosure/py: `queue_history.py ARGS` prints the key, `--size ARGS` the size (empty if unset).
    root = Path(os.environ.get("SCRIBE_CACHE", Path.home() / ".cache/scribe-evolution"))
    if sys.argv[1:2] == ["--size"]:
        print(model_size(sys.argv[2:], root) or "")
    else:
        print(model_key(sys.argv[1:], root))
