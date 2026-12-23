"""The stem's two joints as small test pieces, checked, written and drawn (scb-j382).

    enclosure/py enclosure/stem_test_pieces.py check today A B C    cut and check only
    enclosure/py enclosure/stem_test_pieces.py build D              check, then print files and their plate
    enclosure/py enclosure/stem_test_pieces.py draw                 the three pictures, from that plate

Writes to out/review-stem-test-pieces/ (git-ignored). Nothing is sliced or sent. "today" is
expected to fail the halves-held and keyed checks: that is what shows the pieces have the fault.
"""
from __future__ import annotations

import params as P
import json
import pickle
import shutil
import sys
from pathlib import Path

import numpy as np

FOLDER = Path(__file__).parent / "out" / "review-stem-test-pieces"
MESHES = FOLDER / "meshes.pickle"
PLATE_NAME = "Stem joints"
# each piece's place on the bed, its middle: the halves far enough apart that no brim meets another
BED = {("plate", False): (40, 170), ("sleeve", False): (40, 100),
       **{(f"{end}_{half}", second): (92 + 44 * (i + 2 * second), y) for end, y in (("foot", 170), ("head", 100))
          for i, half in enumerate(("front", "back")) for second in (False, True)}}
FRONT, BACK, KEY_PLATE, HEAD = (0.95, 0.62, 0.25), (0.40, 0.62, 0.88), (0.72, 0.74, 0.76), (0.86, 0.86, 0.82)
RGB = {"plate": KEY_PLATE, "sleeve": HEAD, "foot_front": FRONT, "head_front": FRONT, "foot_back": BACK, "head_back": BACK}


def check(opt, bite=None):
    """Cut opt's pieces and run every check on them that needs no print file:
    (the real parts, the pieces, fails)."""
    from cad_stem_halves import SEAM_ARM_AT, SEAM_ARM_L, seam_box
    from cad_common import TILT, vol
    from cad_stem_pieces import (stem_piece_overlaps, stem_piece_parts, stem_piece_solids, stem_piece_sources,
                                 stem_piece_true_checks)
    from cad_stem_play import stem_held_checks, stem_keyed_checks
    tag = opt if bite is None else f"{opt}, ribs {bite:g}"
    full = stem_piece_sources(opt, bite=bite)
    pieces = stem_piece_solids(full)
    fails = []
    for k, s in pieces.items():
        bb = s.bounding_box()
        print(f"{tag} {k}: {bb.size.X:.1f} x {bb.size.Y:.1f} x {bb.size.Z:.1f}, {s.volume / 1000:.2f} cm3")
        if not s.is_valid or len(s.solids()) != 1:
            fails.append(f"{k} is not one valid solid")
    plain = pieces if opt == "today" else stem_piece_solids(stem_piece_sources(opt, ribs=False, preload=False))
    for (a, b), v in stem_piece_overlaps(plain).items():
        if v > 0.01:
            fails.append(f"{a} and {b} share {v:.2f} mm3 without ribs or sprung catches")
    print(f"{tag} shared at home, without ribs and sprung catches: "
          f"{max(stem_piece_overlaps(plain).values()):.3f} mm3 at most; with them: " +
          ", ".join(f"{a}/{b} {v:.2f}" for (a, b), v in stem_piece_overlaps(pieces).items()))
    f, notes = stem_piece_true_checks(full, pieces)
    fails += f
    for za in SEAM_ARM_AT:                      # the clips, at both sides: whole in a piece, or not in it at all
        q = seam_box(-7, 7, 0.95, 2.95, za, za + SEAM_ARM_L)
        whole = vol(full["foot_back"] & q)
        for k in ("foot_back", "head_back"):
            v = vol(pieces[k] & q)
            if v > 0.01:
                notes.append(f"{k}: has the seam clips at z {za:g} to {za + SEAM_ARM_L:g}, {100 * v / whole:.0f}% of them")
                if v < 0.999 * whole:
                    fails.append(f"{k} cuts through the seam clips at z {za:g}")
    real = {"front": full["foot_front"], "back": full["foot_back"], "plate": full["plate"]}
    if "ring" in full:
        real["ring"] = full["ring"]
    for what, parts, head in (("whole parts", real, full["sleeve"]), ("pieces", stem_piece_parts(pieces), pieces["sleeve"])):
        f1, n1 = stem_held_checks(parts, head)
        f2, n2, _ = stem_keyed_checks(parts, opt)
        notes += [f"{what}: {n}" for n in n1 + n2]
        if what == "pieces":
            fails += f1 + f2
    for n in notes:
        print(f"{tag}   {n}")
    for f in fails:
        print(f"{tag} FAIL {f}")
    print(f"{tag}: {'FAILS' if fails else 'passes'}", flush=True)
    return full, pieces, fails


def lettering(f, name):
    """Whether a thin place is only the skin between a label's strokes: within
    4 of the label's middle, on the bed."""
    from cad_samples import TEST_LABELS, TEST_LAID, loc_np
    R, t = loc_np(TEST_LAID[name])
    at = TEST_LABELS[name][0][1]
    p = R @ np.array([at.X, at.Y, at.Z]) + t
    return np.abs(np.array([f["x"], f["y"]]) - p[:2]).max() < 4.0 and abs(f["z0"] - p[2]) < 4.0 and abs(f["z1"] - p[2]) < 4.0


def write(rows, opt):
    """Each piece's STL and 3MF, laid as it prints and checked as the other
    test pieces are, and the plate's 3MF by Plynth, not sliced. rows:
    [(piece, second pair or not, labelled solid)]."""
    import trimesh
    from build123d import export_stl
    from cad_common import mesh_afresh
    from cad_exports import mesh_triangles, print_file_true
    from cad_stem_pieces import STEM_PIECE_WORDS, stem_piece_laid, stem_piece_name
    from cad_samples import TEST_LABELS, TEST_LAID, loc_np
    from slicecheck import check_object, describe, describe_thin, thin_walls
    import plynth_plates
    fails, prints, meshes = [], [], {}
    for k, second, s in rows:
        name = stem_piece_name(k, second)
        q = stem_piece_laid(k, s, second)
        if not q.is_valid or len(q.solids()) != 1:
            fails.append(f"{name} is not one valid solid with its label")
        mesh_afresh(q, *P.PRINT_MESH)
        stl, mf = FOLDER / f"{name}.stl", FOLDER / f"{name}.3mf"
        export_stl(q, str(stl), tolerance=P.PRINT_MESH[0], angular_tolerance=P.PRINT_MESH[1])
        m = trimesh.load(str(stl))
        if not m.is_volume or m.body_count != 1:
            fails.append(f"{name}'s mesh is open or in pieces")
        m.export(str(mf))
        tris = mesh_triangles(stl)
        thin = thin_walls(tris)
        letters = [f for f in thin if k not in ("plate", "sleeve") and lettering(f, name)]   # the wall behind them is 1.4
        found = [describe(f) for f in check_object([tris])] + [describe_thin(f) for f in thin if f not in letters]
        fails += [f"{name}: {f}" for f in found]
        h = q.bounding_box().size.Z
        true = max(w for _, w, _ in print_file_true(q, [stl, mf], [round(h * f, 2) for f in (0.25, 0.5, 0.75)]))
        if true > P.PRINT_TRUE:
            fails.append(f"{name}'s print file is {true:.3f} off its solid")
        lab, at, _, nrm = TEST_LABELS[name][0]
        R, t = loc_np(TEST_LAID[name].inverse())
        meshes[(k, second)] = (np.asarray(m.vertices) @ R.T + t, np.asarray(m.faces), lab, (at.X, at.Y, at.Z))
        print(f"{name} ({lab}): {len(found)} slice or thin-wall finds, print file {true:.3f} off its solid" +
              (f"; {len(letters)} thin places between its label's strokes" if letters else ""), flush=True)
        prints.append({"name": name, "label": f"{lab}: {STEM_PIECE_WORDS[k]}" +
                       ((f", ribs {P.TEST_STEM_BITE:g}" if second else f", ribs {P.STEM_RIB[0]:g}")
                        if k not in ("plate", "sleeve") else ""),
                       "file": mf.name, "test": True, "plate": PLATE_NAME, "filament": {"material": "PLA", "colour": "white"},
                       "note": "On its side, as the head body prints" if k == "sleeve" else
                       "Flat, as the key plate prints" if k == "plate" else "Upright with a brim, as the stem prints"})
        if k not in ("plate", "sleeve"):
            prints[-1]["settings"] = {"brim_type": "outer_only", "brim_width": f"{P.TEST_STEM_BRIM:g}"}
    shutil.copyfile(Path(__file__).parent / "plynth.json", FOLDER / "plynth.json")
    (FOLDER / "viewer.json").write_text(json.dumps({
        "title": "Scribe Evolution stem joint test pieces", "prints": prints, "plates": [{
            "name": PLATE_NAME, "filament": {"material": "PLA", "colour": "white"},
            "note": f"Option {opt}. No supports.", "parts": [
                {"print": stem_piece_name(k, s), "x": x, "y": y, "rot": 0} for (k, s), (x, y) in BED.items()]}]}, indent=1))
    shutil.rmtree(FOLDER / "plates", ignore_errors=True)
    report = plynth_plates.plates(FOLDER, "--no-slice")
    for p in report["plates"]:
        if p["parts"]:
            print("plate", p["name"], FOLDER / p["file"], len(p["parts"]), "pieces")
    MESHES.write_bytes(pickle.dumps({"opt": opt, "meshes": meshes, "plate": [p["file"] for p in report["plates"] if p["parts"]]}))
    return fails


def build(opt):
    from cad_stem_pieces import stem_piece_labelled
    if opt not in ("A", "C", "D"):
        sys.exit("only A's, C's and D's pieces have labels; check the others")
    FOLDER.mkdir(parents=True, exist_ok=True)
    _, first, fails = check(opt)
    _, second, f2 = check(opt, P.TEST_STEM_BITE)
    rows = [(k, False, stem_piece_labelled(opt, k, s)) for k, s in first.items()]
    rows += [(k, True, stem_piece_labelled(opt, k, s, True)) for k, s in second.items() if k not in ("plate", "sleeve")]
    fails += f2 + write(rows, opt)
    for f in fails:
        print("FAIL", f)
    print("all checks pass" if not fails else f"{len(fails)} failures")
    return 1 if fails else 0


# ---------------------------------------------------------------- the pictures
def bed_meshes(path):
    """[(name, vertices on the bed, faces)] of a plate's 3MF, where the printer would put them."""
    import zipfile
    import xml.etree.ElementTree as ET
    from cad_samples import plate_meshes
    m3 = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
    meshes = plate_meshes(path)
    with zipfile.ZipFile(path) as z:
        model = ET.fromstring(z.read("3D/3dmodel.model"))
        cfg = ET.fromstring(z.read("Metadata/model_settings.config"))
    at = {i.get("objectid"): np.array([float(x) for x in i.get("transform").split()]).reshape(4, 3)
          for i in model.iter(m3 + "item")}
    out = []
    for ob in cfg.iter("object"):
        T = at[ob.get("id")]
        for part in ob.iter("part"):
            name = next(Path(m.get("value")).stem for m in part.findall("metadata") if m.get("key") == "name")
            v, f = meshes[name]
            out.append((name, v @ T[:3] + T[3], f))
    return out


def draw():
    from PIL import Image, ImageDraw
    from howto import GREY_INK, INK, arrow, callouts, font, render, tag
    from cad_stem_pieces import stem_piece_name
    D = pickle.loads(MESHES.read_bytes())
    M = D["meshes"]
    # 1: the plate
    bed = 256.0
    slab = np.array([(x, y, z) for x in (0, bed) for y in (0, bed) for z in (-1.0, 0.0)])
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (1, 5, 7, 3), (0, 2, 6, 4)]
    slab_f = np.array([t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))])
    rows = bed_meshes(FOLDER / D["plate"][0])
    kind = {stem_piece_name(k, s): (k, s) for k, s in M}
    allv = np.vstack([v for _, v, _ in rows])
    print("on the bed:", allv.min(0).round(1), "to", allv.max(0).round(1))
    ms = [(v, f, RGB[kind[n][0]]) for n, v, f in rows]
    w, h = 1500, 1000
    near = np.vstack([allv, allv * (1, 1, 0)])
    im, vw, _ = render(ms + [(slab, slab_f, (0.93, 0.93, 0.95))], (0.25, -0.75, 0.75), w, h, fit=near, pad=70)
    d = ImageDraw.Draw(im)
    for n, v, _ in rows:
        k = kind[n]
        c = (v.min(0) + v.max(0)) / 2
        x, y = vw.project((c[0], c[1], v[:, 2].max()))[0, :2]
        tag(d, (x, max(y - 26, 24)), M[k][2], RGB[k[0]], size=28)
    inset = render(ms + [(slab, slab_f, (0.93, 0.93, 0.95))], (0, 0, 1), 330, 330, fit=slab, pad=6)[0]
    page = Image.new("RGB", (w, h + 420), "white")
    page.paste(im, (0, 110))
    page.paste(inset, (w - 370, h + 80))
    d = ImageDraw.Draw(page)
    d.text((30, 18), "All the test pieces on one plate, as they would print", fill=INK, font=font(38))
    d.text((30, 68), f"Option {D['opt']}. No supports. Each piece stands the way its real part prints.", fill=GREY_INK, font=font(23))
    lines = (("F1", KEY_PLATE, "Key plate: a disc of it, with the stem's foot" if D["opt"] == "A" else "Key plate: a disc of it, with its post and ring"),
             ("F2 F3", FRONT, "Stem's bottom end, front and back halves"), ("F4 F5", BACK, "The same again, with bigger ribs"),
             ("G3", HEAD, "The head's sleeve"), ("G1 G2", FRONT, "Stem's top, front and back halves"),
             ("G4 G5", BACK, "The same again, with bigger ribs"))
    for i, (lab, _, words) in enumerate(lines):
        d.text((40, h + 130 + 38 * i), lab, fill=INK, font=font(26))
        d.text((150, h + 130 + 38 * i), words, fill=INK, font=font(26))
    d.text((40, h + 370), "Orange: front halves. Blue: back halves.", fill=GREY_INK, font=font(23))
    d.text((w - 370, h + 50), "The whole bed, from above", fill=GREY_INK, font=font(21))
    page.save(FOLDER / "1-plate.png")
    # 2 and 3: each joint, apart and together
    for n, joint, fixed, title, view, up in (
            (2, "foot", "plate", "Joint F: the stem's bottom end into the key plate", (1.0, 0.25, 0.45), 30.0),
            (3, "head", "sleeve", "Joint G: the stem's top into the head's sleeve", (1.0, 0.25, 0.3), 32.0)):
        from cad_samples import tilted
        t = tilted((0, 0, up))
        lift = np.array([0, 0, up]) if joint == "foot" else np.zeros(3)
        fix = np.zeros(3) if joint == "foot" else np.array([t.X, t.Y, t.Z])
        states = []
        for o, k in ((16.0, 1.0), (0.0, 1.0), (0.0, 0.0)):
            states.append([(fixed, fix * k), (joint + "_front", lift * k + (0, o, 0)),
                           (joint + "_back", lift * k - (0, o, 0))])
        fit = np.vstack([M[(k, False)][0] + s for st in states for k, s in st])
        w, h = 620, 800
        page = Image.new("RGB", (3 * w + 80, h + 220), "white")
        pd = ImageDraw.Draw(page)
        pd.text((30, 18), title, fill=INK, font=font(38))
        pd.text((30, 68), "Orange: front half. Blue: back half. The labels line up on one side.", fill=GREY_INK, font=font(23))
        for i, (st, words) in enumerate(zip(states, ("1  Apart", "2  Halves clipped together", "3  Pushed home"))):
            im, vw, pid = render([(M[(k, False)][0] + s, M[(k, False)][1], RGB[k]) for k, s in st], view, w, h, fit=fit,
                                 pad=60)
            dr = ImageDraw.Draw(im)
            callouts(dr, vw, (w * 0.3, h / 2),
                     [(M[(k, False)][2], RGB[k], np.array(M[(k, False)][3]) + s - (0, 0, 3.2)) for k, s in st])
            if i == 0:
                z = np.array(M[(joint + "_front", False)][3]) + lift + (0, 0, 12)
                for sgn in (1, -1):
                    a, b = np.array([0, sgn * 42.0, z[2]]), np.array([0, sgn * 30.0, z[2]])
                    arrow(dr, vw.project(a)[0, :2], vw.project(b)[0, :2])
            if i == 1:
                ax = np.array([0, -36.0, 0])
                p = ax + ((0, 0, 72) if joint == "foot" else (0, 0, 178))
                arrow(dr, vw.project(p)[0, :2], vw.project(p - (0, 0, 20))[0, :2])
            page.paste(im, (20 + i * (w + 20), 150))
            pd.text((40 + i * (w + 20), 118), words, fill=INK, font=font(28))
        page.save(FOLDER / f"{n}-joint-{joint}.png")
    print(*sorted(FOLDER.glob("*.png")), sep="\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["check"] and sys.argv[2:]:
        bad = {o: check(o)[2] for o in sys.argv[2:]}
        sys.exit(1 if any(f for o, f in bad.items() if o != "today") or ("today" in bad and not bad["today"]) else 0)
    if sys.argv[1:2] == ["build"] and len(sys.argv) == 3:
        sys.exit(build(sys.argv[2]))
    if sys.argv[1:] == ["draw"]:
        draw()
    else:
        sys.exit(__doc__)
