"""Exercise queue descriptions without starting builds or touching the board."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import os

repo = Path(__file__).resolve().parents[2]
hist = runpy.run_path(str(repo / "scripts/queue_history.py"))
pio = hist["pio_key"]
pio_size = hist["pio_size"]
jobs = hist["pio_jobs"]

assert jobs("pio run".split(), None) is None  # CI: pio's own count
assert jobs("pio run -t upload".split(), "4") == 4
for mine in ("-j 3", "-j3", "-vj3", "--jobs 3", "--jobs=3"):
    assert jobs(("pio run " + mine).split(), "4") is None, mine
for bad in ("", "0", "-2", "4.0", "many"):
    try:
        jobs(["pio", "run"], bad)
    except ValueError:
        continue
    raise AssertionError(f"accepted QUEUE_CORES={bad!r}")
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    def key(command):
        return pio(command.split(), "dev", root)

    def size(command):
        return pio_size(command.split(), "dev", root)

    assert key("pio run") == "pio dev+clean buildprog"
    assert size("pio run") == "medium"
    src = root / "dev/src"
    src.mkdir(parents=True)
    (src / "main.cpp.o").touch()
    assert key("pio run -t monitor") == "pio dev+objects buildprog"
    assert size("pio run -t monitor") == "light"
    assert size("pio run -e dev -e prod") == "medium"  # the larger of its envs
    assert size("pio run -t uploadfs") == "light" and size("pio run -t upload") == "light" and size("pio run -e prod -t upload") == "medium"
    assert key("pio run -edev --environment=prod -t uploadfs") == "pio dev+objects,prod+clean uploadfs"
    assert key("pio run -e dev -tupload -t monitor --upload-port private") == "pio dev+objects upload"

    queue = root / ".claude/bin/queue"
    queue.parent.mkdir(parents=True)
    queue.write_text('#!/bin/sh\n[ "$1 $2" = "scribe build" ] || exit 1\necho "${RUN_KEY:-$HEAVY_KEY}|$RUN_SIZE"\n')
    queue.chmod(0o755)
    def model(*args, override="", legacy="", run_size=""):
        env = dict(os.environ, HOME=temp, SCRIBE_CACHE=temp, HEAVY_RUN="", RUN_KEY=override,
                   HEAVY_KEY=legacy, RUN_SIZE=run_size)
        return subprocess.check_output([repo / "enclosure/py", "enclosure/model.py", *args],
                                       env=env, text=True).strip()

    assert model() == "model all full no-shapes no-checks|heavy"
    (root / "enclosure-shapes").mkdir()
    (root / "enclosure-shapes/a.zip").touch()
    assert model("--only=head") == "model head full shapes no-checks|"
    (root / "enclosure-checks").mkdir()
    (root / "enclosure-checks/a.json").touch()
    assert model("--fast", "--only", "head") == "model head fast shapes checks|"
    assert model(override="owner key") == "owner key|heavy"
    assert model(legacy="old key") == "old key|heavy"  # a caller's HEAVY_KEY is kept
    assert model(run_size="light") == "model all full shapes checks|light"
print("Queue workload checks passed")
