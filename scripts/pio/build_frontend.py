#!/usr/bin/env python3
"""
Build the frontend (Tailwind CSS, esbuild JS, filesystem optimisation) once
per build, only when something is being built.

Hooked as a pre-action on the firmware program ("buildprog") and the
filesystem image ("buildfs", which "uploadfs" runs first). It is not run when
PlatformIO merely loads the script, so "pio run -t clean", "-t compiledb" and
"pio device ..." do not trigger an npm build.

A build of two envs in one command, or "buildprog" followed by "buildfs", runs
npm once: a stamp of the frontend inputs is kept in .pio/, and when it matches
and data/ exists the npm build is skipped.
"""

import hashlib
import os
import subprocess
import sys

Import("env")  # type: ignore # pylint: disable=undefined-variable

PROJECT_DIR = env.subst("$PROJECT_DIR")  # type: ignore # pylint: disable=undefined-variable
INPUTS = [
    "src/css-source",
    "src/js-source",
    "src/web-static",
    "scripts/esbuild.config.js",
    "scripts/bin/optimize_filesystem.py",
    "package.json",
]
STAMP = os.path.join(PROJECT_DIR, ".pio", "frontend-build.stamp")


def inputs_digest():
    digest = hashlib.sha256()
    for entry in INPUTS:
        path = os.path.join(PROJECT_DIR, entry)
        if os.path.isdir(path):
            files = sorted(
                os.path.join(root, name)
                for root, _, names in os.walk(path)
                for name in names
            )
        elif os.path.isfile(path):
            files = [path]
        else:
            sys.exit(f"Frontend input missing: {entry}")
        for file_path in files:
            digest.update(os.path.relpath(file_path, PROJECT_DIR).encode())
            with open(file_path, "rb") as f:
                digest.update(f.read())
    return digest.hexdigest()


def build_frontend(source, target, env):  # pylint: disable=unused-argument,redefined-outer-name
    digest = inputs_digest()
    data_dir = os.path.join(PROJECT_DIR, "data")
    if os.path.isdir(data_dir) and os.path.isfile(STAMP):
        with open(STAMP, "r", encoding="utf-8") as f:
            if f.read().strip() == digest:
                print("Frontend unchanged since the last build, skipping npm build")
                return

    print("Building frontend (npm run build)")
    try:
        result = subprocess.run(
            ["npm", "run", "build"], cwd=PROJECT_DIR, check=False, text=True
        )
    except FileNotFoundError:
        sys.exit("npm not found. Install Node.js (see .nvmrc) and run npm install")
    if result.returncode != 0:
        sys.exit(f"Frontend build failed (exit code {result.returncode})")

    os.makedirs(os.path.dirname(STAMP), exist_ok=True)
    with open(STAMP, "w", encoding="utf-8") as f:
        f.write(digest)


env.AddPreAction("buildprog", build_frontend)  # type: ignore # pylint: disable=undefined-variable
env.AddPreAction("buildfs", build_frontend)  # type: ignore # pylint: disable=undefined-variable
