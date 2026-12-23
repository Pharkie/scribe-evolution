"""Scribe Evolution enclosure — exports."""
from __future__ import annotations

import params as P
from pathlib import Path
import json
import math
import os
import subprocess
import sys
import time
from build123d import Compound, GeomType, Rot, export_stl
from cad_base import base
from cad_checks import cap_laid, cap_thin_walls
from cad_common import HERE, OUT, laid, laid_shift, mesh_afresh
from cad_head import head_local
from cad_lid import lid
from cad_plate import plate
from cad_samples import TEST_LABELS, test_label_checks, test_print
from cad_stem_halves import stem_halves


class SliceChecks:
    """One slicecheck process per print file, started as the file is written
    and run while the build goes on (scb-gz08; it was one process over every
    file at the end, about 200 s). At most os.cpu_count() // 2 run at once.
    result() waits for them and returns their output in the order the files
    were added, the lines the single process printed, and the files whose
    process stopped with an error."""

    def __init__(self):
        from concurrent.futures import ThreadPoolExecutor
        self.pool = ThreadPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) // 2))
        self.jobs = []

    def add(self, stl):
        self.jobs.append((Path(stl).name, self.pool.submit(
            subprocess.run, [sys.executable, str(HERE / "slicecheck.py"), str(stl)],
            capture_output=True, text=True)))

    def scan(self, stl):
        """The thin-wall scan of one print file, in the same pool, so slicechecks and
        scans together never run more than os.cpu_count() // 2 at once (scb-m2jq).
        Returns a job whose result() is the finished process."""
        return self.pool.submit(
            subprocess.run, [sys.executable, str(HERE / "slicecheck.py"), "--thin-json", str(stl)],
            stdout=subprocess.PIPE, text=True)

    def result(self):
        out, stopped = [], []
        for name, job in self.jobs:
            r = job.result()
            if r.returncode:
                stopped.append(f"slicecheck: the check of {name} stopped ({r.returncode}): {r.stderr.strip()[-300:]}")
            out.append(r.stdout.strip())
        self.pool.shutdown()
        return "\n".join(out), stopped


def write_test_print(folder=OUT):
    """STL and 3MF for each test piece in folder, meshed afresh at PRINT_MESH
    (finer for the B2 band), the 3MF the STL's mesh, each checked
    true to its solid at a quarter, half and three quarters of its height,
    and slicechecked (scb-m84: until stage 21 they were meshed as build123d
    asks, so Test prints 9's files stayed as printed). Returns the pieces,
    the slicecheck's output and the failures."""
    from cad_manifest import TEST_HELD
    import trimesh
    files, fails, true = [], [], []
    checks = SliceChecks()
    pieces = test_print()
    fails += test_label_checks(pieces)              # stage 23 (scb-wmy)
    print("   test pieces' labels (scb-wmy): " + ", ".join(
        f"{TEST_LABELS[n][0][0]} {n}" for n, _ in pieces if TEST_LABELS.get(n)))
    folder.mkdir(parents=True, exist_ok=True)
    for name, part in pieces:
        if name in TEST_HELD:
            print(f"HELD: {name} is not written as a print file: {TEST_HELD[name]}")
            continue
        tol, ang = P.TEST_BAND_MESH if name == "test_base_lid_band" else P.PRINT_MESH
        stl = folder / f"{name}.stl"
        mesh_afresh(part, tol, ang)
        export_stl(part, str(stl), tolerance=tol, angular_tolerance=ang)
        trimesh.load(str(stl)).export(str(folder / f"{name}.3mf"))
        files.append(stl)
        checks.add(stl)
        bb = part.bounding_box()
        zs = [round(bb.min.Z + (bb.max.Z - bb.min.Z) * f, 2) for f in (0.25, 0.5, 0.75)]
        for fn, worst, at in print_file_true(part, [stl, folder / f"{name}.3mf"], zs):
            true.append(f"{fn} {worst:.3f}")
            if worst > P.PRINT_TRUE:
                fails.append(f"test print file: {fn} is {worst:.3f} off its solid at (z, x, y) {at}, "
                             f"more than PRINT_TRUE {P.PRINT_TRUE}")
    print(f"   test print files true to their solids (scb-m84, worst of 3 sections each; need "
          f"{P.PRINT_TRUE:g}): " + ", ".join(true))
    t0 = time.time()
    sc, stopped = checks.result()
    print(f"   test slicechecks (scb-gz08): {time.time() - t0:.1f} s waited for after the last file was written")
    return pieces, sc, fails + stopped


def mesh_triangles(path):
    """A print file's triangles, (n, 3, 3): an STL, or a 3MF read by trimesh."""
    import numpy as np
    if str(path).endswith(".stl"):
        sys.path.insert(0, str(HERE))
        from slicecheck import stl_triangles
        return stl_triangles(path)
    import trimesh
    m = trimesh.load(str(path), force="mesh")
    return np.asarray(m.triangles)


def print_file_true(part, paths, zs):
    """How far each print file's mesh is from the solid it was made from, in
    sections at heights zs of the laid part (scb-7hy): each point of the
    exact section's edges, every 0.05 along, to the nearest point of the
    mesh's section. A height within 0.01 of a flat face square to z goes up
    0.03 until it is clear: cut there, the exact section is the face's own
    outline and the mesh's is not (stage 21: the lid's quarter height, 2.4,
    was a hook's underside, 0.092 "off"). [(file name, worst, (z, x, y))]"""
    import numpy as np
    from scipy.spatial import cKDTree
    from nanocct.BRepAdaptor import BRepAdaptor_Curve
    from nanocct.BRepAlgoAPI import BRepAlgoAPI_Section
    from nanocct.GCPnts import GCPnts_UniformAbscissa
    from nanocct.gp import gp_Dir, gp_Pln, gp_Pnt
    sys.path.insert(0, str(HERE))
    from slicecheck import _segments
    flats = [f.center().Z for f in part.faces() if f.geom_type == GeomType.PLANE and abs(f.normal_at().Z) > 0.999]

    def clear(z):
        while any(abs(z - h) < 0.01 for h in flats):
            z += 0.03
        return round(z, 3)
    zs = [clear(z) for z in zs]
    exact = {}
    for z in zs:
        op = BRepAlgoAPI_Section(part.wrapped, gp_Pln(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1)))
        op.Build()
        pts = []
        for e in Compound(op.Shape()).edges():
            c = BRepAdaptor_Curve(e.wrapped)
            ua = GCPnts_UniformAbscissa(c, 0.05)
            us = [ua.Parameter(i) for i in range(1, ua.NbPoints() + 1)] if ua.IsDone() else []
            for u in us + [c.FirstParameter(), c.LastParameter()]:
                v = c.Value(u)
                pts.append((v.X(), v.Y()))
        exact[z] = np.array(pts)
    out = []
    for path in paths:
        tris = mesh_triangles(path)
        worst = (0.0, None)
        for z in zs:
            seg = _segments(tris, z)
            if not len(seg) or not len(exact[z]):
                sys.exit(f"print_file_true: {Path(path).name} has no section at z {z}")
            pts = [p + np.linspace(0, 1, max(2, int(math.hypot(*(q - p)) / 0.005) + 1))[:, None] * (q - p)
                   for p, q in seg]
            d, _ = cKDTree(np.vstack(pts)).query(exact[z])
            k = int(np.argmax(d))
            if d[k] > worst[0]:
                worst = (float(d[k]), (z, round(float(exact[z][k, 0]), 1), round(float(exact[z][k, 1]), 1)))
        out.append((Path(path).name, *worst))
    return out


def print_parts(only=None):
    """The parts' print files, each laid as it prints: the base bottom down (the
    lid's side, its collar and rim up); the stem upright on its pole's foot,
    the socket opening on the bed and the tilted top with its spigot up; the
    head body front down (stage 17c), its lid outer face down."""
    parts = []
    if only in (None, "base"):
        parts.append(("base", laid(base()[0])))
    if only in (None, "stem"):
        front, back = stem_halves()
        parts.extend([("stem_h1", laid(front)), ("stem_h2", laid(back))])
    if only in (None, "lid"):
        parts.append(("lid", laid(lid()[0])))
    if only in (None, "head"):
        body, lid_ = head_local()
        parts.extend([("head_body", laid(body.moved(Rot(-90, 0, 0)))),
                      ("head_lid", laid(lid_.moved(Rot(90, 0, 0))))])
    if only in (None, "plate"):
        parts.append(("switch_plate", laid(plate()[0])))
    if only in (None, "buttons"):
        c = cap_laid()[0]
        parts.extend((f"cap_{k + 1}", c) for k in range(4))
    return parts


def prune_prints(folder, keep):
    """Delete each print file in folder (its own STL and 3MF files, not its
    subfolders') that is not one of keep, the names the build has just
    written (scb-bli): a part or test piece taken out of the model leaves no
    old file behind to be printed by mistake. [file name, ...]"""
    gone = sorted(p.name for p in (*folder.glob("*.stl"), *folder.glob("*.3mf")) if p.stem not in keep)
    for n in gone:
        (folder / n).unlink()
    return gone


def written_tests(pieces):
    """The test pieces write_test_print wrote a print file for."""
    from cad_manifest import TEST_HELD
    return {n for n, _ in pieces if n not in TEST_HELD}


def write_prints(folder=OUT, only=None):
    """STL and 3MF for each part in folder, each meshed afresh at PRINT_MESH,
    and checked true to its solid in sections (scb-7hy): the base at z 13,
    where stage 18 found it 0.23 off, and every part at a quarter, half and
    three quarters of its height. The 3MF is the STL's mesh, written by
    trimesh: build123d's Mesher meshes a fresh copy of the shape with a
    relative deflection, which left base.3mf 0.043 off where its STL was
    0.029. Returns the names written, the slicecheck's output and the
    failures."""
    import trimesh
    sys.path.insert(0, str(HERE))
    from slicecheck import THIN, THIN_AREA, THIN_LAYERS, describe_intended, describe_thin, split_thin
    files, fails, true = [], [], []
    checks = SliceChecks()
    tol, ang = P.PRINT_MESH
    scans = {}
    for name, part in print_parts(only):
        stl = folder / f"{name}.stl"
        mesh_afresh(part, tol, ang)
        export_stl(part, str(stl), tolerance=tol, angular_tolerance=ang)
        mesh = trimesh.load(str(stl))
        if name == "head_body":
            # STL float rounding collapses a few triangles at the HEAD_R tangencies.
            # Remove only zero-area faces and verify the closed shell.
            mesh.update_faces(mesh.area_faces > 0)
            mesh.remove_unreferenced_vertices()
            if not mesh.is_volume:
                fails.append("head_body: exported mesh is not a closed volume")
            mesh.export(str(stl))
        mesh.export(str(folder / f"{name}.3mf"))
        files.append(stl)
        checks.add(stl)
        if name in ("cap_2", "cap_3", "cap_4"):            # the same shape as cap_1's file
            continue
        # the thin-wall scan of every part's file (stage 22, scb-21j; until then cap 1's only),
        # each in its own process while the rest are written and checked
        scans[name] = checks.scan(stl)
        bb = part.bounding_box()
        zs = [round(bb.min.Z + (bb.max.Z - bb.min.Z) * f, 2) for f in (0.25, 0.5, 0.75)]
        zs += [round(13.0 + laid_shift(base()[0]), 2)] if name == "base" else []   # model z 13
        for fn, worst, at in print_file_true(part, [stl, folder / f"{name}.3mf"], zs):
            true.append(f"{fn} {worst:.3f}")
            if worst > P.PRINT_TRUE:
                fails.append(f"print file: {fn} is {worst:.3f} off its solid at (z, x, y) {at}, "
                             f"more than PRINT_TRUE {P.PRINT_TRUE}")
    t0 = time.time()
    sc, stopped = checks.result()
    fails += stopped
    print(f"   slicechecks (scb-gz08): {time.time() - t0:.1f} s waited for after the last file was written")
    counts, intended_all = [], []
    for name, pr in scans.items():
        pr = pr.result()
        out = pr.stdout
        if pr.returncode:
            fails.append(f"thin walls: the scan of {name}.stl stopped ({pr.returncode})")
            continue
        intended, found = split_thin(f"{name}.stl", json.loads(out))
        intended_all += [f"{name}.stl: {describe_intended(f)}" for f in intended]
        if name == "cap_1":
            f_, n_ = cap_thin_walls(folder / f"{name}.stl", cap_laid()[1], found)
            fails += f_
            print("  ", n_[0])
            continue
        counts.append(f"{name} {len(found)}" + (f" (+{len(intended)} intended)" if intended else ""))
        fails += [f"thin walls: {name}.stl, {describe_thin(f)}" for f in found]
    print(f"   thin walls (scb-21j, every part's print file but cap 1's, above): places under {THIN:g} "
          f"over {THIN_AREA:g} mm2 a layer for {THIN_LAYERS} layers or more, failing (intended ones, params.THIN_ON_PURPOSE, "
          f"apart): " + ", ".join(counts))
    for line in intended_all:
        print("      " + line)
    print(f"   print files true to their solids (scb-7hy, worst of 3 sections each, the base's also at model z 13; "
          f"need {P.PRINT_TRUE:g}): "
          + ", ".join(true))
    return [f.stem for f in files], sc, fails
