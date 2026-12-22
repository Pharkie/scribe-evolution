#!/usr/bin/env python3
"""
Pre-build script: a pio build waits its turn in the machine queue.

Several agents and the owner build on one Mac, so every firmware build takes a
place through ~/.claude/bin/queue, the way enclosure/py does. A plain "pio run"
(also "-t upload", "-t uploadfs") must queue with nothing to wrap by hand.

An "exec" into queue from here is not possible: this script runs in scons, a
child of the pio process, so the outer pio would carry on and build as well.
Instead, when HEAVY_RUN is unset (the build is not already inside a queue run,
for instance one wrapped by hand), this starts "queue scribe build" on a small
holder (queue_holder.py) that lives as long as the pio process. The build then
waits here until queue has granted the place (its run file appears). Another
env of the same "pio run" is another scons child of the same pio process: it
finds the state file in .pio/queue/ and reuses the place instead of queuing.

The queue tells a run its share of the cores in QUEUE_CORES, which only the
command it starts sees: the holder. The holder writes it into the state file,
and each env's scons takes it as its job count. A build already inside a queue
run has QUEUE_CORES itself. An explicit "pio run -j" wins; with no QUEUE_CORES
(CI) pio's own count stands.

The holder exits when pio does, however it ends, which frees the place.

With "-t monitor" in the command, pio runs the serial monitor itself after
scons has ended, and the monitor can stay open for hours. COMMAND_LINE_TARGETS
never lists "monitor" (pio takes it out), so it is read from pio's command
line. Then the holder watches this scons process, not pio: the place goes back
when the build or upload ends, before the monitor starts. Each env of such a
command queues for its own place (state file named by the scons pid).

Only commands that build or upload queue (the targets build_frontend.py also
uses); "-t clean", "-t envdump" and the like do not.
"""

import json
import os
import runpy
import shlex
import subprocess
import sys
import time

from SCons.Script import COMMAND_LINE_TARGETS  # pylint: disable=import-error
from SCons.Script import Main as scons_main  # pylint: disable=import-error

Import("env")  # type: ignore # pylint: disable=undefined-variable

QUEUE = os.path.expanduser("~/.claude/bin/queue")
LOAD_DIR = os.environ.get("HEAVY_DIR", os.path.expanduser("~/.claude/machine-load"))
PROJECT_DIR = env.subst("$PROJECT_DIR")  # type: ignore # pylint: disable=undefined-variable
HOLDER = os.path.join(PROJECT_DIR, "scripts", "pio", "queue_holder.py")
HISTORY = runpy.run_path(os.path.join(PROJECT_DIR, "scripts", "queue_history.py"))
BUILD_TARGETS = {
    "buildprog",
    "buildfs",
    "upload",
    "uploadfs",
    "uploadfsota",
    "program",
    "erase_upload",
}


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def run_file(heavy_pid):
    return os.path.join(LOAD_DIR, f"scribe-{heavy_pid}.json")


def pio_command(pid):
    return subprocess.run(
        ["ps", "-ww", "-o", "command=", "-p", str(pid)],
        capture_output=True, text=True, check=True,
    ).stdout


def monitor_requested(command):
    args = shlex.split(command)
    for i, arg in enumerate(args):
        if arg in ("-t", "--target") and i + 1 < len(args) and args[i + 1] == "monitor":
            return True
        if arg in ("-tmonitor", "--target=monitor"):
            return True
    return "monitor" in env.GetProjectOption("targets", [])  # type: ignore # pylint: disable=undefined-variable


def set_jobs(cores, command):
    jobs = HISTORY["pio_jobs"](shlex.split(command), cores)
    if jobs is None:
        return
    # pio always passes --jobs to scons, and SetOption() cannot override a
    # command-line option, so the parsed value itself is replaced.
    scons_main.OptionsParser.values.num_jobs = jobs
    print(f"queue.py: building with {jobs} jobs, the queue's core share", flush=True)


def read_place(state_file):
    """The holder's note: the queue run's pid and its core share."""
    with open(state_file, encoding="utf-8") as f:
        return json.load(f)


def take_place(watch_pid, state_file, command):
    child_env = os.environ.copy()
    pio_args = (shlex.split(command), env.subst('$PIOENV'), env.subst('$PROJECT_BUILD_DIR'))
    # A key or size the caller already set is kept.
    if not (child_env.get('RUN_KEY') or child_env.get('HEAVY_KEY')):
        child_env['RUN_KEY'] = HISTORY['pio_key'](*pio_args)
    if not child_env.get('RUN_SIZE'):
        size = HISTORY['pio_size'](*pio_args)
        if size:
            child_env['RUN_SIZE'] = size
    # A note left by a holder that was killed outright must not count.
    if os.path.exists(state_file):
        os.remove(state_file)
    proc = subprocess.Popen(
        [QUEUE, "scribe", "build", sys.executable, HOLDER, str(watch_pid), state_file],
        env=child_env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    print("Waiting for a place in the queue (~/.claude/machine-load/waiting/)", flush=True)
    started = time.time()
    last_note = started
    try:
        # The holder writes the state file once queue has started it.
        while not os.path.exists(state_file):
            code = proc.poll()
            if code is not None:
                sys.exit(f"queue.py: queue ended with exit code {code} before granting a place")
            if time.time() - last_note >= 60:
                print(f"Still waiting for a place in the queue ({int(time.time() - started)} s)", flush=True)
                last_note = time.time()
            time.sleep(0.5)
    except BaseException:
        # Ctrl-C or an error while waiting: leave the queue, take no place.
        proc.terminate()
        raise
    print(f"Got a queue place after {int(time.time() - started)} s", flush=True)
    set_jobs(read_place(state_file)["cores"], command)


def queue():
    # "-t clean" reaches scons as its -c option with no targets, so it looks like a plain build.
    if env.IsCleanTarget():  # type: ignore # pylint: disable=undefined-variable
        return
    targets = set(COMMAND_LINE_TARGETS)
    if targets and not targets & BUILD_TARGETS:
        return
    if os.environ.get("HEAVY_RUN"):
        # Already inside a queue run: it holds the place. CI has no QUEUE_CORES.
        cores = os.environ.get("QUEUE_CORES")
        if cores is not None:
            set_jobs(cores, pio_command(os.getppid()))
        return
    # scons is a child of the pio process: its parent is the one place-holder's lifetime.
    pio_pid = os.getppid()
    command = pio_command(pio_pid)
    if "pio" not in command and "platformio" not in command:
        sys.exit(f"queue.py: the parent process is not pio ({command.strip()}), cannot hold a queue place for it")
    if monitor_requested(command):
        # Hold the place only while this scons runs: never through the monitor.
        take_place(os.getpid(), os.path.join(PROJECT_DIR, ".pio", "queue", f"{pio_pid}.{os.getpid()}"), command)
        return
    state_file = os.path.join(PROJECT_DIR, ".pio", "queue", str(pio_pid))
    if os.path.isfile(state_file):
        place = read_place(state_file)
        if alive(place["heavy"]) and os.path.exists(run_file(place["heavy"])):
            set_jobs(place["cores"], command)
            return  # an earlier env of this same pio run holds the place
    take_place(pio_pid, state_file, command)


queue()
