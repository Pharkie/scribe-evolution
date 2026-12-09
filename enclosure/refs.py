"""Extract the reference bodies into enclosure/out/ref/ (gitignored).

    uv run -q --with-requirements enclosure/requirements.txt python enclosure/refs.py

Fusion base and stem come from MitCad's import of Adam's Fusion design (STEP,
design frame). The stem and head meshes come from Urban Circles' Project
Scribe.3mf: object 1 is the stem with its upper base (98 x 159.6, placed to
match the Fusion stem's z -30..129.6), object 5 the head unit (its upright
orientation is a [guess] until checked by eye).
"""
import subprocess
from pathlib import Path
import numpy as np
import trimesh

D = Path.home() / "dev/scribe-evolution-design"
REF = Path(__file__).parent / "out/ref"
REF.mkdir(parents=True, exist_ok=True)
M = "/Applications/Mitcad.app/Contents/MacOS/mitcad-cli"
F = D / "import/scribe-evolution-2.mitcad"
if not (REF / "fusion_base.step").exists():
    subprocess.run([M, "export", str(F), str(REF / "fusion_base.step"), "--bodies",
                    "F78.b0,F81.b1,F100.b0,F106.b0,F106.b2,F106.b3", "--coordinates", "design"], check=True)
s = trimesh.load(D / "Project Scribe.3mf")
stem = s.geometry["1"].copy()
stem.apply_translation(-stem.bounds.mean(axis=0) + [0, 0, 49.8])
stem.export(REF / "stem.stl")
head = s.geometry["5"].copy()
head.apply_translation(-head.bounds.mean(axis=0))
# As it lies in the 3MF the head already stands upright with its open face
# towards -y (checked 7 Dec 2026 by rays from each side). Turn it to face +y,
# the front, and stand it on the neck 3 below the stem's top (model.head_box).
head.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [0, 0, 1]))
head.apply_translation([0, 0, 129.6 - 3.0 - head.bounds[0][2]])
head.export(REF / "head.stl")
print("stem", stem.bounds.round(1).tolist(), "head", head.bounds.round(1).tolist())
