"""Exercise queue descriptions without starting builds or touching the board."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import os

repo = Path(__file__).resolve().parents[2]
pio = runpy.run_path(str(repo / "scripts/queue_history.py"))["pio_key"]
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    def key(command):
        return pio(command.split(), "dev", root)

    assert key("pio run") == "pio dev+clean buildprog"
    src = root / "dev/src"
    src.mkdir(parents=True)
    (src / "main.cpp.o").touch()
    assert key("pio run -t monitor") == "pio dev+objects buildprog"
    assert key("pio run -edev --environment=prod -t uploadfs") == "pio dev+objects,prod+clean uploadfs"
    assert key("pio run -e dev -tupload -t monitor --upload-port private") == "pio dev+objects upload"

    heavy = root / ".claude/bin/heavy"
    heavy.parent.mkdir(parents=True)
    heavy.write_text('#!/bin/sh\n[ "$1 $2" = "scribe build" ] || exit 1\necho "$HEAVY_KEY"\n')
    heavy.chmod(0o755)
    def model(*args, override=""):
        env = dict(os.environ, HOME=temp, SCRIBE_CACHE=temp, HEAVY_RUN="", HEAVY_KEY=override)
        return subprocess.check_output([repo / "enclosure/py", "enclosure/model.py", *args],
                                       env=env, text=True).strip()

    assert model() == "model all full no-shapes no-checks"
    (root / "enclosure-shapes").mkdir()
    (root / "enclosure-shapes/a.zip").touch()
    assert model("--only=head") == "model head full shapes no-checks"
    (root / "enclosure-checks").mkdir()
    (root / "enclosure-checks/a.json").touch()
    assert model("--fast", "--only", "head") == "model head fast shapes checks"
    assert model(override="owner key") == "owner key"
print("Queue workload checks passed")
