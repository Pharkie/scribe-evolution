"""Loaded switch plate, scb-q3s. From the repo root, with the enclosure pins:

    enclosure/py enclosure/plate_fit.py
    plynth plates enclosure/out/plate_fit --json
    plynth --no-open enclosure/out/plate_fit

C1 and C2 only. Keep the original Test prints 10 layout and shallow band.
Motion shows the rigid insertion path. The six flexible hooks ride the catches
as in plate_hook_checks. The board and lid are off, leads loose, caps off.
"""
import os
import sys

# Queue itself through heavy when not already queued (HEAVY_RUN is set inside any heavy run).
if "HEAVY_RUN" not in os.environ:
    os.environ["HEAVY_NO_WAIT"] = "1"
    os.execvp(os.path.expanduser("~/.claude/bin/heavy"),
              ["heavy", "scribe", "build", sys.executable, *sys.argv])

import json
import math
import shutil
from itertools import product

import trimesh
from build123d import Box, Color, Compound, Pos, export_gltf, export_step, export_stl

import model as m
import slicecheck
from model import P

OUT = m.OUT / "plate_fit"
TILT = 10
FORWARD = P.PLATE_TONGUE[1] + P.FIT + 0.1
PIVOT, BASIS = m.plate_hinge()
FRONT = tuple((BASIS * Pos(0, 1, 0)).position)
AXIS = tuple((BASIS * Pos(1, 0, 0)).position)


def pose(angle, forward=0, lift=0):
    return Pos(FRONT[0] * forward, FRONT[1] * forward, lift) * m.plate_tilt_location(angle)


def path(lift):
    # Ease the front down during the last FIT of travel. At the full
    # 10 degrees with no forward offset the rear stop ribs graze the rim.
    return [[0, lift, FORWARD, TILT], [1600, 0, FORWARD, TILT], [2100, 0, FORWARD, TILT],
            [2900, 0, P.FIT, TILT], [3400, 0, 0, TILT - 2], [5200, 0, 0, 0], [6100, 0, 0, 0]]


def envelopes(keys, lift):
    """Bound each fitted part in its key's own axes throughout the move.
    Translation extrema are at endpoints. Between one-degree samples each
    corner follows an arc, so expand its chord by the maximum sagitta."""
    poses = [pose(a) for a in range(TILT - 1)] + [pose(TILT - 1, P.FIT / 2)]
    poses.extend(pose(a, d, h) for _, h, d, a in path(lift))
    for i, part in enumerate(keys):
        frame = m.cap_frame(i // 2)
        local = part.moved(frame.inverse())
        pieces = [local]
        if i % 2 == 0:
            # Keep the flange's width out of the pin and post envelope.
            z = m.PLATE_TOP - P.BK_BELOW - 0.01
            lower = Box(100, 100, 40).moved(Pos(0, P.SW_R, z - 20))
            pieces = [local & lower, local - lower]
        for piece in pieces:
            yield part.label, swept_box(frame, piece.bounding_box(), poses)


def swept_box(frame, bb, poses):
    corners = [frame * Pos(*xyz) for xyz in product(*zip(bb.min, bb.max))]
    radius = max((c.position - PIVOT.position).length for c in corners)
    pad = radius * (1 - math.cos(math.radians(0.5))) + 0.001
    xyz = list(zip(*[(frame.inverse() * loc * c).position for loc in poses for c in corners]))
    size = [max(v) - min(v) + 2 * pad for v in xyz]
    centre = [(max(v) + min(v)) / 2 for v in xyz]
    return Box(*size).moved(frame * Pos(*centre))


def check_hardware(keys, lift, base, band):
    bench = band.bounding_box().min.Z
    for label, box in envelopes(keys, lift):
        gap = box.bounding_box().min.Z - bench
        print(label, "bench clearance at least", round(gap, 2), flush=True)
        if gap < P.PLATE_TONGUE_DROP:
            raise ValueError(f"{label} can bottom out before the tongue")
        for what, body in (("base", base), ("C2", band)):
            v = m.vol(box & body)
            if v > 0.001:
                raise ValueError(f"{label} swept box meets {what} by {v:.3f} mm3")




def check_plate(pl, base, band):
    """Check the slide between the old drop and tilt tests. The plate
    starts to level over the last FIT so the rear stops miss the rim."""
    bare = pl - m.plate_hooks_only()
    for body in (base, band):
        print("Slide into", body.label, flush=True)
        for angle, forward in slide_positions():
            overlap = m.vol(bare.moved(pose(angle, forward)) & body)
            if overlap > 0.0001:
                raise ValueError(f"plate at {angle} degrees, {forward} forward: {overlap:.5f} mm3 in {body.label}")


def slide_positions():
    n = math.ceil((FORWARD - P.FIT) / 0.1)
    for i in range(n + 1):
        yield TILT, FORWARD - (FORWARD - P.FIT) * i / n
    for i in range(1, 5):
        yield TILT - i / 2, P.FIT * (1 - i / 4)


def write_parts(parts):
    files = []
    for name, solid in parts:
        if not solid.is_valid or len(solid.solids()) != 1:
            raise ValueError(f"{name} is not one valid solid")
        stl, mf = [OUT / f"{name}.{ext}" for ext in ("stl", "3mf")]
        tol, ang = P.PRINT_MESH
        m.mesh_afresh(solid, tol, ang)
        export_stl(solid, str(stl), tolerance=tol, angular_tolerance=ang)
        mesh = trimesh.load(str(stl))
        if not mesh.is_volume or mesh.body_count != 1:
            raise ValueError(f"{name} has an open or disconnected mesh")
        mesh.export(str(mf))
        triangles = m.mesh_triangles(stl)
        issues = slicecheck.check_object([triangles]) + slicecheck.thin_walls(triangles)
        if issues:
            raise ValueError(f"{name} slice check: {issues[:3]}")
        zs = [solid.bounding_box().size.Z * t for t in (0.25, 0.5, 0.75)]
        for fn, worst, at in m.print_file_true(solid, [stl, mf], zs):
            print(fn, "mesh deviation", round(worst, 4), flush=True)
            if worst > P.PRINT_TRUE:
                raise ValueError(f"{fn} off by {worst} at {at}")
        files.append(dict(name=name, file=mf.name, plate="Loaded C", test=True))
    return files


def show(pl, band, keys, lift, files):
    pl.label, band.label = "C1 switch plate", "C2 deep test band"
    pl.color, band.color = Color(0.82, 0.87, 0.91), Color(0.18, 0.38, 0.49)
    moving = [pl, *keys]
    export_step(Compound(label="Test pair", children=[pl, band]), str(OUT / "C.step"))
    assembly = Compound(label="Loaded C", children=[band, *moving])
    export_gltf(assembly, str(OUT / "assembly.glb"), binary=True)
    motion = dict(label="Insert plate", nodes=[part.label for part in moving],
                  joints=[dict(slide=[0, 0, 1], label="Lower"), dict(slide=FRONT, label="Slide"),
                          dict(turn=AXIS, at=tuple(PIVOT.position), label="Tilt")], frames=path(lift))
    note = ("C1 and deep C2. Clip switches and stabilisers in first. Set both C marks at 12 o'clock, "
            "tip the front up 10 degrees and slide both rear tongues home. Press each pair "
            "of hooks down. Check the rear keys for rocking and inspect both slot walls. "
            "To remove, free the front hooks first, lift the front and slide forward.")
    shutil.copyfile(m.HERE / "plynth.json", OUT / "plynth.json")
    (OUT / "viewer.json").write_text(json.dumps(dict(
        title="Scribe Evolution · Loaded switch plate", motions=[motion], prints=files,
        plates=[dict(name="Loaded C", filament=m.BLACK, note=note)]), indent=2))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    keys = m.switch_dummies()
    below = m.PLATE_BOT - min(k.bounding_box().min.Z for k in keys)
    # One millimetre under soldered pins, rounded up to a whole mm.
    parts = m.plate_test(depth=math.ceil(below + 1))
    pl, band = [row[2] for row in m.TEST_MATED["C"]]
    base = m.base()[0]
    lift = math.ceil(base.bounding_box().max.Z - m.PLATE_BOT + below + 1)
    check_hardware(keys, lift, base, band)
    check_plate(pl, base, band)
    fails, notes = m.plate_back_checks(base, pl)
    if fails:
        raise ValueError(fails)
    print(*notes, sep="\n")
    show(pl, band, keys, lift, write_parts(parts))


if __name__ == "__main__":
    main()
