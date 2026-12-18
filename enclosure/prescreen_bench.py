"""Old against new, back to back in one process (scb-cd7j): loads the cached shapes once, runs each
pre-screened check from the HEAD~ code (cad_checks_old.py, path in OLD) and the current code, diffs
their (fails, notes) and times both. From the repo root:
    RUN_SIZE=medium enclosure/py enclosure/prescreen_bench.py [check ...]"""
import importlib.util
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model as m  # noqa: E402
import cad_checks as new  # noqa: E402

OLD = os.environ["OLD"]
spec = importlib.util.spec_from_file_location("cad_checks_old", OLD)
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)

ARGS = {
    "lead_checks": lambda: (m.base()[0], m.plate()[0], m.stem()[0], m.lid()[0]),
    "corbel_checks": lambda: (m.base()[0], m.lid()[0]),
    "plate_hook_checks": lambda: (m.base()[0], m.plate()[0]),
    "plate_back_checks": lambda: (m.base()[0], m.plate()[0]),
    "base_snap_checks": lambda: (m.base()[0], m.lid()[0]),
}
names = sys.argv[1:] or list(ARGS)
for name in names:
    args = ARGS[name]()
    out = []
    for tag, mod in (("old", old), ("new", new)):
        t = time.time()
        res = getattr(mod, name)(*args)
        out.append((tag, time.time() - t, res))
    same = out[0][2] == out[1][2]
    print(f"{name}: old {out[0][1]:.1f} s, new {out[1][1]:.1f} s, identical {same}, load {os.getloadavg()[0]:.0f}", flush=True)
    if not same:
        for a, b in zip(out[0][2], out[1][2]):
            for x, y in zip(a, b):
                if x != y:
                    print("  OLD:", x, "\n  NEW:", y)
