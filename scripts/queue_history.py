"""Stable workload descriptions (RUN_KEY) for the shared Mac queue."""
import argparse
import os
from pathlib import Path
import re
import sys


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
    # enclosure/py: `queue_history.py ARGS` prints the key.
    root = Path(os.environ.get("SCRIBE_CACHE", Path.home() / ".cache/scribe-evolution"))
    print(model_key(sys.argv[1:], root))
