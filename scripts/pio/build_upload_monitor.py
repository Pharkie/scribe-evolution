#!/usr/bin/env python3
# pylint: disable=undefined-variable
"""Custom target: upload filesystem, upload firmware, start the monitor.

The frontend is built by the buildfs pre-action (build_frontend.py), so this
target does not run npm itself. Any failed step stops with its exit code so a
shell "&&" chain or CI sees the failure.
"""
import sys

Import("env")  # type: ignore


def build_upload_monitor(source, target, env):  # pylint: disable=unused-argument,redefined-outer-name
    print("Starting build_upload_monitor workflow...")

    env_name = env["PIOENV"]

    print("\n[1/3] Building and uploading filesystem (LittleFS)...")
    code = env.Execute(f"pio run -e {env_name} -t uploadfs")
    if code != 0:
        sys.exit(f"FAILED at step 1/3: filesystem upload (exit code {code})")

    print("\n[2/3] Building and uploading firmware...")
    code = env.Execute(f"pio run -e {env_name} -t upload")
    if code != 0:
        sys.exit(f"FAILED at step 2/3: firmware upload (exit code {code})")

    print("\n[3/3] Starting serial monitor...")
    # upload_port comes from platformio_override.ini when set; otherwise
    # PlatformIO auto-detects the port.
    upload_port = env.GetProjectOption("upload_port", None)
    monitor_speed = env.GetProjectOption("monitor_speed")
    if upload_port:
        command = f"pio device monitor -p {upload_port} -b {monitor_speed}"
    else:
        command = f"pio device monitor -b {monitor_speed}"
    code = env.Execute(command)
    if code != 0:
        sys.exit(f"Serial monitor exited with code {code}")


env.AddCustomTarget(
    "build_upload_monitor",
    None,
    build_upload_monitor,
    "Upload filesystem + upload firmware + start monitor",
)
