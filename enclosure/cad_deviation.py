"""Scribe Evolution enclosure — deviation."""
from __future__ import annotations

import params as P
from pathlib import Path
import math
from build123d import export_stl
from cad_base import base, port_openings
from cad_caps import cap
from cad_common import CAP_U, OUT, mesh_afresh


# ---------------------------------------------------------------- deviation from the original
def deviation(solid, mesh_path, zs, angs, centre=(0, 0), transform=None, offset=0.0):
    """Largest gap between the original mesh's outside and ours: rays out
    from the axis at each height and angle, the farthest crossing of each."""
    import numpy as np
    import trimesh
    ours = OUT / "_dev.stl"
    mesh_afresh(solid, *P.PRINT_MESH)
    export_stl(solid, str(ours), tolerance=P.PRINT_MESH[0], angular_tolerance=P.PRINT_MESH[1])
    a = trimesh.load(str(ours))
    b = trimesh.load(str(mesh_path)) if not hasattr(mesh_path, "faces") else mesh_path
    worst = (0.0, None)
    for z in zs:
        for ang in angs:
            o = np.array([[centre[0], centre[1], z]])
            d = np.array([[math.cos(math.radians(ang)), math.sin(math.radians(ang)), 0]])
            ra = [np.linalg.norm(p[:2] - o[0, :2]) for p in a.ray.intersects_location(o, d)[0]]
            rb = [np.linalg.norm(p[:2] - o[0, :2]) for p in b.ray.intersects_location(o, d)[0]]
            if ra and rb:
                dev = abs(max(ra) - max(rb) - offset)
                if dev > worst[0]:
                    worst = (dev, (round(z, 1), ang))
    ours.unlink()
    return worst


def deviations():
    import trimesh
    D = Path.home() / "dev/scribe-evolution-design"
    out = {}
    lb = trimesh.load(D / "3D models/Fusion export/Lower base.3mf").geometry["Lower base"]
    b = base()[0]
    # (stage 18: the rocker's pad, measured on its own from stage 5, left with the rocker)
    zs = [3 + 2 * i for i in range(11)]
    # nor through USB-C's and the barrel jack's openings, which move with the
    # board (stage 6: 1.15 lower, so a ray at z 19 met our wall where the
    # original has its barrel jack's hole, and read 9.7)
    ports = [(xc, w) for xc, w, *_ in port_openings().values()]

    def by_a_port(a):
        x, y = 50 * math.cos(math.radians(a)), 50 * math.sin(math.radians(a))
        return y < 0 and any(abs(x - xc) < w / 2 + 3 for xc, w in ports)
    out["base flank"] = deviation(b, lb, zs, [a for a in range(0, 360, 20) if not by_a_port(a)])
    out["base top (stage 11: no shelf)"] = deviation(b, lb, [23.5, 24.0, 24.5, 24.9], range(0, 360, 20))
    bt = trimesh.load(D / "3D models/Fusion export/Buttons.3mf").geometry["Button top right"]
    bt.apply_translation((0, 0, CAP_U + P.CAP_SKIRT - 27.0))
    out["cap dome (after the skirt's lift; the cap stops short of it, inside the lip)"] = deviation(cap(0), bt, [CAP_U + P.CAP_SKIRT + 0.3 + 0.5 * i for i in range(9)], (20, 45, 70))
    return out
