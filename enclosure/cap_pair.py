"""scb-qn4. Two otherwise identical test caps, labelled by tenths of a mm.
Run from the root with the enclosure requirements, then run
python3 enclosure/plynth_plates.py enclosure/out/cap_pair to prepare the slicer project.
"""
import json
import math
import shutil

import trimesh
from build123d import Color, Compound, Pos, export_gltf, export_stl

import model as m
import slicecheck
from model import P


def build():
    out = m.OUT / "cap_pair"
    out.mkdir(parents=True, exist_ok=True)
    plate = "Stabiliser fit"
    shapes, files = [], []
    control = m.cap(0, stab_d=5.5)
    _, axes = m.cap_laid()
    for i, d in enumerate((5.5, 5.9)):
        mark = str(round(10*d))
        name = "cap_" + mark
        cap = m.cap(0, stab_d=d)
        if i:
            added = (cap - control).solids()
            if len(added) != 2 or m.vol(control - cap) > 0.001:
                raise ValueError("Expected material added only at the two stabilisers")
            for piece, x in zip(sorted(added, key=lambda s: s.moved(m.cap_frame(0).inverse()).center().X),
                                (-P.STAB_OFFSET_2U, P.STAB_OFFSET_2U)):
                centre = piece.moved(m.cap_frame(0).inverse()).center()
                if math.hypot(centre.X - x, centre.Y - P.SW_R) > 0.01:
                    raise ValueError("Changed material outside the stabilisers")
        wall = (d - max(math.hypot(a + P.STAB_STEM_FIT, b + P.STAB_STEM_FIT)
                        for a, b in P.STEM_CROSS)) / 2
        print(name, "corner wall", round(wall, 3), flush=True)
        # Follow the dome near its inner edge, clear of the two outer sockets.
        local = cap.moved(m.cap_frame(0).inverse())
        r = 30.5
        slope = (m.dome_h(r + 0.5) - m.dome_h(r - 0.5))
        z = m.CAP_U + P.CAP_SKIRT + m.dome_h(r)
        marked = m.test_label(name, local, mark, 4.0, (0, r, z), (1, 0, 0),
                              (0, -slope, 1), deep=0.45, inside=0.82)
        solid = m.laid(marked)
        if not solid.is_valid or len(solid.solids()) != 1:
            raise ValueError(name)
        stl, mf = (out / f"{name}.{ext}" for ext in ("stl", "3mf"))
        tol, angle = P.PRINT_MESH
        m.mesh_afresh(solid, tol, angle)
        export_stl(solid, str(stl), tolerance=tol, angular_tolerance=angle)
        mesh = trimesh.load(str(stl))
        if not mesh.is_volume or mesh.body_count != 1:
            raise ValueError(f"{name} mesh is open or disconnected")
        mesh.export(str(mf))
        failures, notes = m.cap_thin_walls(stl, axes, stab_d=d)
        print(notes, flush=True)
        failures.extend(slicecheck.check_object([m.mesh_triangles(stl)]))
        if failures:
            raise ValueError(failures)
        zs = [t * solid.bounding_box().size.Z for t in (0.25, 0.5, 0.75)]
        for fn, err, at in m.print_file_true(solid, [stl, mf], zs):
            print(fn, round(err, 4), flush=True)
            if err > P.PRINT_TRUE:
                raise ValueError((fn, err, at))
        shown = solid.moved(Pos(0, (i - 0.5) * 32, 0))
        shown.label, shown.color = name, Color(0.0, 0.54, 0.48)
        shapes.append(shown)
        files.append(dict(name=name, label=f"{mark} — {d} mm stabiliser bosses",
                          file=mf.name, test=True, plate=plate, filament=m.TEAL))
    export_gltf(Compound(label=plate, children=shapes), str(out / "assembly.glb"), binary=True)
    shutil.copyfile(m.HERE / "plynth.json", out / "plynth.json")
    note = ("Fit 55 first, then 59 on the same switch and stabilisers. Check full travel and "
            "return at the centre and both ends. Stop if 59 binds. Centre boss 5.5 mm on both.")
    (out / "viewer.json").write_text(json.dumps(dict(title=plate, prints=files,
        plates=[dict(name=plate, filament=m.TEAL, note=note)]), indent=2))


if __name__ == "__main__":
    build()
