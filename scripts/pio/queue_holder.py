#!/usr/bin/env python3
"""
Holds a queue place for as long as a process lives (started by queue.py).

Usage: queue_holder.py PID STATE_FILE

queue runs this as its command, so the place is held while this process runs,
and this is the only process of the build that sees the queue's environment. On
starting it writes STATE_FILE: the queue run's pid and QUEUE_CORES, for queue.py.
It exits when that process (pio, or with "-t monitor" its scons child) has gone, however it ended (finished,
failed, Ctrl-C, killed), which gives the place back, and removes STATE_FILE.
"""

import json
import os
import sys
import time

pid = int(sys.argv[1])
state_file = sys.argv[2]

# Written whole, so queue.py never reads half a note
os.makedirs(os.path.dirname(state_file), exist_ok=True)
with open(state_file + ".tmp", "w", encoding="utf-8") as f:
    json.dump({"heavy": os.getppid(), "cores": os.environ.get("QUEUE_CORES")}, f)
os.replace(state_file + ".tmp", state_file)

try:
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        except PermissionError:
            pass
        time.sleep(1)
finally:
    try:
        os.remove(state_file)
    except FileNotFoundError:
        pass
