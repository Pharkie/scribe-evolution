"""The ways to hold the stem's halves at the foot, checked and drawn side by side (scb-ft4s).

    enclosure/py enclosure/stem_foot_options.py build    solids, checks, print files, meshes
    enclosure/py enclosure/stem_foot_options.py draw     the three sheets, from those meshes

Writes to out/review-stem-foot/ (git-ignored). params.STEM_FOOT stays "today" throughout.
"""
from __future__ import annotations

import params as P
import pickle
import sys
from pathlib import Path

import numpy as np

FOLDER = Path(__file__).parent / "out" / "review-stem-foot"
MESHES = FOLDER / "meshes.pickle"
OPTIONS = ("today", "A", "B", "C", "D")
TITLES = {"today": "Today", "A": "A  Foot on the key plate", "B": "B  Separate ring", "C": "C  Ring on plate, catches turned",
          "D": "D  Ring on plate, catches as now"}
WHITE, SHELL = (0.97, 0.96, 0.92), (0.88, 0.88, 0.86)
FRONT, BACK, PLATE, RING = (0.95, 0.62, 0.25), (0.40, 0.62, 0.88), (0.72, 0.74, 0.76), (0.35, 0.72, 0.45)
COLOUR = {"front": FRONT, "back": BACK, "plate": PLATE, "ring": RING}


def as_mesh(shape):
    vs, ts = shape.tessellate(0.03, 0.15)
    return np.array([(v.X, v.Y, v.Z) for v in vs]), np.array(ts)


def build(which):
    from build123d import Box, Pos, export_stl
    from cad_base import base
    from cad_caps import caps
    from cad_common import clearance, mesh_afresh, vol
    from cad_exports import laid
    from cad_head import head
    from cad_stem_options import foot_on_plate, option_parts, ring_solid, seat_root
    from cad_stem_play import stem_foot_report, stem_push_forces
    FOLDER.mkdir(parents=True, exist_ok=True)
    out = pickle.loads(MESHES.read_bytes()) if MESHES.exists() else {}
    body, lid = head()
    cs = caps()
    out["base"], out["head"], out["head_lid"] = as_mesh(base()[0]), as_mesh(body), as_mesh(lid)
    out["caps"] = [as_mesh(c) for c in cs]
    print("forces", stem_push_forces(), flush=True)
    for opt in which:
        parts = option_parts(opt)
        plain = parts if opt == "today" else option_parts(opt, ribs=False, preload=False)
        around = {**plain, "head": body}
        names = list(around)
        for k, v in parts.items():
            print(f"{opt} {k}: {v.volume / 1000:.1f} cm3, {len(v.solids())} solid, valid {v.is_valid}")
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                v = vol(around[a] & around[b])
                if v > 0.01:
                    print(f"{opt} OVERLAP without ribs: {a} and {b} share {v:.2f} mm3")
        still = [parts["front"], parts["back"]]
        still += [foot_on_plate()] if opt == "A" else [] if opt == "today" else [ring_solid()]
        gap = min(clearance(c.moved(Pos(0, 0, -dz)), v) for c in cs for v in still for dz in (0.0, P.REST_GAP))
        print(f"{opt} caps, up and pressed, to the stem's foot: {gap:.2f} (need {P.CAP_CLEAR})")
        fails, notes = stem_foot_report(opt, body)
        for n in notes:
            print(f"{opt}   {n}")
        for f in fails:
            print(f"{opt} FAIL {f}")
        z_cut = seat_root() - 7.0 if opt == "A" else 27.6
        x_half = Box(100, 200, 400).moved(Pos(-49.87, 0, 0))    # just off the middle: a cut on it came out empty
        low = Box(200, 200, 100).moved(Pos(0, 0, z_cut - 50))
        out[opt] = {k: as_mesh(v) for k, v in parts.items()}
        out[opt + " upright"] = {k: as_mesh(v & x_half) for k, v in parts.items()}
        out[opt + " level"] = {k: as_mesh(v & low) for k, v in parts.items()}
        for k, v in parts.items():
            for name, q in ((f"{opt}_{k}", v), (f"print_{opt}_{k}", laid(v))):
                mesh_afresh(q, *P.PRINT_MESH)
                export_stl(q, str(FOLDER / f"{name}.stl"), tolerance=P.PRINT_MESH[0], angular_tolerance=P.PRINT_MESH[1])
        MESHES.write_bytes(pickle.dumps(out))
        print(f"{opt} done", flush=True)


# ---------------------------------------------------------------- the sheets
def grid(path, title, rows, w, h, subtitle="", keys=()):
    """rows: [(row's words, [picture, ...])]; a column for each option."""
    from PIL import Image, ImageDraw
    from howto import GREY_INK, INK, font
    top, side = 150, 40
    cols = len(OPTIONS)
    H = top + sum(h_ + 54 for _, _, h_ in rows) + (60 if keys else 20)
    im = Image.new("RGB", (side * 2 + cols * w, H), "white")
    d = ImageDraw.Draw(im)
    d.text((side, 20), title, fill=INK, font=font(38))
    d.text((side, 70), subtitle, fill=GREY_INK, font=font(23))
    for i, o in enumerate(OPTIONS):
        d.text((side + i * w + w / 2, 128), TITLES[o], fill=INK, font=font(28), anchor="mm")
    y = top
    for words, pics, h_ in rows:
        d.text((side, y + 12), words, fill=GREY_INK, font=font(22))
        for i, p in enumerate(pics):
            im.paste(p, (side + i * w, y + 44))
            d.rectangle((side + (i + 1) * w - 14, y + 44, side + (i + 1) * w, y + 44 + h_), fill="white")
        y += h_ + 54
    x = side
    for rgb, words in keys:
        d.rectangle((x, y + 10, x + 26, y + 36), fill=tuple(int(255 * c) for c in rgb), outline=INK)
        d.text((x + 36, y + 11), words, fill=INK, font=font(22))
        x += 60 + d.textlength(words, font=font(22))
    im.save(path)
    print(path)


def box_points(x, y, z):
    return np.array([(a, b, c) for a in x for b in y for c in z], float)


def moved(m, by):
    return m[0] + np.array(by, float), m[1]


def draw():
    from PIL import ImageDraw
    from howto import arrow, render
    M = pickle.loads(MESHES.read_bytes())
    w = 500
    # 1: assembled, as it would look, from the photos' side
    view = (1.0, 0.35, 0.42)
    whole = [(*M["base"], WHITE), (*M["head"], WHITE), (*M["head_lid"], WHITE)] + [(*c, WHITE) for c in M["caps"]]
    allp = np.vstack([m[0] for m in whole])
    near = box_points((-25, 25), (-34, 34), (24, 60))
    rows = []
    for fit, h_, words in ((allp, 760, "Put together, the same view and scale"),
                           (near, 440, "The foot, closer, the same scale again")):
        pics = [render(whole + [(*m, WHITE) for m in M[o].values()], view, w, h_, fit=fit)[0] for o in OPTIONS]
        rows.append((words, pics, h_))
    grid(FOLDER / "1-assembled.png", "The stem's foot: today and four options", rows, w, 0,
         "All white, as printed. Dark lines are the joins between parts. B, C and D look like today: the keys hide the ring.")
    # 2: cut through the foot
    f1, f2 = box_points((0, 0), (-30, 30), (18, 58)), box_points((-28, 28), (-28, 28), (20, 20))
    up = [render([(*m, COLOUR[k]) for k, m in M[o + " upright"].items()], (1.0, 0.0, 0.0), w, 420, fit=f1)[0]
          for o in OPTIONS]
    lev = [render([(*m, COLOUR[k]) for k, m in M[o + " level"].items()], (0.0, 0.0, 1.0), w, 520, fit=f2)[0]
           for o in OPTIONS]
    keys = [(FRONT, "Stem, front half"), (BACK, "Stem, back half"), (PLATE, "Key plate"), (RING, "Loose ring")]
    grid(FOLDER / "2-cut-through.png", "Cut through the foot: what holds the two halves together",
         [("Cut down the middle, front of the printer to the right", up, 420),
          ("Cut level through the joint, seen from above, front of the printer at the top", lev, 520)], w, 0,
         "Look for grey or green outside the orange and blue: that is what stops the halves opening. The keys hide the gap above the ring.", keys)
    # 3: apart, in the order they go together
    pics = []
    h_ = 1120
    v3 = (1.0, 0.45, 0.35)
    fit = box_points((-50, 50), (-60, 60), (0, 330))
    for o in OPTIONS:
        up_stem, up_ring, up_head, apart = 62.0, 34.0, 112.0, 14.0
        ms = [(*M["base"], WHITE)] + [(*moved(M[o]["plate"], (0, 0, 14)), PLATE)]
        ms += [(*moved(M[o]["front"], (0, apart, up_stem)), FRONT), (*moved(M[o]["back"], (0, -apart, up_stem)), BACK)]
        if o == "B":
            ms.append((*moved(M[o]["ring"], (0, 0, up_ring)), RING))
        ms += [(*moved(M["head"], (0, 0, up_head)), WHITE), (*moved(M["head_lid"], (0, 0, up_head)), WHITE)]
        im, vw, _ = render(ms, v3, w, h_, fit=fit)
        d = ImageDraw.Draw(im)
        side = [((0, apart + 34, 130), (0, apart + 13, 130), "1"), ((0, -apart - 34, 130), (0, -apart - 13, 130), None)]
        steps = side + ([((0, 46, 62), (0, 46, 92), "2")] if o == "B" else []) + \
            [((0, -46, 100), (0, -46, 66), "3" if o == "B" else "2"),
             ((0, 58, 262), (0, 58, 226), "4" if o == "B" else "3")]
        from howto import INK, font
        for a, b, n in steps:
            p, q = vw.project(a)[0, :2], vw.project(b)[0, :2]
            arrow(d, p, q, width=8, head=24)
            if n:
                d.ellipse((p[0] - 19, p[1] - 19, p[0] + 19, p[1] + 19), fill="white", outline=INK, width=2)
                d.text(tuple(p), n, fill=INK, font=font(26), anchor="mm")
        pics.append(im)
    grid(FOLDER / "3-order.png", "The order the parts go together",
         [("The key plate is already in the base. The keys are left out so the joint shows.", pics, h_)], w, 0,
         "1 lay the wires and light strip in, close the halves.  Then follow the numbers. The head goes on last.", keys)


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        build(sys.argv[2:] or OPTIONS)
    elif sys.argv[1:] == ["draw"]:
        draw()
    else:
        sys.exit(__doc__)
