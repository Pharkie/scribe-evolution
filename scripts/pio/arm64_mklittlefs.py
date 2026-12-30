#!/usr/bin/env python3
# pylint: disable=undefined-variable
"""
Post script: build the filesystem image on an Apple silicon Mac.

PlatformIO's tool-mklittlefs is Intel-only, so without Rosetta "buildfs" and
"uploadfs" fail with "Bad CPU type in executable". On an arm64 Mac this uses a
pinned arm64 mklittlefs from its GitHub release instead. It is kept under
PlatformIO's own cache folder, not in the tool-mklittlefs package, and its
SHA-256 is checked before every use. Other machines keep PlatformIO's tool.

A failed download or a wrong checksum stops the build. There is no fallback.
"""

import hashlib
import os
import platform
import sys
import tarfile
import tempfile
import urllib.request

from SCons.Script import COMMAND_LINE_TARGETS  # pylint: disable=import-error

Import("env")  # type: ignore

VERSION = "4.1.0"
URL = (
    "https://github.com/earlephilhower/mklittlefs/releases/download/"
    f"{VERSION}/aarch64-apple-darwin-mklittlefs-42acb97.tar.gz"
)
SHA256 = "e94345d6c20b018aaf315cbef4cd140e2df68e88aee11f82f448407ba74f59a8"
MEMBER = "mklittlefs/mklittlefs"


def sha256_of(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def check(path, what):
    found = sha256_of(path)
    if found != SHA256:
        sys.exit(
            f"arm64_mklittlefs.py: wrong SHA-256 for {what}\n"
            f"  expected {SHA256}\n  found    {found}"
        )


def download(archive):
    """Fetch the release, and keep it only if its checksum is right."""
    print(f"Downloading mklittlefs {VERSION} for arm64: {URL}", flush=True)
    handle, partial = tempfile.mkstemp(dir=os.path.dirname(archive))
    os.close(handle)
    try:
        try:
            urllib.request.urlretrieve(URL, partial)
        except OSError as error:
            sys.exit(f"arm64_mklittlefs.py: download of {URL} failed: {error}")
        check(partial, URL)
        os.replace(partial, archive)
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def arm64_mklittlefs():
    """Path to the checked arm64 binary, fetching it the first time."""
    folder = os.path.join(
        env.subst("$PROJECT_CORE_DIR"), ".cache", f"scribe-mklittlefs-{VERSION}"
    )
    os.makedirs(folder, exist_ok=True)
    archive = os.path.join(folder, os.path.basename(URL))
    if not os.path.exists(archive):
        download(archive)
    check(archive, f"{archive} (delete it to download again)")

    # Unpacked afresh from the checked archive, so the binary is the one checked.
    tool = os.path.join(folder, "mklittlefs")
    handle, partial = tempfile.mkstemp(dir=folder)
    with os.fdopen(handle, "wb") as out, tarfile.open(archive) as tar:
        out.write(tar.extractfile(MEMBER).read())
    os.chmod(partial, 0o755)
    os.replace(partial, tool)
    return tool


if (
    sys.platform == "darwin"
    and platform.machine() == "arm64"
    and set(COMMAND_LINE_TARGETS) & {"buildfs", "uploadfs", "uploadfsota"}
):
    env.Replace(MKFSTOOL=arm64_mklittlefs())
