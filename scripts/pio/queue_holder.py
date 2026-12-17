#!/usr/bin/env python3
"""
Holds a heavy place for as long as a process lives (started by queue.py).

Usage: queue_holder.py PID STATE_FILE

heavy runs this as its command, so the place is held while this process runs.
It exits when that process (pio, or with "-t monitor" its scons child) has gone, however it ended (finished,
failed, Ctrl-C, killed), which gives the place back, and removes STATE_FILE.
"""

import os
import sys
import time

pid = int(sys.argv[1])
state_file = sys.argv[2]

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
