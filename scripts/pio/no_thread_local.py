#!/usr/bin/env python3
"""
Post-link check: the firmware must have no thread-local storage.

ESP-IDF copies the whole thread-local segment (.tdata/.tbss) onto the top of
every FreeRTOS task's stack. The IPC tasks' stacks are 1024 bytes and fixed in
the precompiled Arduino core, so a few hundred bytes of thread_local make an
interrupt overflow one (ipc1 stack canary panic at boot). The segment must be
0 bytes: use a table keyed by task handle, or return a value.
"""

import os
import subprocess

Import("env")  # type: ignore # pylint: disable=undefined-variable


def check_no_thread_local(target, source, env):  # pylint: disable=unused-argument
    elf = str(target[0])
    toolchain = env.PioPlatform().get_package_dir("toolchain-xtensa-esp32s3")
    nm = os.path.join(toolchain, "bin", "xtensa-esp32s3-elf-nm")
    symbols = subprocess.run([nm, elf], capture_output=True, text=True, check=True).stdout
    addresses = {}
    for line in symbols.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] in ("_thread_local_start", "_thread_local_end"):
            addresses[parts[2]] = int(parts[0], 16)
    if len(addresses) != 2:
        raise SystemExit("no_thread_local.py: _thread_local_start/_end not found in " + elf)
    size = addresses["_thread_local_end"] - addresses["_thread_local_start"]
    if size != 0:
        raise SystemExit(
            f"no_thread_local.py: the thread-local segment is {size} bytes, must be 0: "
            "IDF copies it onto every task's stack, and the IPC tasks' 1024-byte stacks overflow. "
            "Remove the thread_local (see CLAUDE.md)."
        )
    print("no_thread_local.py: thread-local segment is 0 bytes")


env.AddPostAction(
    "$BUILD_DIR/${PROGNAME}.elf",
    env.VerboseAction(check_no_thread_local, "Checking the thread-local segment"),  # type: ignore # pylint: disable=undefined-variable
)
