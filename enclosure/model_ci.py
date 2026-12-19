"""The full build as the CI runner runs it (.github/workflows/enclosure.yml, scb-n0yl):

    enclosure/py enclosure/model_ci.py [model.py's arguments]

The runner has none of the files kept outside this public repo, so this skips, with one
printed line each, what reads them, then runs model.py unchanged:
  - the PCB RevA look group (its STEP is the board layout; the checks use pcb_reva.json's boxes),
  - the deviation notes against the Fusion 3MFs (printed, not pass/fail),
  - the Urban Circles reference meshes,
  - the how-to sheets of the test plates (stage 23), which are laid out by Adam's plynth CLI.
With SCRIBE_CI_MODE set (ci_shard.py, scb-3amo) the workflow runs the geometry checks as parallel
shard jobs and replays their results in a last job; unset, none of that applies.
It is its own entry point, not a switch inside model.py, so a local build without it still
stops on a missing file (fail fast), and the assembly guide's source hash does not move.
"""
import os
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import cad_deviation  # noqa: E402
import cad_pcb  # noqa: E402
import cad_samples  # noqa: E402


def _skip(what, why):
    print(f"skipped on CI (model_ci.py): {what}, {why}", flush=True)


def ref_pcb_look():
    _skip("the PCB RevA look group", "its STEP is the board layout, kept out of this public repo")
    return []


def ref_mesh(name, fname, loc=None):
    _skip(name, "the Urban Circles mesh lives outside git")
    return None


def deviations():
    _skip("the deviation notes against the Fusion 3MFs", "the 3MFs live outside git")
    return {}


def test_howtos(folder, pieces):
    _skip("the test plates' how-to sheets", "they need the plynth CLI, which is not on the runner")
    return [], [], []


cad_pcb.ref_pcb_look = ref_pcb_look
cad_pcb.ref_mesh = ref_mesh
cad_deviation.deviations = deviations
cad_samples.test_howtos = test_howtos

# opt-in (scb-3amo): the CI workflow shards the geometry checks across jobs
if os.environ.get("SCRIBE_CI_MODE"):
    import ci_shard  # noqa: E402
    ci_shard.apply(os.environ["SCRIBE_CI_MODE"])

sys.argv[0] = str(HERE / "model.py")
runpy.run_path(str(HERE / "model.py"), run_name="__main__")
