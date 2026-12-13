"""Scribe Evolution enclosure: the base with its MX buttons and lid, the stem,
and the head round the CSN-A4L printer, on the original's curves.

    HEAVY_NO_WAIT=1 ~/.claude/bin/heavy scribe build enclosure/py enclosure/model.py
    ... enclosure/py enclosure/model.py --fast         (skips the travel, clash and deviation checks)
    ... enclosure/py enclosure/model.py --only test    (just the test prints)
(enclosure/py runs one persistent environment from requirements.txt: scb-ctpv)

enclosure/requirements.txt pins build123d (0.14.0 since 9 Dec 2026; upgrading
is the owner's call) and the deviation check's packages: trimesh needs networkx
and lxml to read the Fusion 3MF meshes it compares against, and rtree to cast
rays at them.

Writes enclosure/out/assembly.glb and viewer.json for Plynth, and the print
files in enclosure/out/ (the button test also in out/test/). The reference bodies are extracted first
by enclosure/refs.py into enclosure/out/ref/ (gitignored: Adam's Fusion bodies
and Urban Circles' meshes).

Frame: z = 0 is the table, the base's axis is z, +y is towards the board's
flat and the head's printer opening (the front); -y is the back wall, with
USB-C and the barrel jack (stage 18: the rocker left the base for the head).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from build123d import (Axis, Box, Circle, Color, Compound, Cylinder, Ellipse, Face, GeomType, Location, Part, Plane, Vector,
                       Polyline, Pos, Rot, Spline, Line, Wire, ThreePointArc, export_gltf, export_stl,
                       fillet, import_step, import_stl, loft, make_face, revolve, Mesher, extrude,
                       Cone, Rectangle, RectangleRounded, FilletPolyline, sweep)

sys.path.insert(0, str(Path(__file__).parent))
import params as P  # noqa: E402

HERE = Path(__file__).parent
OUT = HERE / "out"
REF = OUT / "ref"
PRINT = OUT / "print"

COLOURS = {
    "ref": (0.75, 0.75, 0.78, 0.35), "pcb": (0.1, 0.45, 0.2, 1), "comp": (0.15, 0.15, 0.15, 1),
    "printer": (0.9, 0.9, 0.88, 1), "white": (0.96, 0.96, 0.93, 1), "cap": (0.98, 0.97, 0.94, 1),
    "plate": (0.9, 0.9, 0.86, 1), "switch": (0.85, 0.2, 0.2, 1), "stab": (0.2, 0.2, 0.22, 1),
    "led": (0.2, 0.9, 1.0, 1), "screw": (0.6, 0.6, 0.65, 1), "test": (0.95, 0.6, 0.2, 1),
    "ballast": (0.42, 0.44, 0.5, 1),
    "bracket": (0.75, 0.85, 0.95, 0.35), "rocker": (0.9, 0.3, 0.1, 1), "tool": (0.95, 0.75, 0.1, 1),
}


def named(shape, name, colour):
    shape.label = name
    shape.color = Color(*COLOURS[colour])
    return shape


def cache_key(fn):
    """What fn() is built from, hashed (scb-vlv): params.py and pcb_reva.json
    whole, build123d's version, and the source of every top-level function,
    class and assignment in model.py that fn reaches by name, through each
    other as far as they go. So a module constant (WALL, LED_W_THICK, RIM_Z)
    or a function reached through another (pcb_parts through board_boxes) is
    in the key with no list to keep by hand. (key, [names reached])."""
    import ast
    import hashlib
    import build123d
    src = (HERE / "model.py").read_text()
    defs = {}
    for node in ast.parse(src).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            names = [n.id for t in (node.targets if isinstance(node, ast.Assign) else [node.target])
                     for n in ast.walk(t) if isinstance(n, ast.Name)]
        else:
            continue
        for n in names:
            defs.setdefault(n, []).append(node)
    seen, todo = set(), [fn.__name__]
    while todo:
        n = todo.pop()
        if n in seen or n not in defs:
            continue
        seen.add(n)
        todo += [m.id for node in defs[n] for m in ast.walk(node) if isinstance(m, ast.Name)]
    h = hashlib.sha1((HERE / "params.py").read_bytes() + (HERE / "pcb_reva.json").read_bytes() +
                     build123d.__version__.encode())
    for n in sorted(seen):
        for node in defs[n]:
            h.update(ast.get_source_segment(src, node).encode())
    return h.hexdigest()[:12], sorted(seen)


def cached(name, fn):
    """fn() from out/cache/ when nothing it is built from has changed since it
    was last built (cache_key; the lofted base takes 2.5 minutes)."""
    from build123d import export_brep, import_brep
    path = OUT / "cache" / f"{name}-{cache_key(fn)[0]}.brep"
    if path.exists():
        return import_brep(str(path))
    shape = fn()
    path.parent.mkdir(parents=True, exist_ok=True)
    for old in path.parent.glob(f"{name}-*.brep"):
        old.unlink()
    export_brep(shape, str(path))
    return shape


# ---------------------------------------------------------------- heights
RIM_Z = P.BASE_H                                  # the base's top: the caps' hard stop
CAP_U = RIM_Z + P.REST_GAP                        # cap underside at rest
PLATE_TOP = CAP_U - P.CAP_SEAT                    # switch plate's top
PLATE_BOT = PLATE_TOP - P.PLATE_CLIP_T
POLE_TOP = CAP_U + P.CAP_SKIRT + P.CAP_DOME[-1][1]  # the caps' inner top edge
BOARD_Z = P.LID_FLOOR + P.BOSS_H                  # board underside
BOARD_TOP = BOARD_Z + P.PCB_T
HEAD_Z0 = P.STEM_TOP_Z                            # where the neck meets the head
WALL = P.LED_COVER                                # the base wall everywhere but the band
# the head's lean: about x through the stem's top on the axis, +z towards -y (the back)
TILT = Pos(0, 0, HEAD_Z0) * Rot(P.HEAD_TILT, 0, 0) * Pos(0, 0, -HEAD_Z0)
LED_W_THICK = P.LED_COVER + P.LED_STRIP_T + P.LED_CHANNEL_FIT + 1.2   # with the band's lip
PRESSED_U = P.CAP_SEAT - P.REST_GAP                # cap underside above the plate, fully pressed


def ell_ab(z, rows=None):
    """The original base's semi-axes at height z (linear between samples);
    above its rim, the taper carried on up the lip (taper_ab, stage 11b)."""
    if rows is None and z > P.BASE_ELLIPSES[-1][0]:
        return taper_ab(z)
    rows = rows or P.BASE_ELLIPSES
    for (z0, a0, b0), (z1, a1, b1) in zip(rows, rows[1:]):
        if z0 <= z <= z1:
            t = (z - z0) / (z1 - z0)
            return a0 + t * (a1 - a0), b0 + t * (b1 - b0)
    z0, a0, b0 = rows[0] if z < rows[0][0] else rows[-1]
    return a0, b0


def ell_loft(zs, w=0.0, ruled=False):
    """A solid lofted through the original base's ellipses at heights zs, each
    shrunk by w (a number, or a function of z). ruled: straight between the
    sections, where a smooth loft would bulge past them (the LED shelf)."""
    wf = w if callable(w) else (lambda z: w)
    secs = []
    for z in zs:
        a, b = ell_ab(z)
        secs.append(Plane.XY.offset(z) * Ellipse(a - wf(z), b - wf(z)))
    return loft(secs, ruled=ruled)


def dome_h(r):
    """The cap dome's height above its outer edge at radius r [the original]."""
    pts = sorted(P.CAP_DOME)
    for (r0, h0), (r1, h1) in zip(pts, pts[1:]):
        if r0 <= r <= r1:
            return h0 + (r - r0) / (r1 - r0) * (h1 - h0)
    return pts[0][1] if r < pts[0][0] else 0.0


def cap_frame(k):
    """Cap k's local frame: x along the chord (tangential), y outwards (radial).
    Stabiliser frame as the sofa's: +y away from the wire, so the wire is inwards."""
    return Rot(0, 0, P.SW_ANGLE + P.KEY_TURN + 90 * k - 90)


# ---------------------------------------------------------------- references
def ref_mesh(name, fname, loc=Location()):
    p = REF / fname
    return named(import_stl(str(p)).moved(loc), name, "ref") if p.exists() else None


def pcb_xy(x, y):
    return x, y + P.PCB_OFFSET_Y


PCB = json.loads((HERE / "pcb_reva.json").read_text())   # scb-1k8: the real RevA (pcb_step.py)


def pcb_box(ref):
    """A board part's box in the world: (x0, y0, z0, x1, y1, z1)."""
    x0, y0, z0, x1, y1, z1 = next(p for p in PCB["parts"] if p["ref"] == ref)["box"]
    return x0, y0 + P.PCB_OFFSET_Y, BOARD_Z + z0, x1, y1 + P.PCB_OFFSET_Y, BOARD_Z + z1


_PCB_PARTS = []


def pcb_parts():
    """Every part on the board as its solid, world frame: [(ref, body, solid)].
    A box round its body in the STEP, or an electrolytic's can on a box for
    its base and legs (pcb_reva.json)."""
    if not _PCB_PARTS:
        for p in PCB["parts"]:
            x0, y0, z0, x1, y1, z1 = pcb_box(p["ref"])
            c = Pos((x0 + x1) / 2, (y0 + y1) / 2, 0)
            if "cyl" in p:
                bh = p["cyl"]["base_h"]
                s = Cylinder(p["cyl"]["d"] / 2, z1 - z0).moved(Pos(0, 0, (z0 + z1) / 2)) + \
                    Box(x1 - x0, y1 - y0, bh).moved(Pos(0, 0, z0 + bh / 2))
            else:
                s = Box(x1 - x0, y1 - y0, z1 - z0).moved(Pos(0, 0, (z0 + z1) / 2))
            if "rot" in p:                  # a part turned off the axes, its box turned with it
                s = s.moved(Rot(0, 0, p["rot"]))
            _PCB_PARTS.append((p["ref"], p["body"], s.moved(c)))
    return _PCB_PARTS


def ref_pcb():
    """The real RevA board (scb-1k8): its outline, holes and every part from
    pcb_reva.json, and the pins under it (PCB_PIN_FIELDS, the KiCad pads)."""
    board = Cylinder(P.PCB_R, P.PCB_T, align=None).moved(Pos(0, 0, 0))
    board -= Box(100, 50, 10).moved(Pos(0, P.PCB_FLAT + 25, 0))
    for hx, hy in P.PCB_HOLES.values():
        board -= Cylinder(P.PCB_HOLE_D / 2, 10).moved(Pos(hx, hy, 0))
    board = board.moved(Pos(0, P.PCB_OFFSET_Y, BOARD_Z))
    parts = [named(board, "PCB RevA board", "pcb")]
    for ref, body, s in pcb_parts():
        parts.append(named(s, f"PCB RevA {ref} {body}", "comp"))
    for n, f in P.PCB_PIN_FIELDS.items():
        parts.append(named(pin_field(f, 0.0, BOARD_Z - P.PCB_UNDER_MAX, P.PCB_UNDER_MAX), f"PCB RevA pins {n}", "comp"))
    return parts


# scb-7b5c: the board as the Dutchman Electronics read draws it, for looking at (Plynth, plynth
# clashes). The STEP and its logo are the PCB's layout, so they stay in the design folder, out of
# this public repo. The checks use ref_pcb()'s boxes, which are conservative.
PCB_LOOK_STEP = (Path.home() / "dev/scribe-evolution-design/Electronics/Andrius/revA"
                 / "Dutchman export 13Dec26/enclosure/revA_dutchman.step")
PCB_LOOK_MASK = (0.349, 0.0706, 0.443, 1)         # the solder mask's #591271
PCB_LOOK_SILK = (0.984, 0.984, 0.984, 1)
PCB_LOOK_SILK_BOTTOM = (0.31, 0.486, 0.412, 1)


def pcb_look_geometry():
    """[board, components, silkscreen top, silkscreen bottom] as one compound, in the STEP's own
    frame (KiCad x, y flipped; z from the board's underside). Built once, then from out/cache."""
    if not PCB_LOOK_STEP.exists():
        raise SystemExit(f"the board's STEP is missing: {PCB_LOOK_STEP} (the Dutchman export, scb-7b5c)")
    s = import_step(str(PCB_LOOK_STEP))
    kids = {c.label: c for c in s.children}
    board, top, layers = kids["revA_board"], kids["revA_components_top"], kids["revA_layers"]
    if len(top.children) != PCB["look"]["components"]:
        raise SystemExit(f"the board's STEP has {len(top.children)} components, pcb_reva.json {PCB['look']['components']}")
    lay = {c.label: c for c in layers.children}
    body = {k: p["body"] for p in PCB["parts"] for k in p["look"]["nodes"]}
    return Compound(children=[Compound(children=[pcb_look_board(board)]),
                              Compound(children=[pcb_look_part(Compound(children=list(c.solids()) or [c]), body.get(k, ""))
                                                 for k, c in enumerate(top.children)]),
                              Compound(children=list(lay["revA_silkscreen_top-0"].faces())),
                              Compound(children=list(lay["revA_silkscreen_bottom-0"].faces()))])


def pcb_look_board(board):
    """The bare board with its vias filled (scb-xoma): holes under PCB_LOOK_HOLE_MIN go, the
    pins' and mounting holes stay. Its top face's outline and kept holes, down its thickness."""
    if len(board.solids()) != 1:
        raise SystemExit(f"the board's STEP board has {len(board.solids())} solids, not 1")
    bb = board.bounding_box()
    top = max((f for f in board.faces() if f.geom_type == GeomType.PLANE and f.normal_at().Z > 0.9),
              key=lambda f: f.area)
    if abs(top.center().Z - bb.max.Z) > 1e-3:
        raise SystemExit(f"the board's top face is at z {top.center().Z:.3f}, its top {bb.max.Z:.3f}")
    keep = [w for w in top.inner_wires()
            if max(w.bounding_box().size.X, w.bounding_box().size.Y) >= P.PCB_LOOK_HOLE_MIN]
    return extrude(Face(top.outer_wire(), keep), amount=-(bb.max.Z - bb.min.Z))


def pcb_look_part(c, body):
    """A part as the look draws it (scb-xoma): an electrolytic as a plain cylinder; a part whose
    box is under PCB_LOOK_BOX_VOL mm3, or drawn in more than PCB_LOOK_BOX_FACES faces, as its box
    from the board's top up (its pins under the board left out: the checks use ref_pcb's boxes);
    anything else as drawn."""
    z = c.bounding_box()
    lo = max(z.min.Z, P.PCB_T)
    if body.startswith("CP_Elec"):
        return Pos(z.center().X, z.center().Y, (lo + z.max.Z) / 2) * Cylinder(min(z.size.X, z.size.Y) / 2, z.max.Z - lo)
    if z.size.X * z.size.Y * z.size.Z < P.PCB_LOOK_BOX_VOL or len(c.faces()) > P.PCB_LOOK_BOX_FACES:
        return Pos(z.center().X, z.center().Y, (lo + z.max.Z) / 2) * Box(z.size.X, z.size.Y, z.max.Z - lo)
    return c


def ref_pcb_look():
    """The RevA board as drawn from its KiCad file: the purple mask, the white silkscreen with the
    logo, and every part's real body, each named as ref_pcb()'s, so Plynth lists them alike. The
    pins under the board are the parts' own, so there are no PCB_PIN_FIELDS boxes here."""
    board, comps, silk_t, silk_b = list(cached("pcb_look", pcb_look_geometry))
    place = Pos(-PCB["look"]["cx"], P.PCB_OFFSET_Y + PCB["look"]["cy"], BOARD_Z)
    comps = list(comps)
    out = []
    b = list(board)
    b = b[0] if len(b) == 1 else Compound(children=b)
    b = place * b
    b.label, b.color = "PCB RevA board", Color(*PCB_LOOK_MASK)
    out.append(b)
    for p in PCB["parts"]:
        nodes = [place * comps[k] for k in p["look"]["nodes"]]
        sh = nodes[0] if len(nodes) == 1 else Compound(children=nodes)
        sh.label = f"PCB RevA {p['ref']} {p['body']}"
        c = p["look"]["colour"]
        sh.color = Color(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)), 1) if c else Color(*COLOURS["comp"])
        out.append(sh)
    for name, sk, col in (("silkscreen top", silk_t, PCB_LOOK_SILK), ("silkscreen bottom", silk_b, PCB_LOOK_SILK_BOTTOM)):
        sk = place * sk
        sk.label, sk.color = f"PCB RevA {name}", Color(*col)
        out.append(sk)
    return out


_BBOX = {}


def box_of(s):
    """s.bounding_box(), kept per shape (scb-bmp): the checks ask for the same
    base, plate or board part's box thousands of times, and each ask is an
    exact OCC box (4.5 ms for a part, 140 ms for the base), 150 s of a full
    build. Keyed on the object and its place, and the object is kept, so its
    id is not reused for another shape."""
    k = id(s)
    loc = (tuple(s.position), tuple(s.orientation))
    hit = _BBOX.get(k)
    if hit is not None and hit[0] is s and hit[1] == loc:
        return hit[2]
    if len(_BBOX) > 3000:
        _BBOX.clear()
    box = s.bounding_box()
    _BBOX[k] = (s, loc, box)
    return box


def near(a, b, g=0.0):
    """Whether two shapes' boxes come within g of each other (a cheap test
    before a boolean or a distance)."""
    A, B = box_of(a), box_of(b)
    return (A.min.X - g <= B.max.X and B.min.X - g <= A.max.X and A.min.Y - g <= B.max.Y and
            B.min.Y - g <= A.max.Y and A.min.Z - g <= B.max.Z and B.min.Z - g <= A.max.Z)


def clearance(a, b):
    """The gap between two shapes: 0.0 when they touch, intersect, or one lies wholly inside the
    other, else the exact surface distance (scb-vg28). OCC's distance_to is to the nearest SURFACE,
    so a part buried in the other solid's wall reads as that many mm of clearance (a 0.2 mm box 1.42
    deep in the base gave 1.42): a check `clearance(a, b) >= need` must fail there. If the surfaces
    are apart (distance > 0) and any one point of one of them is inside the other, all of it is.
    The point is a vertex of each of its solids (on the surface, so never in a hole of its own
    part), tried only when it lies in the other's box, so far-apart and cavity-side parts cost
    one distance and nothing more."""
    d = a.distance_to(b)
    if d <= 0.0 or not near(a, b):
        return d
    for p, q in ((a, b), (b, a)):
        qb = box_of(q)
        for s in (p.solids() or [p]):
            v = s.vertices()[0]
            if (qb.min.X <= v.X <= qb.max.X and qb.min.Y <= v.Y <= qb.max.Y
                    and qb.min.Z <= v.Z <= qb.max.Z and q.is_inside(Vector(v.X, v.Y, v.Z))):
                return 0.0
    return d


def parts_far_from(solid, parts, reach, slack=0.25):
    """The refs of the parts [(ref, shape)] that are surely further than reach from solid: each part's
    box against the box of every triangle of solid's mesh (0.02 absolute, 0.05 rad), the gap needing to
    pass reach + slack, the slack covering the mesh's 0.02 off the surface with room. A cheap screen for
    the exact distance_to (scb-0m9s), which a part not in this set still gets."""
    import numpy as np
    vs, ts = mesh_afresh(solid, 0.02, 0.05).tessellate(0.02, 0.05)
    V = np.array([(v.X, v.Y, v.Z) for v in vs])
    T = V[np.array(ts)]
    lo, hi = T.min(1), T.max(1)
    out = set()
    for r, s in parts:
        bx = box_of(s)
        a0, a1 = np.array([bx.min.X, bx.min.Y, bx.min.Z]), np.array([bx.max.X, bx.max.Y, bx.max.Z])
        gap = np.maximum(0.0, np.maximum(lo - a1, a0 - hi))
        if np.sqrt((gap ** 2).sum(1)).min() > reach + slack and not solid.is_inside(
                Vector((a0[0] + a1[0]) / 2, (a0[1] + a1[1]) / 2, (a0[2] + a1[2]) / 2)):
            out.add(r)              # (a part wholly inside the solid is 0 from it, far from every surface)
    return out


def pin_field(f, grow, z0, h):
    """A connector's pins under the board (PCB_PIN_FIELDS), as the rounded box
    round its pads, grown by grow, from z0 up h. World frame."""
    x0, y0, x1, y1, r = f
    r += grow
    (x0, y0), (x1, y1) = pcb_xy(x0, y0), pcb_xy(x1, y1)
    s = Box(x1 - x0 + 2 * r, y1 - y0, h) if y1 > y0 else None
    if x1 > x0:
        b = Box(x1 - x0, y1 - y0 + 2 * r, h)
        s = b if s is None else s + b
    s = s.moved(Pos((x0 + x1) / 2, (y0 + y1) / 2, z0 + h / 2)) if s is not None else None
    for x in {x0, x1}:
        for y in {y0, y1}:
            c = Cylinder(r, h).moved(Pos(x, y, z0 + h / 2))
            s = c if s is None else s + c
    return s


def head_box():
    """The head's centre and size before it is tilted (TILT): its floor on
    the stem's top plane, HEAD_FWD in front of the axis (stage 13)."""
    w, d, h = P.HEAD_BOX
    return (0.0, P.HEAD_FWD, HEAD_Z0 + h / 2), (w, d, h)


def head_port():
    """The printer's port, wide and tall, and its middle z, in the head frame
    (stage 13: the body as the drawing has it, PRN_PORT_FIT round it)."""
    bw, bh = P.PRN_BODY_WH
    return bw + 2 * P.PRN_PORT_FIT, bh + 2 * P.PRN_PORT_FIT, head_box()[0][2]


def screw_axes():
    """Each side's screw axis, head frame: [(x, z)] from -x, and the panel's
    back face (y), where each bracket's wide end presses (stage 17, scb-c8g)."""
    (cx, cy, cz), (w, d, h) = head_box()
    x = P.PRN_BODY_WH[0] / 2 - P.PRN_SCREW_IN
    return [(-x, cz), (x, cz)], cy + d / 2 - P.HEAD_WALL


def bracket(s_, y_front):
    """One side's clear wedge bracket (s_ -1 or 1), its wide end at y_front:
    the trapezoid lying on the body's side, the U cut into its wide end, and
    the block at its narrow end, in the groove round the screw. Head frame."""
    (cx, cy, cz), _ = head_box()
    bw = P.PRN_BODY_WH[0]
    t, h0, h1, L = P.PRN_BRACKET
    uh, ud = P.PRN_BRACKET_U
    pts = [(bw / 2, y_front, cz - h0 / 2), (bw / 2, y_front, cz + h0 / 2),
           (bw / 2, y_front - L, cz + h1 / 2), (bw / 2, y_front - L, cz - h1 / 2)]
    wedge = extrude(make_face(Polyline(*pts, close=True)), amount=t, dir=(1, 0, 0))
    u = Cylinder(uh / 2, 3 * t).moved(Rot(0, 90, 0)).moved(Pos(bw / 2 + t / 2, y_front - ud + uh / 2, cz))
    u += Box(3 * t, ud - uh / 2 + 1.0, uh).moved(Pos(bw / 2 + t / 2, y_front - (ud - uh / 2) / 2 + 0.5, cz))
    bh_, bi, bl = P.PRN_BRACKET_BLOCK
    # the block: the groove's round section FIT smaller, bh_ tall, from bi inside the side face
    gw, gd = P.PRN_GROOVE
    y0 = y_front - L
    block = Cylinder(gw / 2 - P.FIT, bl).moved(Rot(90, 0, 0)).moved(Pos(bw / 2 - gd + gw / 2, y0 + bl / 2, cz))
    block &= Box(bi + t, bl + 1, bh_).moved(Pos(bw / 2 - bi + (bi + t) / 2, y0 + bl / 2, cz))
    # the screw's tip goes into it from behind
    xs = bw / 2 - P.PRN_SCREW_IN
    hole = Cylinder(P.PRN_SCREW[0] / 2 + 0.1, 2 * P.PRN_SCREW_TIP).moved(Rot(90, 0, 0)).moved(Pos(xs, y0, cz))
    s = (wedge - u) + block - hole
    return s if s_ > 0 else s.mirror(Plane.YZ)


def printer_parts(bracket_back=0.0):
    """The CSN-A4L as it really mounts (stage 17, scb-c8g), seated: the
    bezel's back on the head's front face. Head frame, untilted.
    The bezel with rounded corners, the tear bar's slot along its top, the
    door's finger notch at its bottom and the round feed button at its top
    right (seen from the front); the body, with a round-bottomed groove down
    the middle of each side from behind the boss at its front to its back,
    and the groove's round notch through the back cover; in each groove an
    M3 screw, its head at the back, and a clear wedge bracket on it, its
    wide end on the panel's back face (bracket_back: that far back along the
    screw, loosened); the plugs of the two leads in their sockets on the
    back face. Stage 13 had boxes and guessed spring clips."""
    (cx, cy, cz), (w, d, h) = head_box()
    front = cy + d / 2
    bw, bh = P.PRN_BODY_WH
    L = P.PRN_BODY_L
    zw, zh = P.PRN_BODY[0], P.PRN_BODY[1]
    bt = P.PRN_BEZEL_T
    y_back = front - L
    body = Box(bw, L, bh).moved(Pos(0, front - L / 2, cz))
    bezel = extrude(Plane.XZ.offset(-front) * Pos(0, cz) * RectangleRounded(zw, zh, P.PRN_BEZEL_R), amount=-bt)
    bezel = fillet(bezel.edges().group_by(Axis.Y)[-1], P.PRN_BEZEL_EDGE)
    dw, dh, dt = P.PRN_DOOR
    nw, nh = P.PRN_DOOR_NOTCH
    tw, tz = P.PRN_TEAR
    bezel -= Box(nw, 1.0, nh).moved(Pos(0, front + bt, cz - dh / 2 + nh / 2 + 2.0))   # the door's finger notch
    bezel -= Box(tw, 1.6, 1.2).moved(Pos(0, front + bt, cz + zh / 2 - tz))            # the paper's slot
    door = Box(dw, dt, dh).moved(Pos(0, front + bt - dt / 2, cz))
    bd, bx, bz = P.PRN_BUTTON
    button = Cylinder(bd / 2, 1.0).moved(Rot(90, 0, 0)).moved(Pos(-bx, front + bt + 0.5, cz + bz))
    gw, gd = P.PRN_GROOVE
    sd, hd, hh = P.PRN_SCREW
    (xl, _), (xr, _) = screw_axes()[0]
    y_g = front - P.PRN_BOSS[1]
    screws = None
    for x in (xl, xr):
        sx = 1 if x > 0 else -1
        xc = sx * (bw / 2 - gd + gw / 2)
        g = Cylinder(gw / 2, y_g - y_back + 1).moved(Rot(90, 0, 0)).moved(Pos(xc, (y_g + y_back - 1) / 2, cz))
        g += Box(gw, y_g - y_back + 1, gw).moved(Pos(xc + sx * gw / 2, (y_g + y_back - 1) / 2, cz))
        # the back cover's round notch, round the screw's head
        g += Cylinder(hd / 2 + 0.5, L - P.PRN_SEAM_L + 1).moved(Rot(90, 0, 0)).moved(
            Pos(x, y_back + (L - P.PRN_SEAM_L - 1) / 2, cz))
        body -= g
        # the shaft forward along the groove, its tip PRN_SCREW_TIP into the bracket's block;
        # wound back (bracket_back) the whole screw comes back with the bracket
        y_h = y_back + P.PRN_SCREW_HEAD_Y
        sh_l = (front - P.HEAD_WALL - P.PRN_BRACKET[3] + P.PRN_SCREW_TIP) - (y_h + hh)
        y_h -= bracket_back
        sc = Cylinder(hd / 2, hh).moved(Rot(90, 0, 0)).moved(Pos(x, y_h + hh / 2, cz))
        sc += Cylinder(sd / 2, sh_l).moved(Rot(90, 0, 0)).moved(Pos(x, y_h + hh + sh_l / 2, cz))
        screws = sc if screws is None else screws + sc
    _, y_f = screw_axes()
    brackets = bracket(-1, y_f - bracket_back) + bracket(1, y_f - bracket_back)
    plugs = None
    for px, pz, pw, ph in (P.PRN_POWER, P.PRN_SERIAL):
        p = Box(pw, P.PRN_PLUG_OUT, ph).moved(Pos(px, y_back - P.PRN_PLUG_OUT / 2, cz + pz))
        plugs = p if plugs is None else plugs + p
    ux, uz, uw, uh = P.PRN_USB
    body -= Box(uw, 2.0, uh).moved(Pos(ux, y_back, cz + uz))
    return {"body": body, "bezel": bezel, "door": door, "button": button, "screws": screws,
            "brackets": brackets, "plugs": plugs}


PRINTER_KEYS = ("body", "bezel", "button", "screws", "brackets", "plugs")


def printer_solid(pr=None):
    """The whole printer as one solid (its door is in the bezel)."""
    pr = pr or printer_parts()
    s = None
    for k in PRINTER_KEYS:
        s = pr[k] if s is None else s + pr[k]
    return s


def ref_printer():
    """The printer for the viewer, each part named (its own group)."""
    p = printer_parts()
    kids = [named(p["body"].moved(TILT), "Printer body (CSN-A4L)", "printer"),
            named(p["bezel"].moved(TILT), "Printer bezel and door", "printer"),
            named(p["button"].moved(TILT), "Printer feed button", "screw"),
            named(p["screws"].moved(TILT), "Printer mounting screws (2, M3)", "screw"),
            named(p["brackets"].moved(TILT), "Printer brackets (2, clear)", "bracket"),
            named(p["plugs"].moved(TILT), "Printer leads' plugs (power, serial)", "comp")]
    return kids


# ---------------------------------------------------------------- the base
def port_gap_x():
    """The LED band's gap at the back (stage 18, scb-4f1): in x, from
    LED_PORT_MARGIN left of the barrel jack's opening to LED_PORT_MARGIN right
    of USB-C's. The two openings are 1.9 apart, too little for an LED, so they
    make one gap. Until stage 18 the channel stopped 60 degrees left of the
    back and short of the rocker's pad on the right, about half way round."""
    o = port_openings()
    lo = min(xc - w / 2 for xc, w, *_ in o.values()) - P.LED_PORT_MARGIN
    hi = max(xc + w / 2 for xc, w, *_ in o.values()) + P.LED_PORT_MARGIN
    return lo, hi


def port_sector(z0=-5, z1=40):
    """Where there is no LED channel (stage 18): the back, between
    port_gap_x(), its ends square to the wall's line as the openings' sides
    are, so every end keeps LED_PORT_MARGIN of wall to its opening."""
    x0, x1 = port_gap_x()
    return Box(x1 - x0, 60, z1 - z0).moved(Pos((x0 + x1) / 2, -50, (z0 + z1) / 2))


def led_face_pts(n=3000):
    """The LEDs' face round the channel at the strip's middle height (0.2 in
    from the cover, as the strip sits), from the ring's right end at the
    ports, round the front, to its left end: [(x, y, outward unit normal)],
    each point with the strip's whole section (2.6 in from its face) outside
    port_sector() (stage 18)."""
    z = P.LED_BAND_Z[0] + P.LED_STRIP_W / 2
    a, b = ell_ab(z)
    w = WALL + 0.2
    x0, x1 = port_gap_x()

    def at(phi):
        r = ell_r((a, b), phi)
        x, y = r * math.cos(phi), r * math.sin(phi)
        nx, ny = x / a ** 2, y / b ** 2
        k = math.hypot(nx, ny)
        nx, ny = nx / k, ny / k
        return x - w * nx, y - w * ny, nx, ny

    def clear(phi):
        x, y, nx, ny = at(phi)
        xi = x - P.LED_STRIP_T * nx
        return y > -20 or min(x, xi) >= x1 or max(x, xi) <= x0
    pts = []
    for i in range(n + 1):
        phi = math.radians(-90.0 + 360.0 * i / n)
        if clear(phi):
            pts.append(at(phi))
    return pts


def led_channel_length():
    """The strip's room round the channel, along the LEDs' face, end to end."""
    pts = led_face_pts()
    return sum(math.dist(p[:2], q[:2]) for p, q in zip(pts, pts[1:]))


def ring_summary():
    """How much of the ring is lit (stage 18): the channel's ends (polar
    degrees), the arc between them, its length along the LEDs' face, the
    LEDs in it, the face's whole length round, and the gap in degrees and in
    LEDs' room."""
    pts = led_face_pts()
    ang = [math.degrees(math.atan2(p[1], p[0])) for p in (pts[0], pts[-1])]
    right, left = ang[0] % 360, ang[1] % 360
    lit = (left - right) % 360
    z = P.LED_BAND_Z[0] + P.LED_STRIP_W / 2
    a, b = ell_ab(z)
    face = []
    for i in range(3001):
        phi = 2 * math.pi * i / 3000
        r = ell_r((a, b), phi) - WALL - 0.2
        face.append((r * math.cos(phi), r * math.sin(phi)))
    full = sum(math.dist(p, q) for p, q in zip(face, face[1:]))
    length = led_channel_length()
    return {"right": right, "left": left, "lit_deg": lit, "gap_deg": 360 - lit, "length": length, "full": full,
            "n": len(led_positions()), "gap_leds": (full - length) / P.LED_PITCH}


def led_positions():
    """Each LED's middle on the strip's face round the base (stage 18): as
    many as fit at LED_PITCH, the strip cut between two LEDs, the slack split
    at its two ends. [(i, x, y, z, nx, ny)], from the ring's right end."""
    pts = led_face_pts()
    s = [0.0]
    for p, q in zip(pts, pts[1:]):
        s.append(s[-1] + math.dist(p[:2], q[:2]))
    L = s[-1]
    n = int(L // P.LED_PITCH)
    s0 = (L - n * P.LED_PITCH) / 2 + P.LED_PITCH / 2
    z = P.LED_BAND_Z[0] + P.LED_STRIP_W / 2
    out, j = [], 0
    for i in range(n):
        t = s0 + i * P.LED_PITCH
        while s[j + 1] < t:
            j += 1
        f = (t - s[j]) / (s[j + 1] - s[j])
        (x0, y0, nx, ny), (x1, y1, _, _) = pts[j], pts[j + 1]
        out.append((i + 1, x0 + f * (x1 - x0), y0 + f * (y1 - y0), z, nx, ny))
    return out


def band_reliefs(band):
    """The band let in over the board's parts (stage 18): with the ring
    carried round the back, L1's corner (a 10 x 11 inductor turned 50 degrees)
    comes under the band's shelf and lip. Each part that comes within
    BAND_PART_CLEAR of the band: its outline grown by that, from under the
    board to that over its top, so the board still goes in from below."""
    from build123d import offset
    out = None
    for ref, _, s in pcb_parts():
        if not near(s, band, P.BAND_PART_CLEAR) or clearance(s, band) >= P.BAND_PART_CLEAR:
            continue
        foot = offset(s.faces().sort_by(Axis.Z)[0], P.BAND_PART_CLEAR)
        top = s.bounding_box().max.Z + P.BAND_PART_CLEAR
        # straight up (a part's bottom face looks down, and extrude follows it)
        c = extrude(foot.moved(Pos(0, 0, -foot.center().Z - 5)), top + 5, dir=(0, 0, 1))
        out = c if out is None else out + c
    # the board's own edge, FIT from the band's ends at the ports (its back
    # corners come 0.15 from the shelf where the band stops square at x)
    bb = ref_pcb()[0].bounding_box()
    c = Box(bb.size.X + 2 * P.FIT, bb.size.Y + 2 * P.FIT, bb.max.Z + P.FIT + 5).moved(
        Pos(bb.center().X, bb.center().Y, (bb.max.Z + P.FIT - 5) / 2))
    return c if out is None else out + c


def led_band():
    """The LED channel's wall thickening and its U channel, open upwards so it
    prints (the base prints bottom down) and the strip drops in from above."""
    lo = P.LED_BAND_Z[0]
    z_b = lo - 1.2                                 # the channel's floor underside
    z_a = z_b - (LED_W_THICK - WALL)               # 45 degree shelf below it
    z_top = lo + P.LED_LIP

    def w_in(z):
        return WALL if z <= z_a else min(LED_W_THICK, WALL + (z - z_a))
    zs = [z_a + i * (z_top - z_a) / 8 for i in range(9)]
    outer = ell_loft(zs, WALL - 0.5)            # 0.5 into the wall (0.05 left slivers in the mesh)
    # ruled, through z_a itself (scb-bni.2): the smooth loft through z_a - 1
    # and zs[1] bulged in past the 45 degree line, so the band started at z_a
    # as a flat ledge 2.6 wide held on its outer side only, which printed onto
    # nothing in the 8 Dec LED channel test. Ruled, the shelf rises straight
    # from the wall at 45 degrees; above it (the lip, the channel) nothing moves
    inner = ell_loft([z_a - 1] + zs + [z_top + 1], w_in, ruled=True)
    band = outer - inner
    groove = ell_loft([lo, z_top + 1], WALL) - ell_loft([lo - 1, z_top + 2], WALL + P.LED_STRIP_T + P.LED_CHANNEL_FIT)
    band -= groove
    band -= port_sector()
    rel = band_reliefs(band)
    return band - rel if rel is not None else band


CORBEL_ANGLES = tuple(a + P.SPLIT_TURN for a in P.CORBEL_SPLITS)  # under the splits; not the fourth, over J12


def strip_path():
    """The LED strip's path round the base (scb-fob): its channel, the strip
    and LED_CHANNEL_FIT, from the channel's floor up past the plate's
    underside, the way the strip drops in. Only the band's outer wall may
    reach into it. 0.05 more on the inside for the lofts' facets."""
    lo = P.LED_BAND_Z[0]
    zs = [lo + i * (PLATE_BOT + 1.0 - lo) / 10 for i in range(11)]
    w_in = WALL + P.LED_STRIP_T + P.LED_CHANNEL_FIT + 0.05
    return ell_loft(zs, WALL - 0.3, ruled=True) - ell_loft([lo - 1] + zs + [PLATE_BOT + 2], w_in, ruled=True)


def board_boxes():
    """What stands on the board, as (x0, y0, x1, y1, top z), world frame:
    its parts (the real RevA's, pcb_parts(): a part turned off the axes as the
    box round it) and the lid's four pegs' tips (stage 21: until then the
    screws' pan heads, 5.6 across and 2.4 tall)."""
    out = []
    for _, _, s in pcb_parts():
        bb = s.bounding_box()
        out.append((bb.min.X, bb.min.Y, bb.max.X, bb.max.Y, bb.max.Z))
    r = P.PEG_D / 2
    for hx, hy in P.PCB_HOLES.values():
        bx, by = pcb_xy(hx, hy)
        out.append((bx - r, by - r, bx + r, by + r, BOARD_TOP + P.PEG_TIP))
    return out


def corbel_rs(ang):
    """A corbel's radii along its split (stage 15, scb-fob and scb-8ag; stage
    21, scb-aeh): r_in, its top's inner edge, CORBEL_TOP inside the strip's
    path where that is narrowest, the 4.0 under the plate (until stage 21 the
    plate screw's insert, with INSERT_WALL round it, set it 7.5 in); r_p,
    its pillar's inner face, CORBEL_CLEAR past the furthest the board or a
    part on it reaches under the corbel; and c, its 45 degree underside
    z = c - r over the board, CORBEL_CLEAR (square to it) from the board's
    top edge and every part's."""
    phi = math.radians(ang)
    u, v = (math.cos(phi), math.sin(phi)), (-math.sin(phi), math.cos(phi))
    w_in = WALL + P.LED_STRIP_T + P.LED_CHANNEL_FIT + 0.05
    r_path = min(ell_r(ell_ab(PLATE_BOT - 4.0 + i), phi) for i in range(5)) - w_in
    r_in = r_path - P.CORBEL_TOP
    h, cl = P.CORBEL_W / 2, P.CORBEL_CLEAR
    cl45 = cl * math.sqrt(2)                      # up the 45 degree line, for cl square to it
    cx, cy = 0.0, P.PCB_OFFSET_Y                  # the board: its circle and its flat
    reach, c = 0.0, 0.0
    for i in range(33):
        t = -h - cl + (2 * h + 2 * cl) * i / 32
        px, py = t * v[0] - cx, t * v[1] - cy
        b = u[0] * px + u[1] * py
        r = -b + math.sqrt(b * b - (px * px + py * py - P.PCB_R ** 2))
        if u[1] > 1e-9:
            r = min(r, (cy + P.PCB_FLAT - t * v[1]) / u[1])
        reach = max(reach, r)
    for x0, y0, x1, y1, top in board_boxes():
        for i in range(21):
            for j in range(21):
                x, y = x0 + (x1 - x0) * i / 20, y0 + (y1 - y0) * j / 20
                if abs(x * v[0] + y * v[1]) <= h + cl:
                    r = x * u[0] + y * u[1]
                    reach = max(reach, r)
                    c = max(c, r + top + cl45)
    c = max(c, reach + BOARD_TOP + cl45)
    return r_in, reach + cl, c


def corbel_xy(ang):
    """The middle of the corbel's top under split ang (degrees)."""
    r, t = corbel_rs(ang)[0] + P.CORBEL_TOP / 2, math.radians(ang)
    return r * math.cos(t), r * math.sin(t)


def port_cut(xc, w, z0, z_sh, r_bottom=0.0):
    """An opening through the back wall, along y: w wide, straight sides from
    z0 up to z_sh, then a 45 degree roof to a flat PORT_TOP_FLAT wide, so the
    base prints bottom down with nothing under the opening's top (scb-0md:
    their flat tops were cantilevers Bambu would support). r_bottom rounds
    the bottom corners."""
    f = P.PORT_TOP_FLAT
    z_top = z_sh + (w - f) / 2
    pts = [(-w / 2, z0), (w / 2, z0), (w / 2, z_sh), (f / 2, z_top), (-f / 2, z_top), (-w / 2, z_sh)]
    c = extrude(make_face(Polyline(*[(x, 0, z) for x, z in pts], close=True)), 20, dir=(0, 1, 0))
    if r_bottom:
        c = fillet(sorted(c.edges().filter_by(Axis.Y), key=lambda e: e.center().Z)[:2], r_bottom)
    return c.moved(Pos(xc, -60, 0))


def port_openings():
    """USB-C's and the barrel jack's openings, round the real J1 and J12
    (scb-1k8): {name: (x centre, width, bottom, shoulder, top)}. USB-C: the
    Fusion opening's width and bottom (USB_CUT), centred on J1; its roof
    clears the plug's overmold (USB_PLUG, rounded) by PORT_CLEAR. The barrel
    jack: J12's face plus PORT_CLEAR all round, its sides up past J12's top,
    because J12's nose sits in the wall (the wall leans in over it)."""
    out = {}
    x0, _, z0, x1, _, z1 = pcb_box("J1")
    xc, zc = (x0 + x1) / 2, (z0 + z1) / 2
    uw, uh, _ = P.USB_CUT
    pw, ph, pr = P.USB_PLUG
    c = P.PORT_CLEAR
    # the 45 degree roof x + z = k tangent to the overmold's top corner (its
    # arc, pr round, grown by c), and where it meets the opening's side
    k = (pw / 2 - pr) + (ph / 2 - pr) + (pr + c) * math.sqrt(2)
    z_sh = zc + k - uw / 2
    out["USB-C"] = (xc, uw, zc - uh / 2, z_sh, z_sh + (uw - P.PORT_TOP_FLAT) / 2)
    x0, _, z0, x1, _, z1 = pcb_box("J12")
    w = x1 - x0 + 2 * c
    out["barrel jack"] = ((x0 + x1) / 2, w, z0 - c, z1 + c, z1 + c + (w - P.PORT_TOP_FLAT) / 2)
    return out


def lid_lip_room():
    """The room the lid's lip goes up into, FIT round it (lid(): a ring from
    WALL + FIT to 2.0 further in, up to z 4.5). Its inside goes straight up
    from the lip's top (stage 19, scb-yx3): the lip leans in with the wall,
    so short of home its inside is further in than the room's was where it
    is, and it met the corbels' feet on the way up (5.6 mm3 1 mm short of
    home; found by base_snap_checks, which pushes the lid on straight)."""
    z1 = 4.5 + P.FIT
    a, b = ell_ab(z1)
    w = WALL + 2 * P.FIT + 2.0
    z0 = P.LID_FLOOR - 2
    inner = extrude(Plane.XY.offset(z0) * Ellipse(a - w, b - w), z1 + 1 - z0)
    return ell_loft([P.LID_FLOOR - 1, z1], WALL - 0.01) - inner


def corbels():
    """Three corbels under the switch plate at the split lines, where its
    snaps are (stage 21; until then its screws, each in an insert in the
    corbel's top). Stage 15 (scb-fob, scb-8ag): the corbel's outer face is the
    channel's inner lip carried up to the plate, so the strip drops in past
    it. Its foot is a pillar from the base's foot (z LID_FLOOR, on the bed
    and on the lid), CORBEL_CLEAR outside the board, and it reaches in over
    the board's edge on a 45 degree underside where it must, so the base
    still prints bottom down. Until stage 15 each corbel grew from the wall
    across the channel, 184.5 mm3 in the strip's way."""
    out = None
    h = P.CORBEL_W / 2
    for ang in CORBEL_ANGLES:
        r_in, r_p, c = corbel_rs(ang)
        R = 70.0
        if r_p <= r_in:                            # the board stops short: a plain pillar
            pts = [(r_in, PLATE_BOT), (r_in, P.LID_FLOOR), (R, P.LID_FLOOR), (R, PLATE_BOT)]
        else:
            pts = [(r_in, PLATE_BOT), (r_in, c - r_in), (r_p, c - r_p), (r_p, P.LID_FLOOR),
                   (R, P.LID_FLOOR), (R, PLATE_BOT)]
        cb = extrude(make_face(Polyline(*[(r, -h, z) for r, z in pts], close=True)), 2 * h, dir=(0, 1, 0))
        cb = cb.moved(Rot(0, 0, ang))
        out = cb if out is None else out + cb
    zs = [P.LID_FLOOR] + [r[0] for r in P.BASE_ELLIPSES if P.LID_FLOOR + 0.5 < r[0] < PLATE_BOT] + [PLATE_BOT + 1]
    return (out & ell_loft(zs, 1.0)) - strip_path() - lid_lip_room()


def wall_cuts():
    """USB-C and the barrel jack through the back wall (-y), each with a 45
    degree roof (port_cut)."""
    o = port_openings()
    xc, w, z0, z_sh, _ = o["USB-C"]
    usb = port_cut(xc, w, z0, z_sh, P.USB_CUT[2])
    xc, w, z0, z_sh, _ = o["barrel jack"]
    return usb + port_cut(xc, w, z0, z_sh)


# (The rocker's pad, opening and checks left the base in stage 18, scb-d5u: it fits
# nowhere on the base against the real board. Its numbers stay in params.py for the head.)


def lip_rs():
    """The lip's inside radius (the plate's cavity, straight up) and its outside
    where it is thinnest (LIP_WALL_MIN over it)."""
    r_i = P.BTN_R_OUT + P.LIP_GAP
    return r_i, r_i + P.LIP_WALL_MIN


def lip_top(r):
    """The lip's top at radius r: the caps' dome at rest, carried out over it."""
    return CAP_U + P.CAP_SKIRT + dome_h(r)


def taper_fit():
    """The taper above the original rim (stage 11b, Adam: "continue the tapering
    all the way from the base to the top of the side"): each semi-axis carries
    on at the original's own slope at the rim (its last 1 mm), easing off as
    s0 exp(-dz / tau), so the flank has no kink and keeps thinning to the top.
    tau is chosen so the narrower semi-axis (y) ends at the lip's top exactly
    LIP_WALL_MIN outside the lip's inside. Returns (z0, (a0, b0), (sa, sb),
    tau, z_top): z_top is where the lip's top meets the flank along y."""
    (z1, a1, b1), (z0, a0, b0) = P.BASE_ELLIPSES[-2], P.BASE_ELLIPSES[-1]
    sa, sb = (a1 - a0) / (z0 - z1), (b1 - b0) / (z0 - z1)
    r_i, r_t = lip_rs()
    z_top = lip_top(r_t)
    L, D = z_top - z0, b0 - r_t
    lo, hi = 0.01, 100.0                    # drop s tau (1 - exp(-L/tau)) grows with tau
    for _ in range(60):
        tau = (lo + hi) / 2
        if sb * tau * (1 - math.exp(-L / tau)) > D:
            hi = tau
        else:
            lo = tau
    return z0, (a0, b0), (sa, sb), tau, z_top


def taper_ab(z):
    z0, (a0, b0), (sa, sb), tau, _ = taper_fit()
    f = tau * (1 - math.exp(-(z - z0) / tau))
    return a0 - sa * f, b0 - sb * f


def above_dome():
    """Everything above the caps' dome surface at rest, carried outwards flat:
    cut from the base, it makes the lip's top follow the dome."""
    # the dome's own samples from r 44 out (CAP_DOME, straight between them,
    # as near 0.03 as its spline); a fine polyline here made OCCT's cut and
    # intersect silently return nothing (stage 11b)
    rs = sorted({r for r, _ in P.CAP_DOME if 44.0 <= r <= P.BTN_R_DOME} | {44.0, P.BTN_R_DOME})
    pts = [(r, lip_top(r)) for r in rs] + [(54.0, lip_top(54.0)), (54.0, 60.0), (44.0, 60.0)]
    return revolve(make_face(Polyline(*[(r, 0, z) for r, z in pts], close=True)), Axis.Z, 360)


def lip_wall_least():
    """The lip's thinnest wall at its top: (mm, degrees). At each angle the
    flank's radius where it meets the lip's top (z = lip_top(r))."""
    r_i = lip_rs()[0]
    out = []
    for d in range(0, 360, 2):
        phi, r = math.radians(d), 47.0
        for _ in range(6):
            r = ell_r(ell_ab(lip_top(r)), phi)
        out.append((r - r_i, d))
    return min(out)


def outside_r(z, phi):
    """The base's outside at height z and polar angle phi: the original flank,
    and the lip's taper above the rim."""
    a, b = ell_ab(z)
    return a * b / math.hypot(b * math.cos(phi), a * math.sin(phi))


def oval(a, b):
    """An ellipse, or a circle when its semi-axes are equal: OCCT's ellipse of
    equal axes cuts into an invalid solid (stage 11, once the plate's cavity
    became round with the collar's shelf gone)."""
    return Circle((a + b) / 2) if abs(a - b) < 0.01 else Ellipse(a, b)


def ell_r(ab, phi):
    a, b = ab
    return a * b / math.hypot(b * math.cos(phi), a * math.sin(phi))


def wall_zs():
    """Heights from the plate's underside to the rim, every 0.02."""
    n = int((RIM_Z - PLATE_BOT) / 0.02)
    return [PLATE_BOT + i * (RIM_Z - PLATE_BOT) / n for i in range(n + 1)]


def plate_cavity():
    """The base's inside from the plate's underside up past the rim (stage 6):
    straight up, so the plate drops in square, PLATE_WALL inside the outside
    where that is narrowest. The base narrows towards the rim, so before stage 6
    the plate (90.3 along y) was wider than the rim's opening (89.0) and could
    only go in tilted. The semi-axes, along x and y."""
    zs = wall_zs()
    return tuple(min(outside_r(z, phi) for z in zs) - P.PLATE_WALL for phi in (0.0, math.pi / 2))


def plate_outline():
    a, b = plate_cavity()
    return a - P.PLATE_EDGE_FIT, b - P.PLATE_EDGE_FIT


def plate_wall_least():
    """The thinnest base wall beside and above the plate: (mm, z, degrees)."""
    cav = plate_cavity()
    return min((outside_r(z, math.radians(d)) - ell_r(cav, math.radians(d)), round(z, 2), d)
               for z in wall_zs()[::5] for d in range(0, 360, 3))


# ---------------------------------------------------------------- which way round (stage 23)
def arrows():
    """Every push fit's two orientation arrows (stage 23, scb-6cl; Adam, 10
    Dec 2026: a block arrow on both parts, pointing the same way and lined
    up when the joint is home, where it won't be seen once assembled). Each
    (joint, part, frame, length, width, origin, along, normal, deep, r,
    where): cut deep into part's face whose outward normal is normal,
    centred on origin and pointing along along; frame "head" is the head's
    own (TILT takes it to the world); r, the face's round about the z axis
    (the stem's pole), else the face is flat. arrow_axes() gives each
    joint's push. Every arrow but A's on the head's lid is on an upright face as it
    prints or on a top face: one pointing up has 45 degree ceilings, one
    across has ceilings ARROW_DEEP wide (bridges)."""
    D, d = P.ARROW_DEEP, P.ARROW_DEEP_THIN
    t = math.radians(90.0 + P.SPLIT_TURN)              # the front corbel's split (80 degrees)
    u, v = (math.cos(t), math.sin(t), 0.0), (-math.sin(t), math.cos(t), 0.0)
    r_c = corbel_rs(90.0 + P.SPLIT_TURN)[0] + 0.7 + 7.5 / 2
    z_c = P.LID_FLOOR + 4.5
    # (6.5 long: at 7.5 the arrow's tail left 0.7 of the corbel's inner end, a thin wall (scb-21j); now 1.2)

    def at(r, side=0.0, z=0.0):
        return (r * u[0] + side * v[0], r * u[1] + side * v[1], z)
    k = (math.cos(math.radians(P.KEY_ANGLE)), math.sin(math.radians(P.KEY_ANGLE)), 0.0)
    rk = P.SPIGOT_R + 1.0                              # the key's face
    L = P.STEM_SPIGOT_L
    (cx, cy, cz), _ = head_box()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    x_r = -(P.LID_SNAP_X - P.LID_RIB[0] / 2)           # the bottom left rib's inner face (from behind)
    r_sl = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    up = (0.0, 0.0, 1.0)
    W, H = "world", "head"
    return [
        ("A", "head_lid", H, 14.0, 9.0, (x_r, y_p, cz - a_out + P.HOOK_T + 10.0), up, (0.0, 1.0, 0.0), D, None,
         "on the lid's inside face, bottom left seen from behind, over the bottom left arm, pointing up; "
         "inside the head once the lid is on"),
        ("A", "head", H, 8.5, 6.0, (x_r, y_g - 3.5, cz - A - 0.9 - 4.25), up, (1.0, 0.0, 0.0), D, None,
         "on the bottom left rib's inner face, just in from the opening, pointing up; under the printer"),
        ("B", "lid", W, 8.5, 6.5, at(33.0, 0.0, ballast_top()), u, up, D, None,
         "on the lid's front ballast rim, in front of the board's flat, pointing out at the front corbel's "
         "foot (12 o'clock); inside the base once the lid is on"),
        ("B", "base", W, 6.5, 5.5, at(r_c, -P.CORBEL_W / 2, z_c), u, (-v[0], -v[1], 0.0), D, None,
         "on the front corbel's right side (from above, the front away), low, pointing out (12 o'clock); inside "
         "the base, between the lid and the switch plate"),
        ("C", "plate", W, 7.4, 6.0, at(20.3, 0.0, PLATE_TOP), u, up, d, None,
         "on the plate's top on the front split, from the spigot out, pointing at the front corbel "
         "(12 o'clock); under the stem's pole"),
        ("C", "base", W, 6.5, 5.5, at(r_c, P.CORBEL_W / 2, z_c), u, v, D, None,
         "on the front corbel's left side (from above, the front away), low, pointing out (12 o'clock); inside "
         "the base, between the lid and the switch plate"),
        ("F", "plate", W, 10.0, 2.8, (rk * k[0], rk * k[1], PLATE_TOP + L / 2), up, k, d, None,
         "on the plate's spigot's key, pointing up; in the stem's socket"),
        ("F", "stem", W, 9.0, 5.0, (P.POLE_R * k[0], P.POLE_R * k[1], (PLATE_TOP + POLE_TOP) / 2), up, k, D,
         P.POLE_R, "on the stem's pole over its socket's key slot, pointing up; behind the caps (5 wide: the "
         "stem's seam is at y 3, so the arrow stays whole on the back half)"),
        ("G", "stem", H, 10.0, 2.8, (rk * k[0], rk * k[1], HEAD_Z0 + L / 2), up, k, d, None,
         "on the stem's top spigot's key, pointing up; in the head's sleeve"),
        ("G", "head", H, 8.0, 3.6, (r_sl, -0.5, HEAD_Z0 + P.HEAD_WALL + 1.1 + 4.0), up, (1.0, 0.0, 0.0), D,
         None, "on the sleeve's outside beside its key slot (stage 25c: the hairpin's guide slot now runs where "
         "it was, y 2 to 5, and the sleeve is trimmed to 13.8 over the spigot), inside the head, pointing up; "
         "seen through the open back while the head goes on, under the printer once it is in"),
        # joint H, the stem's two halves (stage 25c): on the foot's flat underside, hidden once the stem is on the
        # plate, each half's arrow pointing at the seam, the tips 1.0 apart (the build cuts both into the whole
        # stem; the seam, 0.2 wide, falls between them)
        ("H", "stem", W, 6.0, 3.0, (18.0, P.SEAM_Y + 0.8 + 3.0, PLATE_TOP), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0), D,
         None, "on the front half's underside, 18 out at +x, pointing at the seam; hidden by the plate"),
        ("H", "stem", W, 6.0, 3.0, (18.0, P.SEAM_Y - 0.8 - 3.0, PLATE_TOP), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0), D,
         None, "on the back half's underside, 18 out at +x, pointing at the seam; hidden by the plate"),
    ]


ARROWS_MEET = ("H",)    # joints whose two arrows point at each other (the guide, 13 Dec), not the same way


def arrow_axes():
    """Each push fit's axis, world (point, direction): the way its arrows
    line up (stage 23). A, the head's lid, pushes in along the head's y."""
    o = TILT * Pos(0, 0, 0)
    (cx, cy, cz), _ = head_box()

    def tilt(v):
        return (TILT * Pos(*v)).position - o.position
    z = Vector(0, 0, 1)
    return {"A": ((TILT * Pos(cx, 0, cz)).position, tilt((0, 1, 0))), "B": (Vector(0, 0, 0), z),
            "C": (Vector(0, 0, 0), z), "F": (Vector(0, 0, 0), z), "H": (Vector(0, 0, 0), Vector(0, -1, 0)),
            "G": ((TILT * Pos(0, 0, HEAD_Z0)).position, tilt((0, 0, 1)))}


def arrow_cut(length, width, origin, along, normal, deep, r=None, out=0.5, inn=None):
    """A block arrow (stage 23): a 90 degree head width across, its shaft half
    as wide, length from tail to tip along along, centred on origin; the solid
    from out over its face to inn into it (inn None: deep). On a round face
    (r, about the z axis) both are taken square to the face."""
    inn = deep if inn is None else inn
    n, a = Vector(*normal).normalized(), Vector(*along).normalized()
    h, s = width / 2, width / 4
    x0, x1 = -length / 2, length / 2
    pts = [(x0, -s), (x1 - h, -s), (x1 - h, -h), (x1, 0), (x1 - h, h), (x1 - h, s), (x0, s)]
    o = Vector(*origin)
    if r is None:
        pl = Plane(origin=o + n * out, x_dir=a, z_dir=n)
        return extrude(pl * make_face(Polyline(*pts, close=True)), amount=out + inn, dir=tuple(-n))
    sag = r - math.sqrt(r * r - h * h)
    pl = Plane(origin=o + n * (out + 0.01), x_dir=a, z_dir=n)
    prism = extrude(pl * make_face(Polyline(*pts, close=True)), amount=out + inn + sag + 0.02, dir=tuple(-n))
    return prism & (Cylinder(r + out, 400) - Cylinder(r - inn, 401))


def cut_arrows(part, name, frame="world", joints=None):
    """part with its arrows (arrows()) cut in, joints' only if given; frame,
    the part's own."""
    for j, p, f, *spec, _ in arrows():
        if p == name and (joints is None or j in joints):
            c = arrow_cut(*spec)
            part -= c.moved(TILT) if f == "head" and frame == "world" else c
    return part


def arrow_checks(fast=False):
    """Stage 23 (scb-6cl): each push fit has an arrow on both its parts, the
    two pointing the same way (within 11 degrees) and lined up: at the same
    angle round the joint's axis (within 15) if they point along the push,
    else on one line (within 5) seen along it. Unless fast, each lies wholly
    in its face: its floor 0.3 deep and a rim round it solid, the 0.5 over
    it clear. Returns (fails, notes)."""
    fails, notes = [], []
    if P.KEY_ANGLE != 0.0:
        fails.append("arrows: G's on the head's sleeve is on its flat at +x, so KEY_ANGLE must be 0")
    o = TILT * Pos(0, 0, 0)

    def world(f, c, v):
        if f != "head":
            return Vector(*c), Vector(*v)
        return (TILT * Pos(*c)).position, (TILT * Pos(*v)).position - o.position
    got = {}
    for j, p, f, ln, w, c, a, n, dp, r, where in arrows():
        got.setdefault(j, []).append((p, *world(f, c, a)))
        notes.append(f"arrow {j} ({ln:g} x {w:g}, {dp:g} deep): {where}")
    for j, (pt, ax) in arrow_axes().items():
        two = got.get(j, [])
        if len(two) != 2:
            fails.append(f"arrows: joint {j} has {len(two)} arrows, not one on each part")
            continue
        (p1, c1, d1), (p2, c2, d2) = two
        d1, d2, ax = d1.normalized(), d2.normalized(), ax.normalized()
        want = -1.0 if j in ARROWS_MEET else 1.0
        if want * d1.dot(d2) < 0.98:
            fails.append(f"arrows: {j}'s on the {p1} and the {p2} point {math.degrees(math.acos(max(-1, min(1, d1.dot(d2))))):.0f} "
                         f"degrees apart (they should {'meet, tips to tips' if j in ARROWS_MEET else 'point the same way'})")
        if abs(d1.dot(ax)) > 0.9:
            e1, e2 = c1 - pt, c2 - pt
            e1, e2 = e1 - ax * e1.dot(ax), e2 - ax * e2.dot(ax)
            off = math.degrees(math.acos(max(-1.0, min(1.0, e1.normalized().dot(e2.normalized())))))
            if off > 15.0:
                fails.append(f"arrows: {j}'s on the {p1} and the {p2} are {off:.0f} degrees apart round its axis")
        else:
            e = c2 - c1
            e -= ax * e.dot(ax)
            dd = (d1 - ax * d1.dot(ax)).normalized()
            off = (e - dd * e.dot(dd)).length
            if off > 5.0:
                fails.append(f"arrows: {j}'s on the {p1} and the {p2} are {off:.1f} off one line, seen along its push")
    if fast:
        return fails, notes
    body, hl = head_local()
    shapes = {"base": (base()[0], "world"), "lid": (lid()[0], "world"), "plate": (plate()[0], "world"),
              "stem": (stem()[0], "world"), "head": (body, "head"), "head_lid": (hl, "head")}
    for j, p, f, ln, w, c, a, n, dp, r, where in arrows():
        s, frame = shapes[p]

        def piece(length, width, out, inn):
            q = arrow_cut(length, width, c, a, n, dp, r, out, inn)
            return q.moved(TILT) if f == "head" and frame == "world" else q
        clear = vol(piece(ln, w, 0.5, -0.05) & s)
        floor = piece(ln, w, -(dp + 0.02), dp + 0.3)
        rim = piece(ln + 0.8, w + 0.8, -0.05, dp) - piece(ln, w, 0.0, dp + 0.1)
        f_in, r_in = vol(floor & s) / vol(floor), vol(rim & s) / vol(rim)
        if clear > 0.01 or f_in < 0.99 or r_in < 0.99:
            fails.append(f"arrows: {j}'s on the {p} is not wholly in its face ({clear:.2f} mm3 over it, "
                         f"{100 * f_in:.0f}% of its floor and {100 * r_in:.0f}% of its rim solid)")
    return fails, notes


def base_shell():
    # the sections above the lid (stage 4: was >= 2.0, which put z 2.05 after
    # LID_FLOOR 2.5, so the loft folded back on itself at the foot and the
    # base was not a closed solid; found writing its print file)
    # (stage 6: and 0.5 clear of it, or LID_FLOOR 2.0 puts a section 0.05 under z 2.05's)
    zs = [r[0] for r in P.BASE_ELLIPSES if r[0] > P.LID_FLOOR + 0.5]
    z_top = taper_fit()[4]                  # on up the lip, one loft (stage 11b)
    ext = [P.BASE_H + (z_top - P.BASE_H) * i / 6 for i in range(1, 7)] + [z_top + 1.0]
    outer = ell_loft([P.LID_FLOOR] + zs + ext, 0.0)
    inner = ell_loft([P.LID_FLOOR - 1] + zs[:-1] + [P.BASE_H + 1], WALL)
    shell = outer - inner
    shell += led_band()
    shell += corbels()
    shell += base_catches()                 # stage 19 (scb-yx3): the lid's snaps click over these
    shell -= extrude(Plane.XY.offset(PLATE_BOT) * oval(*plate_cavity()), RIM_Z + 10 - PLATE_BOT)
    shell += plate_catches()                # stage 21 (scb-aeh): the plate's hooks click under these
    shell -= above_dome()
    shell -= wall_cuts()
    shell -= plate_slots()                  # scb-gz3: the plate's back tongues
    return cut_arrows(shell, "base")        # stage 23 (scb-6cl): B's and C's


def base():
    shell = cached("base", base_shell)
    return [named(shell, "Base shell", "white")]


# ---------------------------------------------------------------- the switch plate
def stab_hole(x, y, t, z0):
    """The sofa's Gateron stabiliser cutout (main opening, wire slot, wedge
    notches), each edge MX_HOLE_FIT / 2 out. Local frame, y + away from the wire."""
    F = P.MX_HOLE_FIT
    sw, sr = P.STAB_SLOT
    lw, l0, l1 = P.STAB_LUG
    c = Box(P.STAB_W + F, P.STAB_N + P.STAB_S + F, t).moved(Pos(x, y + (P.STAB_N - P.STAB_S) / 2, z0 + t / 2))
    c += Box(sw + F, sr - P.STAB_S + F / 2, t).moved(Pos(x, y - (sr + P.STAB_S) / 2 - F / 4, z0 + t / 2))
    c += Box(lw + F, l1 - l0 + F, t).moved(Pos(x, y + (l0 + l1) / 2, z0 + t / 2))
    return c


def key_cutouts(k, t, z0):
    """One key's MX hole, two stabiliser cutouts and the wire's slot, world frame."""
    F = P.MX_HOLE_FIT
    o = P.STAB_OFFSET_2U
    S = P.MX_SWITCH_FIT                    # the switch hole's own fit (8 Dec test print)
    c = Box(P.MX_HOLE + S, P.MX_HOLE + S, t).moved(Pos(0, P.SW_R, z0 + t / 2))
    for s in (-1, 1):
        c += stab_hole(s * o, P.SW_R, t, z0)
    c += Box(2 * o, P.STAB_CHANNEL + F, t).moved(Pos(0, P.SW_R, z0 + t / 2))
    return c.moved(cap_frame(k))


def plate_collar(z0, socket=False):
    """Joint F only (scb-ln4). Keep the underside flat for printing and the
    switches on their original 1.5 web. The foot still seats on the plate
    outside the collar. Offset its 45 degree entry by FIT normal to the
    slope, continuing past the bed and into the socket to avoid a ledge."""
    h = P.PLATE_COLLAR_H
    rim = P.SPIGOT_R + P.PLATE_COLLAR_LAND + h
    # A sharp corner here just moves the bending notch out to the plate.
    # The blend centre is one radius above the plate and one off the slope.
    blend = P.PLATE_COLLAR_BLEND
    toe = rim + (math.sqrt(2) - 1) * blend
    if socket:
        # Clear even the toe with a straight, printable 45 degree roof.
        rim = toe + math.sqrt(2) * P.FIT
        h = rim - P.SPIGOT_R
        return Cone(rim + P.FIT, P.SPIGOT_R, h + P.FIT).moved(Pos(0, 0, z0 + (h - P.FIT) / 2))

    def at(t):
        return (toe - blend * math.sin(t), 0, z0 + blend * (1 - math.cos(t)))

    top = (rim - h, 0, z0 + h)
    axis = (0, 0, z0)
    profile = Wire([Line(axis, at(0)), ThreePointArc(at(0), at(math.pi / 8), at(math.pi / 4)),
                    Line(at(math.pi / 4), top), Line(top, (0, 0, z0 + h)), Line((0, 0, z0 + h), axis)])
    return revolve(make_face(profile), Axis.Z)


def spigot(z0, length, name_fit=0.0, back=90.0, *, collar=False):
    """A keyed spigot r SPIGOT_R pointing up from z0, bore through, with two
    moulded snap arms (the guide's pattern) at its top. Each arm is a curved
    piece of the spigot's wall, SNAP_T thick and SNAP_ARC long, held at its
    root and free at its tip, so it bends inwards along its print layers. Its
    underside rises at 45 degrees from the root, in steps of 0.4 along for 0.4
    up, so each layer of the arm stands on the one below; the slit under it
    follows SNAP_SLIT lower, and SNAP_BACK opens behind it. A hook flush with
    the tip, a 45 degree lead-in on top and its underside back degrees from
    the push (stage 21, STEM_RELEASE: until then square), clicks into the
    socket's groove (socket_cut), and a firm pull frees it.

    scb-sjo (9 Dec 2026): until then 9.6 of a 14 mm arm hung flat over its
    slit, held at the root alone, and the lead-in's chamfer missed the hook by
    0.8, so the hook met the socket's mouth square and could not go in."""
    r = P.SPIGOT_R
    if length < P.SNAP_FLOOR + P.SNAP_SLIT + P.SNAP_ARC + P.SNAP_H - 1e-6:
        sys.exit(f"spigot: {length} is too short for a 45 degree arm {P.SNAP_ARC} long")
    s = Cylinder(r, length).moved(Pos(0, 0, z0 + length / 2))
    s += Box(P.STEM_KEY_W, 1.2, length).moved(Pos(0, r + 0.4, z0 + length / 2)).moved(Rot(0, 0, P.KEY_ANGLE - 90))  # the key
    slit_r = r + 2
    if collar:
        # Form the foot BEFORE the slits so even the lowest steps stay open.
        s += plate_collar(z0)
        slit_r += P.PLATE_COLLAR_H + P.PLATE_COLLAR_LAND
    top = z0 + length
    r_back = r - P.SNAP_T - P.SNAP_BACK
    n = math.ceil(P.SNAP_ARC / 0.4 - 1e-6)

    def sector(r0, r1, t0, t1, z_lo, z_hi):
        return extrude(Plane.XY.offset(z_lo) * make_face(Polyline(
            (r0 * math.cos(t0), r0 * math.sin(t0)), (r1 * math.cos(t0), r1 * math.sin(t0)),
            (r1 * math.cos(t1), r1 * math.sin(t1)), (r0 * math.cos(t1), r0 * math.sin(t1)), close=True)), z_hi - z_lo)

    for side in P.SNAP_ANGLES:
        a0 = math.radians(side) - (P.SNAP_ARC + P.SNAP_END) / r / 2    # the root
        slit = None
        for i in range(n + 1):
            s0, s1 = (P.SNAP_ARC * i / n, P.SNAP_ARC * (i + 1) / n) if i < n else (P.SNAP_ARC, P.SNAP_ARC + P.SNAP_END)
            t0, t1 = a0 + s0 / r, a0 + s1 / r
            under = top - P.SNAP_H - (P.SNAP_ARC - min(s0, P.SNAP_ARC))   # 45 degrees from the root
            cut = sector(r_back, slit_r, t0, t1, under - P.SNAP_SLIT, top + 1)
            if i < n:                                   # the last step is the gap at the tip
                cut -= sector(r - P.SNAP_T, r + 0.01, t0, t1, under, top + 1)
            slit = cut if slit is None else slit + cut
        s -= slit
        # the hook, flush with the arm's tip (stage 21; it was 1.2 back), 0.3 into
        # the arm (stage 4: at 0.005 into it, each hook was a loose solid), its
        # underside the release face
        ta = a0 + (P.SNAP_ARC - P.STEM_HOOK_W / 2) / r
        h = P.SNAP_HOOK
        z_u = top - 2.8
        rise = h / math.tan(math.radians(back)) if back < 89.99 else 0.0
        pts = [(r - 0.3, z_u)] + ([(r, z_u)] if rise else []) + \
            [(r + h, z_u + rise), (r + h, top - 1.2 - h), (r, top - 1.2), (r - 0.3, top - 1.2)]
        hook = extrude(Plane.YZ * make_face(Polyline(*pts, close=True)), P.STEM_HOOK_W / 2, both=True)
        s += hook.moved(Rot(0, 0, math.degrees(ta) - 90))
    s -= Cylinder(P.CABLE_BORE / 2, length * 3).moved(Pos(0, 0, z0 + length / 2))
    return s


def groove_floor(top, rho, back):
    """A stem joint's groove floor at radius rho (stage 21, scb-z2i): 0.1
    under the hooks' release face, back degrees from the push, which leaves
    the spigot's face (SPIGOT_R) at top - 2.8; flat at top - 2.9 if square."""
    rise = (rho - P.SPIGOT_R) / math.tan(math.radians(back)) if back < 89.99 else 0.0
    return top - 2.9 + rise


def socket_cut(z0, length, back=90.0):
    """The socket a spigot from z0 pushes up into: FIT round it and its key,
    a groove for the hooks, its floor the cone their release faces bear on
    (stage 21; until then flat, for square hooks), and a 45 degree roof so it
    prints."""
    r = P.SPIGOT_R + P.FIT
    c = Cylinder(r, length + 0.5).moved(Pos(0, 0, z0 + (length + 0.5) / 2 - 0.01))
    c += Cone(r, P.CABLE_BORE / 2, r - P.CABLE_BORE / 2).moved(Pos(0, 0, z0 + length + 0.5 + (r - P.CABLE_BORE / 2) / 2 - 0.01))
    c += Box(P.STEM_KEY_W + 2 * P.FIT, 1.2 + P.FIT + 0.4, length + 0.5).moved(Pos(0, r + 0.6, z0 + (length + 0.5) / 2 - 0.01)).moved(Rot(0, 0, P.KEY_ANGLE - 90))
    top = z0 + length
    # groove: square floor (holds), 45 degree roof (prints)
    # (stage 3: the floor was 0.7 above the hook's underside, so the spigot
    # could never seat; now 0.1 below it. The hook spans top - 2.8 to top - 1.2)
    g_lo = top - 2.8 - 0.1
    r_g = r + P.SNAP_HOOK + 0.2
    if back >= 89.99:
        g = Cylinder(r_g, 1.8).moved(Pos(0, 0, g_lo + 0.9))
        g += Cone(r_g, r, P.SNAP_HOOK + 0.2).moved(Pos(0, 0, g_lo + 1.8 + (P.SNAP_HOOK + 0.2) / 2))
        return c + g
    r0 = r - 0.01
    prof = [(r0, groove_floor(top, r0, back)), (r_g, groove_floor(top, r_g, back)), (r_g, g_lo + 1.8),
            (r0, g_lo + 1.8 + r_g - r0)]
    g = revolve(make_face(Polyline(*[(x, 0, z) for x, z in prof], close=True)), Axis.Z, 360)
    return c + g


def bundle_d(n):
    """A loose bundle of n leads, as one round: WIRE_OD x sqrt(n) x 1.15."""
    return P.WIRE_OD * math.sqrt(n) * 1.15 if n else 0.0


def bore_passes():
    """Stage 25c (scb-4zi): the plugs never pass the stem, which is in two halves
    with the leads laid in; each plug stays in the head or the base. The same
    sums prove the openings into them, the plate's spigot hole at the base
    (the deck's hole, CABLE_BORE) and the head's sleeve, each the bore's
    round, pass every plug with its leads beside it and the strip's housing
    (the strictest case: the strip does not go through them). The housings go through the round bore one at a time, biggest first
    (J8's PH-5, then J9's XH-2), each pressed against the back wall, past the
    LED strip's housing on the front wall (stage 15: its lips' back face,
    led_stem_section) and the leads already through. A housing w x d sits
    with its far edge on the chord where it is w wide; what is left of the
    bore past it must take the strip's housing and the bundle."""
    out = []
    already = 0
    passes = (("J8's PH-5 housing", P.PH5_HOUSING, 5), ("J9's XH-2 housing", P.XH2_HOUSING, 2),
              ("the rocker's 2 leads (J2), bare ends first", (2 * P.WIRE_OD, P.WIRE_OD), P.ROCKER_LEADS))
    for what, (w, d), n in passes:
        left, need = bore_pass(w, d, already)
        out.append((what, left >= need, f"bore {P.CABLE_BORE}: {what} passes with {left:.2f} left beside it, "
                                         f"the strip's housing and {already} leads need {need:.2f}"))
        already += n
    return out


def bore_pass(w, d, already, bore=None):
    """What a housing w x d leaves beside it in the bore, pressed against its
    back wall with CONNECTOR_CLEAR round it, and what the strip's housing and
    `already` leads need there: (left, need). bore: another bore's diameter,
    the strip's housing on its front wall as led_stem_section() puts it."""
    R = (bore or P.CABLE_BORE) / 2
    c = P.CONNECTOR_CLEAR
    sw = P.LED_STRIP_W + P.LED_CHANNEL_FIT
    y_b = math.sqrt(R * R - (sw / 2) ** 2) - (P.LED_STRIP_T + P.LED_CHANNEL_FIT) - P.LED_STEM_LIP[1]
    half = w / 2 + c
    if half >= R:
        return -1.0, 0.0
    return R + math.sqrt(R * R - half * half) - d - c, R - y_b + bundle_d(already)


def rocker_bore_options():
    """Stage 18 (scb-d5u): the rocker's leads up the bore, the other ways
    they could go than bare: with J2's XH-2 housing on, or crimped (XH_CRIMP),
    after J8's and J9's seven leads; and the bore that would pass the
    housing, with the neck's wall it leaves. [(what, left, need)], bore, wall."""
    out = []
    for what, (w, d) in (("J2's XH-2 housing on", P.XH2_HOUSING), ("crimped, no housing", P.XH_CRIMP)):
        left, need = bore_pass(w, d, 7)
        out.append((what, left, need))
    bore = P.CABLE_BORE
    while True:
        left, need = bore_pass(*P.XH2_HOUSING, 7, bore)
        if left >= need:
            break
        bore += 0.05
    return out, bore, (P.STEM_D - bore) / 2


def bore_blocked(part, print_file):
    """Light down the bore (scb-j1e): rays along its path through the part's
    mesh, the print file's (PRINT_MESH, made afresh, scb-7hy) or the
    viewer's (0.001 relative, as build123d asks; any older mesh dropped), on
    rings out to 0.3 inside the bore's wall. Up the axis from under the socket
    to the plane that halves the head's lean, then along the tilted axis past
    the spigot's top. Returns (rays, the rays that meet a triangle). The B-rep
    was clear when Adam saw the half moon; only its mesh was not, so the mesh
    is what is checked. Stage 15: no rays through the LED strip's housing
    (within 0.3 of it), and three more down its slot, where the strip slides."""
    import numpy as np
    from OCP.BRepTools import BRepTools
    if print_file:
        vs, ts = mesh_afresh(part, *P.PRINT_MESH).tessellate(*P.PRINT_MESH)
    else:
        BRepTools.Clean_s(part.wrapped)
        vs, ts = part.tessellate(0.001, 0.1)
    V = np.array([(v.X, v.Y, v.Z) for v in vs])
    T = V[np.array(ts)]
    a, e1, e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    R = P.CABLE_BORE / 2 - 0.3
    sw, sd, y_f, y_b, half = led_stem_section()
    pts = [(0.0, 0.0)] + [(rr * math.cos(t), rr * math.sin(t)) for rr in (R / 3, 2 * R / 3, R)
                          for t in np.linspace(0, 2 * math.pi, int(8 * rr) + 6, endpoint=False)]
    pts = [p for p in pts if not in_led_housing(*p)] + [(x, y_f - sd / 2) for x in (-sw / 2 + 0.3, 0.0, sw / 2 - 0.3)]
    k = math.tan(math.radians(P.HEAD_TILT / 2))
    c, s = math.cos(math.radians(P.HEAD_TILT)), math.sin(math.radians(P.HEAD_TILT))

    def tilt(x, y, z):                     # TILT: about x through (0, 0, HEAD_Z0)
        return np.array([x, y * c - (z - HEAD_Z0) * s, HEAD_Z0 + y * s + (z - HEAD_Z0) * c])

    blocked, n = [], 0
    for x, y in pts:
        for p0, p1 in ((np.array([x, y, PLATE_TOP - 1]), np.array([x, y, HEAD_Z0 + y * k])),
                       (tilt(x, y, HEAD_Z0 - y * k), tilt(x, y, HEAD_Z0 + P.STEM_SPIGOT_L + 5))):
            n += 1
            d = p1 - p0                    # Moller-Trumbore, every triangle at once
            pv = np.cross(d, e2)
            det = (e1 * pv).sum(1)
            ok = np.abs(det) > 1e-12
            inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
            tv = p0 - a
            u = (tv * pv).sum(1) * inv
            qv = np.cross(tv, e1)
            v = (qv * d).sum(1) * inv
            t = (qv * e2).sum(1) * inv
            hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6) & (t < 1 - 1e-6)
            if hit.any():
                blocked.append((tuple(p0.round(2)), tuple((p0 + d * t[hit].min()).round(2))))
    return n, blocked


def plate_margins():
    """For each key: the least plate between its cutouts (MX hole, both
    stabilisers' openings and the wire's slot) and the plate's edge, and the
    least past the MX hole alone."""
    edge = (Plane.XY.offset(PLATE_TOP) * oval(*plate_outline())).wires()[0]
    S = P.MX_SWITCH_FIT
    out = []
    for k in range(4):
        mx = Box(P.MX_HOLE + S, P.MX_HOLE + S, 1.0).moved(Pos(0, P.SW_R, PLATE_TOP)).moved(cap_frame(k))
        # (distance to an edge, a wire: no solid to lie inside, so plain distance_to is exact; scb-vg28)
        out.append((key_cutouts(k, 1.0, PLATE_TOP - 0.5).distance_to(edge), mx.distance_to(edge)))
    return out


def beam(a, t, height, y, n=600):
    """A snap arm as a cantilever, t thick, height(s) tall s from its root,
    bent y at a from its root by a load there (stage 21, scb-fa4): (its
    stiffness there N/mm, the force N, the most strain along it). E SNAP_E.
    The load is where the catch bears going in: the hook's near end, as the
    hook runs along the arm and the catch covers it, so the hook's near end
    must clear the catch first."""
    ds = a / n
    ss = [(i + 0.5) * ds for i in range(n)]
    c = sum((a - s) ** 2 / (P.SNAP_E * height(s) * t ** 3 / 12) * ds for s in ss)
    k = 1 / c
    f = k * y
    return k, f, max(6 * f * (a - s) / (P.SNAP_E * height(s) * t * t) for s in [0.0] + ss)


def slide(deg, mu=None, back=False):
    """The force along the push, per N the arm presses square to its face, on
    a face deg from the push (stage 21): pushing past it, (tan + mu) / (1 - mu
    tan); with back, the push it gives back when the arm springs home over it,
    (tan - mu) / (1 + mu tan). Square (90) never slides: None."""
    mu = P.SNAP_MU if mu is None else mu
    t = math.tan(math.radians(deg))
    if back:
        return (t - mu) / (1 + mu * t)
    return None if mu * t >= 1 else (t + mu) / (1 - mu * t)


def stem_hook_span():
    """The stem's hook along its arm (stage 21): (its near end, its far end)
    from the arm's root, flush with the tip (until stage 21 its middle was 1.2
    back, its near end 6.2 out)."""
    return P.SNAP_ARC - P.STEM_HOOK_W, P.SNAP_ARC


def snap_strain():
    """Most strain in a stem snap arm going in, with the socket printed 0.1
    tight: beam() bent SNAP_HOOK - FIT + 0.1 at the hook's near end, the arm
    taller towards its root (its 45 degree underside). Until stage 21 this
    was 1.5 t y / L^2 over SNAP_ARC, the arm's whole length, which said 1.79%
    where its hook's near end, 6.2 out, made it 2.00% (scb-fa4); the hook is
    flush with the tip now."""
    return beam(stem_hook_span()[0], P.SNAP_T, lambda s: P.SNAP_H + P.SNAP_ARC - s,
                P.SNAP_HOOK - P.FIT + 0.1)[2]


def stop_ribs():
    """The hard stop (stage 11): an arc of rib on the plate under each cap's
    outer edge, up to the rim's height, which the caps no longer reach inside
    the lip. Its ends stay STOP_RIB[2] from each split's line, clear of the
    plate's snap arms (stage 21; until then its screws)."""
    w, inset, end = P.STOP_RIB
    r_o = P.BTN_R_OUT - inset
    h = RIM_Z - PLATE_TOP
    ring = Cylinder(r_o, h).moved(Pos(0, 0, PLATE_TOP + h / 2)) - Cylinder(r_o - w, h + 2).moved(Pos(0, 0, PLATE_TOP + h / 2))
    for ang in (0, 90):
        ring -= Box(2 * end, 200, h + 2).moved(Rot(0, 0, ang + P.SPLIT_TURN)).moved(Pos(0, 0, PLATE_TOP + h / 2))
    return ring


def tongue_angles():
    """The plate's two back tongues (scb-gz3): either side of the back split."""
    back = 270.0 + P.SPLIT_TURN
    return back - P.PLATE_TONGUE_SPREAD, back + P.PLATE_TONGUE_SPREAD


def plate_tongues(grow=0.0, below=0.0):
    """The tongues on the plate's back edge, from 1.0 inside it out PLATE_TONGUE
    past it, from its underside up PLATE_TONGUE's thickness; grown by grow
    all round and by below more underneath (the slots: plate_slots)."""
    w, reach, t = P.PLATE_TONGUE
    out = None
    for ang in tongue_angles():
        r = ell_r(plate_outline(), math.radians(ang))
        r0, r1 = r - 1.0, r + reach + grow
        z0 = PLATE_BOT - grow - below
        b = Box(r1 - r0, w + 2 * grow, t + 2 * grow + below).moved(
            Pos((r0 + r1) / 2, 0, z0 + (t + 2 * grow + below) / 2)).moved(Rot(0, 0, ang))
        out = b if out is None else out + b
    return out


def plate_slots():
    """The base wall's slots for the plate's tongues: FIT round each tongue,
    PLATE_TONGUE_DROP under it. Their ceilings are flat, held at both ends and
    at the back (a bridge, 6.4 x 0.9)."""
    return plate_tongues(P.FIT, P.PLATE_TONGUE_DROP - P.FIT)


def plate_tilt(part, deg):
    """part turned deg about the line the plate tilts in on (scb-gz3): along
    the back, where the tongues' roots meet the base wall, at the plate's
    underside; positive lifts the front."""
    back = 270.0 + P.SPLIT_TURN
    a, b = tongue_angles()
    r = ell_r(plate_cavity(), math.radians(a)) * math.cos(math.radians(P.PLATE_TONGUE_SPREAD))
    c = Pos(r * math.cos(math.radians(back)), r * math.sin(math.radians(back)), PLATE_BOT)
    ax = Rot(0, 0, back + 90)
    return part.moved(c.inverse()).moved(ax.inverse()).moved(Rot(deg, 0, 0)).moved(ax).moved(c)


def plate_hook_sizes():
    """The plate's snaps (stage 21, scb-aeh): (r_c, the base's catches' face,
    PLATE_CATCH_R; a_out, the arms' outer face, HOOK_FIT inside it; z_h, the
    hooks' square tops; z_c, the lintels' undersides, PLATE_LINTEL_Z,
    HOOK_FIT over them)."""
    z_c = P.PLATE_LINTEL_Z
    return P.PLATE_CATCH_R, P.PLATE_CATCH_R - P.HOOK_FIT, z_c - P.HOOK_FIT, z_c


def plate_hook_at():
    """Each of the plate's six snaps (stage 21): (its corbel's split, degrees;
    its side, -1 or 1; then radians round the axis, along the arm's outer
    face: the hook's middle, the arm's tip, towards the split, its root, its
    post's far end). Two at each corbel, tip to tip either side of the split,
    PLATE_HOOK_GAP of the base's cheek between their windows; each hook HOOK_W
    flush with its tip."""
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    u = 1.0 / a_out
    out = []
    for ang in CORBEL_ANGLES:
        s0 = math.radians(ang)
        for sd in (-1, 1):
            mid = s0 + sd * (P.PLATE_HOOK_GAP / 2 + P.FIT + P.HOOK_W / 2) * u
            tip = mid - sd * P.HOOK_W / 2 * u
            root = tip + sd * P.HOOK_ARM * u
            out.append((ang, sd, mid, tip, root, root + sd * P.HOOK_POST * u))
    return out


def plate_hook(mid):
    """One of the plate's hooks at polar angle mid: the one hook on the arm's
    outer face, its top square (HOOK_BACK 90 for the plate), its lead-in
    below, as the plate goes down."""
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    prof = hook_profile(a_out, -z_h, back=90.0)
    prof = [prof[0]] + prof[2:]                   # square: no corner on the arm's face
    hk = extrude(make_face(Polyline(*[(r, 0, -y) for r, y in prof], close=True)), amount=P.HOOK_W / 2,
                 both=True, dir=(0, 1, 0))
    return hk.moved(Rot(0, 0, math.degrees(mid)))


def plate_arms(hooks=True):
    """The plate's six snap arms (stage 21, scb-aeh): each the one hook's arm,
    HOOK_T thick, its outer face HOOK_FIT inside the catch's, standing on the
    bed (the plate's underside) to PLATE_ARM_TOP, HOOK_ARM from its root to
    its tip, and on HOOK_POST past its root on the plate."""
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    out = None
    for ang, sd, mid, tip, root, post in plate_hook_at():
        arm = arc_band(post, tip, a_out - P.HOOK_T, a_out, PLATE_BOT, P.PLATE_ARM_TOP)
        if hooks:
            arm += plate_hook(mid)
        out = arm if out is None else out + arm
    return out


def plate_hooks_only():
    """The plate's six hooks alone, off their arms (stage 21)."""
    return plate_arms() - plate_arms(hooks=False)


def plate_arm_slots():
    """The plate cut away round each corbel's two arms (stage 21): from root
    to root across the split, HOOK_ROOM inside the arms and out past the
    plate's edge, through the plate."""
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    out = None
    for ang in CORBEL_ANGLES:
        ends = [root for a_, sd, mid, tip, root, post in plate_hook_at() if a_ == ang]
        sl = arc_band(min(ends), max(ends), a_out - P.HOOK_T - P.HOOK_ROOM, 60.0, PLATE_BOT - 1, PLATE_TOP + 1)
        out = sl if out is None else out + sl
    return out


def plate_catch_span(ang):
    """A plate catch's half-width round its split, radians at PLATE_CATCH_R."""
    return (P.PLATE_HOOK_GAP / 2 + 2 * P.FIT + P.HOOK_W + P.PLATE_CHEEK) / P.PLATE_CATCH_R


def plate_catches():
    """The base's catches for the plate's hooks (stage 21, scb-aeh): at each
    corbel's split a block on the wall's inside, from PLATE_CATCH_R out to
    the wall, up PLATE_LINTEL over the lintels' underside z_c; in it a window
    for each hook, FIT round it along the wall, under its lintel: a bridge
    between the cheeks. Each block leaves the strip's way in (strip_path, to
    1.0 over the plate's underside) and rises from the wall at 45 degrees,
    so none of it starts in mid-air; at the sides it stands on the wall's
    top under the plate, at the front (where the wall under the plate is
    further out) on its 45 degree underside."""
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    top = z_c + P.PLATE_LINTEL
    z_s = PLATE_BOT + 1.0                       # the strip's way in, to here
    out = None
    for ang in CORBEL_ANGLES:
        s0, hw = math.radians(ang), plate_catch_span(ang)
        phis = [s0 + k * hw / 4 for k in range(-4, 5)]
        R = max(ell_r(plate_cavity(), f) for f in phis) + 0.5
        blk = arc_band(s0 - hw, s0 + hw, r_c, R, PLATE_BOT, top)
        # the wall under the plate, or the strip's way in past it, whichever is further out
        w_b = max(max(wall_r(PLATE_BOT - 0.3, f), ell_r(ell_ab(z_s), f) - (WALL - 0.3)) for f in phis) + 0.05
        if w_b > r_c:
            H = w_b - r_c + 1.0
            blk -= Cylinder(w_b, z_s - PLATE_BOT + 2).moved(Pos(0, 0, (z_s + PLATE_BOT - 2) / 2))
            blk -= Cone(w_b, w_b - H, H).moved(Pos(0, 0, z_s + H / 2))
        for a_, sd, mid, tip, root, post in plate_hook_at():
            if a_ == ang:
                d = (P.HOOK_W / 2 + P.FIT) / a_out
                blk -= arc_band(mid - d, mid + d, r_c - 1.0, R - 0.5, PLATE_BOT - 1, z_c)
        out = blk if out is None else out + blk
    return out - strip_path()


def plate(with_arrows=True):
    """The switch plate; without arrows, none cut in (joint F's test piece
    cuts its own, so C's is not on it)."""
    p = extrude(Plane.XY.offset(PLATE_BOT) * oval(*plate_outline()), P.PLATE_CLIP_T)
    p += plate_tongues()
    p -= Cylinder(P.CABLE_BORE / 2, 10).moved(Pos(0, 0, PLATE_TOP))
    for k in range(4):
        p -= key_cutouts(k, 4, PLATE_BOT - 1)
    p += spigot(PLATE_TOP, P.STEM_SPIGOT_L, back=P.STEM_RELEASE[0], collar=True)
    p += stop_ribs()
    p = p - plate_arm_slots() + plate_arms()       # stage 21 (scb-aeh): its snaps, where its screws were
    if with_arrows:
        p = cut_arrows(p, "plate")                 # stage 23 (scb-6cl): C's and F's
    return [named(p, "Switch plate with stem spigot", "plate")]


def bk_section(w, r, z, d=None):
    return Plane.XY.offset(z) * RectangleRounded(w, w if d is None else d, r)


def bk_parts(press=0.0, moving=True, turn=0.0, solder=False):
    """The Baby Kangaroo (MX, plate mount) in its own frame, as its pieces:
    z = 0 the plate's top face, the stem on the z axis, the collar's 7.9
    along x and the flange's 15.9 along y (Adam, 9 Dec: they lie at right
    angles). turn 90 turns the whole switch. The stem and collar move down by
    press. With solder, a wire's joint on each pin, for the clash checks.
    Returns {name: solid}."""
    t0 = P.BK_FLANGE_T
    rb, rt = P.BK_CORNER_R
    face_z = P.BK_FACE_Z
    sh = face_z - P.BK_TOP_ROUND_H                         # where the rounded edge starts
    z_sk = t0 + P.BK_SKIRT_H                               # the skirt's top, where the taper starts
    w_sh = P.BK_TOP_BASE - 2 * P.BK_SHOULDER
    secs = [bk_section(w_sh, rb, z_sk)]
    n = 6
    for i in range(n + 1):                                 # the rounded top edge, a quarter ellipse
        a = math.radians(90 * i / n)
        half = P.BK_TOP_FACE / 2 + (P.BK_TOP_1MM - P.BK_TOP_FACE) / 2 * math.cos(a)
        z = sh + P.BK_TOP_ROUND_H * math.sin(a)
        secs.append(bk_section(2 * half, rb + (rt - rb) * (z - z_sk) / (face_z - z_sk), z))
    top = loft(secs, ruled=True)
    top += extrude(bk_section(P.BK_TOP_BASE, rb, t0), P.BK_SKIRT_H)
    fl, fw = P.BK_FLANGE
    flange = extrude(bk_section(fw, rb, 0, fl), t0)        # 15.9 along y; white, with the bottom housing
    g = 2 * P.BK_SLIDER_SLOT
    od = P.BK_OPENING_DEPTH
    top -= Box(P.BK_SLIDER[0] + g, P.BK_SLIDER[1] + g, od + 0.02).moved(Pos(0, 0, face_z - od / 2 + 0.01))
    th, ti = P.BK_BOTTOM_TAPER
    bc = P.BK_BOTTOM_CORNER
    bot = extrude(bk_section(P.BK_BOTTOM, bc, -P.BK_BELOW + th), P.BK_BELOW - th) + flange
    bot += loft([bk_section(P.BK_BOTTOM - 2 * ti, bc, -P.BK_BELOW), bk_section(P.BK_BOTTOM, bc, -P.BK_BELOW + th)],
                ruled=True)
    cw, co, ch = P.BK_CLIP                                 # the plate clips, on the +-y faces
    y0 = P.BK_BOTTOM / 2
    zc = -P.BK_PLATE
    ramp = make_face(Polyline((y0 - 0.2, zc), (y0 + co, zc), (y0, zc - P.BK_CLIP_RAMP),
                              (y0 - 0.2, zc - P.BK_CLIP_RAMP), (y0 - 0.2, zc), close=True))
    clip = extrude(Plane.YZ.offset(-cw / 2) * ramp, cw)
    slits = None
    for sx_ in (-1, 1):                                   # the slits that free the tab
        sl_ = Box(P.BK_CLIP_SLIT, 1.0, ch).moved(Pos(sx_ * (cw / 2 + P.BK_CLIP_SLIT / 2), y0 - 0.45,
                                                    -P.BK_BELOW + ch / 2 - 0.01))
        slits = sl_ if slits is None else slits + sl_
    clips = None
    for r_ in (0, 180):
        bot -= slits.moved(Rot(0, 0, r_))
        c_ = clip.moved(Rot(0, 0, r_))
        clips = c_ if clips is None else clips + c_
    pd, pl, pc = P.BK_POST
    bot += Cylinder(pd / 2, pl - pc).moved(Pos(0, 0, -P.BK_BELOW - (pl - pc) / 2))
    bot += Cone(pd / 2 - pc, pd / 2, pc).moved(Pos(0, 0, -P.BK_BELOW - pl + pc / 2))   # Cone is centred
    tl, td = P.BK_PIN_TIP
    pins = None
    for x, y in P.BK_PINS:
        pn = Cylinder(P.BK_PIN_D / 2, P.BK_PIN_L - tl).moved(Pos(x, y, -P.BK_BELOW - (P.BK_PIN_L - tl) / 2))
        pn += Cone(td / 2, P.BK_PIN_D / 2, tl).moved(Pos(x, y, -P.BK_BELOW - P.BK_PIN_L + tl / 2))
        if solder:
            pn += Cylinder(P.BK_SOLDER_D / 2, P.MX_SOLDER).moved(
                Pos(x, y, -P.BK_BELOW - P.BK_PIN_L - P.MX_SOLDER / 2))
        pins = pn if pins is None else pins + pn
    parts = {"Bottom housing and flange": bot, "Plate clips": clips, "Top housing": top, "Pins": pins}
    if moving:
        parts["Stem and collar"] = bk_moving(press)
    return {k: v.moved(Rot(0, 0, turn)) for k, v in parts.items()}


def bk_switch(press=0.0, moving=True, turn=0.0, solder=False):
    """The whole switch as one solid (see bk_parts)."""
    ps = list(bk_parts(press, moving, turn, solder).values())
    sw = ps[0]
    for p_ in ps[1:]:
        sw += p_
    return sw


def bk_moving(press=0.0, turn=0.0):
    """The collar (the slider's top, a rectangle with straight sides) and the
    cross, which go down with the cap."""
    sx, sy = P.BK_SLIDER
    z1 = P.BK_COLLAR_Z - press
    h = P.BK_SLIDER_H + P.BK_SLIDER_DEPTH
    st = Box(sx, sy, h).moved(Rot(0, 0, turn)).moved(Pos(0, 0, z1 - h / 2))
    cl, ct = P.BK_CROSS
    for a, b in ((cl, ct), (ct, cl)):
        st += Box(a, b, P.BK_CROSS_H).moved(Pos(0, 0, z1 + P.BK_CROSS_H / 2))
    return st


# the switch's materials, as Adam described his (9 Dec): opaque white up to the
# flange, a clear top housing, a baby-green stem; the pins are metal [guess]
BK_LOOK = {"Bottom housing and flange": (0.949, 0.949, 0.933, 1), "Plate clips": (0.949, 0.949, 0.933, 1),
           "Top housing": (0.80, 0.85, 0.90, 0.3), "Pins": (0.78, 0.66, 0.38, 1),
           "Stem and collar": (0.62, 0.90, 0.79, 1)}


def switch_look(label, loc=Location(), press=0.0, *, stem_label=None):
    """The switch as a group of its pieces, each in its own material, for
    showing (the checks use bk_switch's one solid)."""
    kids = []
    for name, solid in bk_parts(press).items():
        solid = solid.moved(loc)
        solid.label = stem_label if stem_label and name == "Stem and collar" else name
        solid.color = Color(*BK_LOOK[name])
        kids.append(solid)
    return Compound(children=kids, label=label)


def stab_wire_angle(press=0.0):
    """The wire's arm, pivot to end, against level, with its end (in its stem)
    pressed down by press: (angle in radians, the arm's length)."""
    py, pz, _ = P.STAB_WIRE
    ey, ez = P.STAB_WIRE_END
    L = math.hypot(ey - py, ez - pz)
    return math.asin(max(-1.0, min(1.0, (ez - press - pz) / L))), L


def stab_wire(press=0.0):
    """A 2U stabiliser's wire (stage 15, scb-vpz; until then a square bar), in
    the key's frame: its long run under the plate on the pivot (STAB_WIRE),
    held in the housings' clips, and an arm at each housing's centre up through
    the plate's opening to its end in the stem (STAB_WIRE_END), turned about
    the pivot so the end goes down with the stem."""
    from build123d import Sphere
    py, pz, wr = P.STAB_WIRE
    a, L = stab_wire_angle(press)
    o = P.STAB_OFFSET_2U
    y0, z0 = P.SW_R + py, PLATE_TOP + pz
    w = Cylinder(wr, 2 * o).moved(Rot(0, 90, 0)).moved(Pos(0, y0, z0))
    for x in (-o, o):
        w += Sphere(wr).moved(Pos(x, y0, z0))
        w += Cylinder(wr, L).moved(Pos(0, 0, L / 2)).moved(Rot(math.degrees(a) - 90, 0, 0)).moved(Pos(x, y0, z0))
    return w


def stab_stems(press=0.0):
    """Each stabiliser's stem in the key's frame (stage 15, scb-vpz; until then
    a 4 x 4 square, 46 mm3 inside the cap's socket): an MX cross (STAB_CROSS)
    from its shoulder, the cap's seat, up to MX_STEM_TOP, on its slider
    (STAB_SLIDER), which holds the wire's arm end; all down by press."""
    cl, ct = P.STAB_CROSS
    ey = P.STAB_WIRE_END[1]
    wr = P.STAB_WIRE[2]
    z_sh = PLATE_TOP + P.CAP_SEAT - press
    z_lo = PLATE_TOP + ey - wr - 0.5 - press
    h = P.MX_STEM_TOP - P.CAP_SEAT
    out = None
    for x in (-P.STAB_OFFSET_2U, P.STAB_OFFSET_2U):
        s = Box(P.STAB_SLIDER, P.STAB_SLIDER, z_sh - z_lo).moved(Pos(x, P.SW_R, (z_sh + z_lo) / 2))
        for a, b in ((cl, ct), (ct, cl)):
            s += Box(a, b, h).moved(Pos(x, P.SW_R, z_sh + h / 2))
        out = s if out is None else out + s
    return out


def stab_housings():
    """Fixed housing envelopes. Keep the full envelopes for CAD clearance checks."""
    sw, sl, sb, sa = P.STAB_HOUSING
    st = Box(sw, sl, sb).moved(Pos(-P.STAB_OFFSET_2U, P.SW_R - 0.5, PLATE_TOP - sb / 2))
    st += Box(sw, sl, sb).moved(Pos(P.STAB_OFFSET_2U, P.SW_R - 0.5, PLATE_TOP - sb / 2))
    for x in (-P.STAB_OFFSET_2U, P.STAB_OFFSET_2U):
        st += Box(sw, sl - 2, sa).moved(Pos(x, P.SW_R, PLATE_TOP + sa / 2)) - \
            Box(P.MX_STEM_WINDOW, P.MX_STEM_WINDOW, 9).moved(Pos(x, P.SW_R, PLATE_TOP + sa))
    return st


KEY1_STEM = "Key 1 stem and collar"
KEY1_SLIDERS = "Key 1 stabiliser sliders"
KEY1_WIRE = "Key 1 stabiliser wire"


def stabiliser_look(label, press=0.0):
    """Key 1 in the viewer. The solid dummy includes its moving internals.
    Open only the internal travel paths in this illustration, using the
    existing channel and slot widths. These are estimates, not print cuts."""
    fixed, sliders = stab_housings(), stab_stems(press)
    _, sl, sb, sa = P.STAB_HOUSING
    _, ez = P.STAB_WIRE_END
    wr = P.STAB_WIRE[2]
    for x in (-P.STAB_OFFSET_2U, P.STAB_OFFSET_2U):
        # The slider descends into the lower housing. Its wire enters from -y.
        fixed -= Box(P.STAB_CHANNEL, P.STAB_CHANNEL, 2 * (sb + sa)).moved(Pos(x, P.SW_R, PLATE_TOP))
        slot = Box(P.STAB_SLOT[0], 2 * sl, 2 * (sb + ez + wr))
        fixed -= slot.moved(Pos(x, P.SW_R, PLATE_TOP - sb))
        sliders -= slot.moved(Pos(x, P.SW_R, PLATE_TOP - sb - press))
    loc = cap_frame(0)
    return Compound(label=label, children=[
        named(fixed.moved(loc), "Key 1 stabiliser housings", "stab"),
        named(sliders.moved(loc), KEY1_SLIDERS, "stab"),
        named(stab_wire(press).moved(loc), KEY1_WIRE, "stab")])


def key_press_motion():
    """One control for the cap, switch and sliders. Tabulate the wire angle
    against travel so dragging, Play and clash sweeps use the same linkage."""
    frame = cap_frame(0)
    py, pz, _ = P.STAB_WIRE
    pivot = (frame * Pos(0, P.SW_R + py, PLATE_TOP + pz)).position
    axis = (frame * Pos(1, 0, 0)).position
    a0, _ = stab_wire_angle()
    gap = P.REST_GAP
    travel = [gap * i / 30 for i in range(31)]
    return {"label": "Press cap 1", "nodes": ["Key cap 1", KEY1_STEM, KEY1_SLIDERS],
            "joints": [{"slide": [0, 0, -1], "min": 0, "max": gap, "label": "Press"}],
            "followers": [{"node": KEY1_WIRE, "turn": list(axis), "at": list(pivot),
                           "samples": [[t, math.degrees(stab_wire_angle(t)[0] - a0)] for t in travel]}],
            "frames": [[0, 0], [600, gap], [1200, gap], [1800, 0]]}


def switch_dummies(press=0.0, stems=True, turn=0.0):
    """The Baby Kangaroo switches (stage 9: the real shape, bk_switch) and the
    plate-mount stabilisers: their housings as boxes below and above the plate
    (STAB_HOUSING, a guess), the wire (stab_wire), and with stems, their stems
    (stab_stems), all moved down by press."""
    out = []
    for k in range(4):
        sw_ = bk_switch(press, moving=stems, turn=turn, solder=True).moved(Pos(0, P.SW_R, PLATE_TOP))
        st = stab_housings()
        st += stab_wire(press)
        if stems:
            st += stab_stems(press)
        out.append(named(sw_.moved(cap_frame(k)), f"Key switch {k + 1} (Baby Kangaroo, wired to {KEY_PLUG[k]})", "switch"))
        out.append(named(st.moved(cap_frame(k)), f"Key stabiliser {k + 1} (2U)", "stab"))
    return out


# ---------------------------------------------------------------- the caps
def cap_profile_face():
    """The cap's section in the XZ plane: flat underside, CAP_SKIRT up the
    outer edge, then the original dome [CAP_DOME] to the inner edge. Drawn out
    to the dome's own edge, BTN_R_DOME, and cut back to BTN_R_OUT, inside the
    lip (stage 11), so the dome keeps the original's curve."""
    top = CAP_U + P.CAP_SKIRT
    dome = [(r, top + h) for r, h in P.CAP_DOME]          # outer to inner
    R = P.BTN_R_DOME
    edges = [Line((P.BTN_R_IN, 0, CAP_U), (R, 0, CAP_U)),
             Line((R, 0, CAP_U), (R, 0, top)),
             Spline(*[(r, 0, z) for r, z in dome[:-1]]),
             Line((dome[-2][0], 0, dome[-2][1]), (P.BTN_R_IN, 0, dome[-1][1])),
             Line((P.BTN_R_IN, 0, dome[-1][1]), (P.BTN_R_IN, 0, CAP_U))]
    face = make_face(Wire(edges))
    return face & Box(P.BTN_R_OUT, 1, 40).moved(Pos(P.BTN_R_OUT / 2, 0, CAP_U + 10))


def bk_half(z):
    """Half the switch's top housing across its flat sides at z above the
    plate (bk_parts: the taper from the skirt to the rounded top edge, then
    that edge, a quarter ellipse up to the top face)."""
    z_sk = P.BK_FLANGE_T + P.BK_SKIRT_H
    sh = P.BK_FACE_Z - P.BK_TOP_ROUND_H
    h_sk, h_1 = P.BK_TOP_BASE / 2 - P.BK_SHOULDER, P.BK_TOP_1MM / 2
    if z <= sh:
        return h_sk + (h_1 - h_sk) * (z - z_sk) / (sh - z_sk)
    a = math.asin(min(1.0, (z - sh) / P.BK_TOP_ROUND_H))
    return P.BK_TOP_FACE / 2 + (P.BK_TOP_1MM - P.BK_TOP_FACE) / 2 * math.cos(a)


def pockets():
    """The pockets under a cap, in its own frame (u along the chord, v out),
    each (u, v, half u and half v at the mouth, the same at the flat top,
    the flat top's height above the cap's underside). Stage 10: each has
    sloped walls up to a small flat top, so nothing under the cap is a
    ceiling over 100 mm2 (the 8 Dec cap's single 31.6 x 11.2 flat ceiling
    printed as spaghetti). One over the switch, its walls at 45 degrees,
    following its top housing's taper; one over each stabiliser's housing,
    its walls at POCKET_STAB_WALL. Every wall is POCKET_SLOPE_CLEAR from its
    housing, square to the wall, and each flat top POCKET_TOP_CLEAR over it,
    with the cap fully pressed: pressing only brings the pocket closer.
    A wall x = h0 - w / tan(t) is (h0 - x - w / tan(t)) sin(t) from a point (x, w)."""
    def wall(pts, t, clear=P.POCKET_SLOPE_CLEAR):   # the mouth's half-width over the points (x, w)
        t = math.radians(t)
        return max(x + w / math.tan(t) for x, w in pts) + clear / math.sin(t)
    out = []
    # the switch: its sides from the underside to the top face, at 45 degrees
    ws = [(P.BK_FACE_Z - PRESSED_U) * i / 400 for i in range(401)]
    h0 = wall([(bk_half(PRESSED_U + w), w) for w in ws], 45)
    d = P.BK_FACE_Z - PRESSED_U + P.POCKET_TOP_CLEAR
    out.append((0.0, P.SW_R, h0, h0, h0 - d, h0 - d, d))
    # each stabiliser: a box, STAB_HOUSING wide, its top's long side shortened
    # by 2; the box's top edge is the worst point. POCKET_STAB_MARGIN over
    # both clearances, the box being a guess (scb-ps2)
    sw, sl, sa = P.STAB_HOUSING[0] / 2, (P.STAB_HOUSING[1] - 2) / 2, P.STAB_HOUSING[3]
    w_t, t, m = sa - PRESSED_U, P.POCKET_STAB_WALL, P.POCKET_STAB_MARGIN
    d = w_t + P.POCKET_TOP_CLEAR + m
    a, b = wall([(sw, w_t)], t, P.POCKET_SLOPE_CLEAR + m), wall([(sl, w_t)], t, P.POCKET_SLOPE_CLEAR + m)
    run = d / math.tan(math.radians(t))
    for x in (-P.STAB_OFFSET_2U, P.STAB_OFFSET_2U):
        out.append((x, P.SW_R, a, b, a - run, b - run, d))
    return out


def pocket_rects():
    """Each pocket's mouth (its widest) as (u0, u1, v0, v1), for the checks."""
    return [(u - a, u + a, v - b, v + b) for u, v, a, b, *_ in pockets()]


def pocket_solid():
    """The pockets as one solid to cut, in the cap's frame."""
    out = None
    for u, v, a, b, a1, b1, d in pockets():
        e = 0.05                                   # start just below the underside, so the cut is clean
        ea, eb = e * (a - a1) / d, e * (b - b1) / d
        pk = loft([Plane.XY.offset(CAP_U - e) * Rectangle(2 * (a + ea), 2 * (b + eb)),
                   Plane.XY.offset(CAP_U + d) * Rectangle(2 * a1, 2 * b1)], ruled=True)
        out = pk.moved(Pos(u, v, 0)) if out is None else out + pk.moved(Pos(u, v, 0))
    return out


POCKET_D = max(p[-1] for p in pockets())            # the deepest pocket's flat top


def boss_cyls(grow=0.0):
    """Each socket's round boss in the cap's frame, from below the underside to
    its pocket's flat top, with the fit its socket grips with."""
    o = P.STAB_OFFSET_2U
    tops = {round(p[0], 3): p[-1] for p in pockets()}
    return [(Cylinder(P.STEM_BOSS_D / 2 + grow, tops[round(x, 3)] + 1).moved(
        Pos(x, P.SW_R, CAP_U + (tops[round(x, 3)] - 1) / 2)), fit)
        for x, fit in ((0.0, P.STEM_FIT), (-o, P.STAB_STEM_FIT), (o, P.STAB_STEM_FIT))]


def cap(k):
    ring = revolve(cap_profile_face(), Axis.Z, 360)
    g = P.BTN_SPLIT_GAP / 2
    keep = Box(60, 60, 50).moved(Pos(30 + g, 30 + g, CAP_U))
    c = (ring & keep).moved(Rot(0, 0, 90 * k + P.SPLIT_TURN))
    # the pockets over the switch and stabiliser housings, closed all round
    bosses = None
    sockets = None
    for bz, fit in boss_cyls():
        bosses = bz if bosses is None else bosses + bz
        x = bz.center().X
        for bx, by in P.STEM_CROSS:
            sk = Box(bx + fit, by + fit, P.STEM_DEPTH + 0.01).moved(Pos(x, P.SW_R, CAP_U + P.STEM_DEPTH / 2 - 0.01))
            sockets = sk if sockets is None else sockets + sk
    c -= pocket_solid().moved(cap_frame(k))
    c += (bosses.moved(cap_frame(k)) & revolve(cap_profile_face(), Axis.Z, 360))
    c -= sockets.moved(cap_frame(k))
    return c


def caps(press=0.0):
    return [named(cap(k).moved(Pos(0, 0, -press)), f"Key cap {k + 1}", "cap") for k in range(4)]


# ---------------------------------------------------------------- the stem
def stem_profile_pts():
    """(r, z) up the outside: the pole, then the original's foot flare from
    where it is as wide as the pole down to its neck, r 9.3 [the original],
    squeezed to STEM_FLARE_H tall (scb-ah0, Adam 9 Dec: the stem looked
    "quite chunky"; until then the flare was the original's own 31.1)."""
    foot = [(r, z) for z, r in P.UC_FOOT_FLARE]
    z_start = None
    for (r0, z0), (r1, z1) in zip(foot, foot[1:]):
        if r1 <= P.POLE_R <= r0:
            z_start = z0 + (P.POLE_R - r0) / (r1 - r0) * (z1 - z0)
    k = P.STEM_FLARE_H / (foot[-1][1] - z_start)
    return [(P.POLE_R, POLE_TOP)] + [(r, POLE_TOP + (z - z_start) * k) for r, z in foot if z > z_start]


def stem_top_gap(st):
    """mm3 of a ring 0.6 deep under the stem's tilted top, from the bore out
    to 1.0 past the spigot, that the stem does not fill."""
    ring = Cylinder(P.SPIGOT_R + 1.0, 0.6).moved(Pos(0, 0, HEAD_Z0 - 0.31)) - \
        Cylinder(P.CABLE_BORE / 2 + 0.2, 2).moved(Pos(0, 0, HEAD_Z0))
    ring = ring.moved(TILT)
    return vol(ring) - vol(ring & st)


def foot_wall():
    """The least wall between the stem's bottom socket (its sides, groove and
    45 degree roof, up to where the roof meets the bore) and the stem's
    outside, measured on the profile, which both are turned from (the key's
    slot stays under the pole's top). Past the roof the bore has the neck's
    own wall, NECK_WALL."""
    flare = stem_profile_pts()
    outside = [Line((P.POLE_R, 0, PLATE_TOP), (P.POLE_R, 0, POLE_TOP)), Spline(*[(r, 0, z) for r, z in flare]),
               Line((flare[-1][0], 0, flare[-1][1]), (P.STEM_D / 2, 0, flare[-1][1] + 5))]
    r = P.SPIGOT_R + P.FIT
    top = PLATE_TOP + P.STEM_SPIGOT_L
    rg, g_lo = r + P.SNAP_HOOK + 0.2, top - 2.9
    rb = P.CABLE_BORE / 2
    b1 = P.STEM_RELEASE[0]
    socket = Polyline((r, 0, PLATE_TOP), (r, 0, groove_floor(top, r, b1)), (rg, 0, groove_floor(top, rg, b1)),
                      (rg, 0, g_lo + 1.8), (r, 0, g_lo + 1.8 + rg - r),
                      (r, 0, top + 0.5), (rb, 0, top + 0.5 + r - rb))
    # (socket is a polyline, a wire: no volume to bury; plain distance_to is exact; scb-vg28)
    return min(socket.distance_to(e) for e in outside)


def head_flare_z(z_uc):
    """The original's head flare height z_uc in the assembly: its top plane
    meets the axis at HEAD_Z0."""
    return HEAD_Z0 - (P.UC_TOP_Z - z_uc)


def stem(led=True, split=False):
    """The stem as it stands. split=True (stage 25c, scb-4zi): its two
    halves, [front (H1), back (H2)], ribs, tongue and snaps included, with the
    seam's SEAM_FIT between them, as the assembly and the print files have
    them; split=False: the whole stem as one solid, for the checks that do not
    look inside the bore (it has no ribs). See stem_plain and stem_halves."""
    if not split:
        return stem_plain(led)
    return stem_halves()


def stem_plain(led=True):
    """The slim stem (stage 3): the pole, the original's foot flare down to
    its r 9.3 neck, the neck, and the original's head flare, which leans with
    the top: a loft of its sections, each centre moved towards the back.
    Cut on top by the tilted plane (HEAD_TILT, facing the back), with the
    keyed snap spigot standing square to it. With led, the LED strip's
    housing up its bore (stage 15; Test prints 6's joint pieces leave it out)."""
    flare = stem_profile_pts()
    r_n = P.STEM_D / 2
    # the neck ends where the head flare's loft starts, on the loft's own first
    # section, made the neck's circle (the original's is r 9.3, 0.03 off the
    # axis): two cylinders 0.03 apart left the mesh open there (91 edges)
    z_neck_top = head_flare_z(P.UC_HEAD_FLARE[0][0])
    edges = [Line((0, 0, PLATE_TOP), (P.POLE_R, 0, PLATE_TOP)),
             Line((P.POLE_R, 0, PLATE_TOP), (P.POLE_R, 0, POLE_TOP)),
             Spline(*[(r, 0, z) for r, z in flare]),
             Line((flare[-1][0], 0, flare[-1][1]), (r_n, 0, z_neck_top)),
             Line((r_n, 0, z_neck_top), (0, 0, z_neck_top)),
             Line((0, 0, z_neck_top), (0, 0, PLATE_TOP))]
    s = revolve(make_face(Wire(edges)), Axis.Z, 360)
    secs = [Pos(0, 0, z_neck_top) * Circle(r_n)] + \
        [Pos(0, -c, head_flare_z(z)) * Circle(r) for z, r, c in P.UC_HEAD_FLARE[1:]]
    s += loft(secs, ruled=False)
    s &= Box(200, 200, 400).moved(Pos(0, 0, -200)).moved(Rot(P.HEAD_TILT, 0, 0)).moved(Pos(0, 0, HEAD_Z0))
    s -= plate_collar(PLATE_TOP, socket=True)
    s -= socket_cut(PLATE_TOP, P.STEM_SPIGOT_L, P.STEM_RELEASE[0])
    s += spigot(HEAD_Z0, P.STEM_SPIGOT_L, back=P.STEM_RELEASE[1]).moved(TILT)
    s -= bore_path(P.CABLE_BORE / 2)
    s = cut_arrows(s, "stem")                  # stage 23 (scb-6cl): F's and G's
    if led:
        s += led_housing()
    return [named(s, "Stem", "white")]


# ---------------------------------------------------------------- the stem's two halves (stage 25b, 25c)
# The seam, in the bore's frame (x across, +y the front, z up the bore); both halves print upright
# on the pole's foot, the seam plane vertical (scb-0fb3, Adam 13 Dec: "Upright"). The back half
# (y < SEAM_Y) has a rib inside the bore, a floor under a groove, and four snap arms standing in
# the groove (a finger along z, rooted on a post at its foot, free over a 0.4 slit); the front half
# has its rib and a tongue into the groove, notched over each arm's hook.
SEAM_ARM_L = 12.0           # each snap arm's free length along the seam (HOOK_ARM)
SEAM_ARM_AT = (46.0, 66.0, 90.0, 114.0)   # where each arm's root is, z up the bore (none across the tilt plane, 129.6)
SEAM_POST_L = 2.0           # the post an arm stands from, along z
SEAM_FLOOR_TOP = 0.5        # the groove's floor, y (the rib's floor is y -0.1 to 0.5: 0.6, a line and a half)
SEAM_ARM_Y = (0.9, 2.9)     # an arm's y: 0.4 over the floor, to the back half's seam face
SEAM_HOOK_H = 0.5           # the hook proud of the arm's outer face (x 4.1), 45 degree flanks both ways
SEAM_HOOK_Y0 = 1.45         # the hook's lowest flank starts here (y); its top ends at 2.85
SEAM_TIP_Y = 0.65           # the tongue's tip: 0.15 over the groove's floor, 0.8 under the notch's bottom (a thin wall under 0.8 otherwise)
SEAM_NOTCH_Y = (1.45, 3.2)  # the tongue's notch over the hook: 0.8 of tongue stays under it (the ledge)
SEAM_ARM_X = (2.9, 4.1)     # an arm's x (|x|): 1.2 thick, three lines
SEAM_TONGUE_X = (4.2, 5.8)  # the tongue's x (|x|), 0.1 off the arm's face
SEAM_SLOT_X = 6.3           # the groove's outer wall (|x|)


def seam_z0():
    """Where the ribs start: 0.5 over where the socket's roof meets the bore."""
    return PLATE_TOP + P.STEM_SPIGOT_L + 0.5 + (P.SPIGOT_R + P.FIT - P.CABLE_BORE / 2) + 0.5


def seam_box(x0, x1, y0, y1, z0, z1):
    """A box in the bore's frame from x0 to x1 (either order), y0 to y1, z0 to z1."""
    return Box(abs(x1 - x0), y1 - y0, z1 - z0).moved(Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))


def seam_xz(sx, pts, y0, y1):
    """A prism along y from y0 to y1 on a polygon in (|x|, z), mirrored for sx -1."""
    prof = make_face(Polyline(*[(sx * x, y0, z) for x, z in pts], close=True))
    return extrude(prof, amount=y1 - y0, dir=(0, 1, 0))


def seam_hook(sx, za):
    """One arm's hook (bore frame): on the arm's outer face (|x| 4.1), at its
    tip, HOOK_W along the seam, a trapezoid in (x, y) with 45 degree flanks,
    its underside cut at 45 degrees too, so it prints upright without a ledge."""
    xo, w, h = SEAM_ARM_X[1], P.HOOK_W, SEAM_HOOK_H
    y0 = SEAM_HOOK_Y0
    pts = [(xo - 0.3, y0), (xo, y0), (xo + h, y0 + h), (xo + h, y0 + h + P.HOOK_TIP), (xo, y0 + 2 * h + P.HOOK_TIP),
           (xo - 0.3, y0 + 2 * h + P.HOOK_TIP)]
    z1 = za + SEAM_ARM_L
    prof = make_face(Polyline(*[(sx * x, y, z1 - w) for x, y in pts], close=True))
    hook = extrude(prof, amount=w, dir=(0, 0, 1))
    wedge = seam_xz(sx, [(xo - 0.3, z1 - w), (xo, z1 - w), (xo + h, z1 - w + h), (xo + h, z1), (xo - 0.3, z1)], 0, 6)
    return hook & wedge


def seam_features():
    """The seam's pieces in the bore's frame, as prisms along the bore (mitred
    by the caller): (back_add, front_add). The back half: a rib 3.0 deep
    (y) under the seam, its groove (x 2.9 to 6.3, y 0.5 up) cut out, and in
    the groove four snap arms, each a finger 12 along z on a post, 0.4 over
    the floor, a hook at its tip. The front half: a rib 1.6 thick over the
    seam and a tongue into the groove, notched over each hook."""
    ys, f = P.SEAM_Y, P.SEAM_FIT / 2
    xi = P.SEAM_RIB_IN - 0.1
    z0, z1 = seam_z0(), HEAD_Z0 + P.STEM_SPIGOT_L
    back_add = front_add = None

    def add(a, b):
        return b if a is None else a + b
    for sx in (-1, 1):
        rib = seam_box(sx * xi, sx * 8.0, ys - f - P.SEAM_RIB_BACK, ys - f, z0, z1)   # floor under the groove 0.8 (y -0.3 to 0.5)
        rib -= seam_box(sx * (xi - 0.1), sx * SEAM_SLOT_X, SEAM_FLOOR_TOP, ys + 1, z0 - 1, z1 + 1)
        # the rib starts in mid-air over the bore: its underside leans 45 degrees up and inwards from the bore's wall
        rib -= seam_xz(sx, [(8.0, z0 - 1.0), (2.0, z0 - 1.0), (2.0, z0 + 3.1), (6.5, z0)], ys - f - 4.0, ys - f + 1)
        for za in SEAM_ARM_AT:
            rib += seam_box(sx * SEAM_ARM_X[0], sx * SEAM_ARM_X[1], SEAM_ARM_Y[0], SEAM_ARM_Y[1], za, za + SEAM_ARM_L)
            rib += seam_box(sx * SEAM_ARM_X[0], sx * SEAM_ARM_X[1], SEAM_FLOOR_TOP - 0.1, SEAM_ARM_Y[1],
                            za - SEAM_POST_L, za)
            rib += seam_hook(sx, za)
        back_add = add(back_add, rib)
        frib = seam_box(sx * xi, sx * 8.0, ys + f, ys + f + P.SEAM_RIB_FRONT, z0, z1)
        frib -= seam_xz(sx, [(8.0, z0 - 1.0), (2.0, z0 - 1.0), (2.0, z0 + 3.1), (6.5, z0)], ys + f - 1, ys + f + 4.0)
        front_add = add(front_add, frib)
        # the strip housing's lip is cut by the seam to 0.57: a block under it, 0.3 past the seam on the front half
        lz0, lz1 = led_stem_z0(), led_bend_z()
        za_ = socket_roof_apex() + 0.1             # under the housing's own 45 degree roof, so it starts as the lip does
        roof = Cone(za_ - 10.0, 1.0, za_ - 11.0).moved(Pos(0, 0, 10.0 + (za_ - 11.0) / 2))
        front_add = add(front_add, seam_box(sx * 1.9, sx * 2.8, ys + f - 0.3, ys + f + 0.5, lz0 - 6.0, lz1) - roof)
        tongue = seam_box(sx * SEAM_TONGUE_X[0], sx * SEAM_TONGUE_X[1], SEAM_TIP_Y, ys + f + 0.01, z0, z1)
        tongue -= seam_xz(sx, [(8.0, z0 - 1.0), (2.0, z0 - 1.0), (2.0, z0 + 3.1), (6.5, z0)], SEAM_TIP_Y - 1, ys + f + 0.5)
        for za in SEAM_ARM_AT:
            zt = za + SEAM_ARM_L
            # the notch's roof leans 45 degrees (its outer side lower), so it prints upright
            tongue -= seam_xz(sx, [(SEAM_ARM_X[1], zt - P.HOOK_W - 0.3), (SEAM_TONGUE_X[0] + 0.7, zt - P.HOOK_W - 0.3),
                                   (SEAM_TONGUE_X[0] + 0.7, zt), (SEAM_ARM_X[1], zt + 0.8)],
                              SEAM_NOTCH_Y[0], SEAM_NOTCH_Y[1])
        front_add = add(front_add, tongue)
    return back_add, front_add


JAW_WALL = 1.1              # the cable channel's wall round a lane (two lines and a bit)
JAW_SIDE = 0.5              # room a side round the leads (the sofa panel's CABLE_SIDE)
JAW_MOUTH = 0.9             # the channel's mouth, narrower than a lead (WIRE_OD 1.1): pushed in past the jaws
JAW_Z = (44.0, HEAD_Z0 - 2.0)   # where the channels run up the bore: from where the leads are at rest (40) to
                            # under the top spigot, whose bore the head's leads leave by


def seam_jaws(filled):
    """The cable channel (stage 25c, scb-4zi; Adam 12 Dec, after the sofa panel's
    stem_cable_cut: "circular but with a gap ... jaws over the front that are
    narrower"): jaws on the existing lanes (LEAD_AT), cast in the back half
    against the bore's back wall, whole up the bore (a vertical wall prints
    upright with no overhang). The data's five leads in a round channel with
    its mouth towards the bore's middle (+x), the power's two and the rocker's
    two in a stadium pair, its mouth towards the middle (-x): each leads
    JAW_SIDE clear and a mouth of JAW_MOUTH, so they are pushed in sideways
    past the jaws, rocker's first. Returns the solid, bore frame, clipped to
    the stem (filled), to join the back half's rib."""
    z0, z1 = JAW_Z
    h = z1 - z0 + 2.0
    zc = (z0 + z1) / 2

    def cyl(x, y, r):
        return Cylinder(r, h).moved(Pos(x, y, zc))

    def box(xa, xb, ya, yb):
        return seam_box(xa, xb, ya, yb, z0 - 1.0, z1 + 1.0)
    out = None
    dx, dy = LEAD_AT["data"]
    ri = bundle_d(5) / 2 + 0.2 + JAW_SIDE
    ro = ri + JAW_WALL
    d = cyl(dx, dy, ro) - cyl(dx, dy, ri) - box(dx, dx + ro + 1.0, dy - JAW_MOUTH / 2, dy + JAW_MOUTH / 2)
    d += box(dx - 0.6, dx + 0.6, -12.0, dy - ro + 0.6)                 # its web to the wall
    out = d
    r_w = P.WIRE_OD / 2 + JAW_SIDE
    pair = []
    for lane in ("power", "rocker"):
        lx, ly = LEAD_AT[lane]
        pair.append((lx, ly + 0.6, ly - 0.6))
    def stadium(r, grow=0.0):
        sh = None
        for lx, ya, yb in pair:
            q = cyl(lx, ya, r + grow) + cyl(lx, yb, r + grow) + box(lx - r - grow, lx + r + grow, yb, ya)
            sh = q if sh is None else sh + q
        return sh
    p = stadium(r_w + JAW_WALL) - stadium(r_w)
    px, py = LEAD_AT["power"]
    p -= box(px - r_w - JAW_WALL - 1.0, px, py - JAW_MOUTH / 2, py + JAW_MOUTH / 2)
    rx, ry = LEAD_AT["rocker"]
    p += box(rx - 0.8, rx + 0.8, -12.0, ry - 0.6 - r_w - JAW_WALL + 0.6)  # the rocker's web to the wall
    p += box(px - 0.8, px + 0.8, -12.0, py - 0.6 - r_w - JAW_WALL + 0.6)  # the power's
    out += p
    # the jaws start in mid-air: their underside is a cone, 34 degrees (the most a layer allows; flatter than 45, so a chamfer's thin edge lasts under 3 layers), rising from the bore's wall inwards (every
    # point is held by one nearer the wall, so no island, as a plane across would leave at each mouth's lip)
    zb = z0 - 1.0
    cone = revolve(make_face(Polyline((0, 0, zb - 1.0), (8.0, 0, zb - 1.0), (8.0, 0, zb - 0.35), (0, 0, zb + 5.1),
                                      close=True)), Axis.Z, 360)
    out -= cone
    out &= box(-30.0, 30.0, -30.0, SEAM_FLOOR_TOP)         # no higher than the groove's floor: the tongue's tip is 0.4 over it
    return mitred(out, z0 - 1.0) & filled


def stem_halves():
    """The stem in two halves, front and back, split along the seam plane
    y = SEAM_Y (stage 25b, scb-4zi; Adam 13 Dec: a seam on the sides, ribs
    inside the bore, the neck's outside stays 18.6): [front (H1), back (H2)].
    The ribs, tongue, groove, snap arms and hooks follow the bore round its
    bend at the tilt plane (mitred). Both print upright on the pole's foot
    (scb-0fb3), as the whole stem did."""
    s = stem_plain(True)[0]
    z_lo = PLATE_TOP - 1
    filled = s + bore_path(P.CABLE_BORE / 2)
    back_add, front_add = seam_features()
    f = P.SEAM_FIT / 2
    ys = P.SEAM_Y
    front_sp = mitred(seam_box(-30, 30, ys + f, ys + 30, z_lo, 300), z_lo)
    back_sp = mitred(seam_box(-30, 30, ys - 30, ys - f, z_lo, 300), z_lo)
    front = (s & front_sp) + (mitred(front_add, z_lo) & filled)
    back = (s & back_sp) + (mitred(back_add, z_lo) & filled) + seam_jaws(filled)
    # the socket's key slot comes within 0.7 of the seam: open it to the seam (the front half's face closes it)
    r = P.SPIGOT_R + P.FIT
    back -= seam_box(r - 1.0, r + 1.6, 2.0, ys, z_lo, PLATE_TOP + P.STEM_SPIGOT_L + 0.5 - 0.01)
    return [named(front, "Stem front half (H1)", "white"), named(back, "Stem back half (H2)", "white")]


def bore_path(r, z_lo=None):
    """The cable bore, r round, as it runs (scb-j1e): up the axis to the plane
    that halves the head's lean, then along the tilted top's axis through the
    spigot. Both cylinders cut that plane in the same ellipse, a mitre, so the
    bore bends with no ledge. (Stages 3 to 11 cut it straight up and let the
    spigot bring its own tilted bore: where they met on the tilted plane they
    left two crescents 0.11 wide, which the mesh drew straight across the bore,
    a half moon and a triangle; Adam saw both in Plynth, 9 Dec.)"""
    z_lo = PLATE_TOP - 1 if z_lo is None else z_lo
    below = Box(200, 200, 400).moved(Pos(0, 0, -200)).moved(Rot(P.HEAD_TILT / 2, 0, 0)).moved(Pos(0, 0, HEAD_Z0))
    up = Cylinder(r, HEAD_Z0 + 20 - z_lo).moved(Pos(0, 0, (HEAD_Z0 + 20 + z_lo) / 2)) & below
    top = Cylinder(r, P.STEM_SPIGOT_L + 25).moved(Pos(0, 0, HEAD_Z0 + (P.STEM_SPIGOT_L + 5) / 2)).moved(TILT) - below
    return up + top


def mitred(prism, z_lo, top_z=None):
    """A prism along the bore's axis (built in the bore's own frame, its axis
    z, from below z_lo to above the stem's top), bent as the bore is
    (bore_path): straight up to the plane that halves the head's lean, along
    the tilted axis above it, to the top spigot's face (or to top_z)."""
    below = Box(200, 200, 400).moved(Pos(0, 0, -200)).moved(Rot(P.HEAD_TILT / 2, 0, 0)).moved(Pos(0, 0, HEAD_Z0))
    top_z = HEAD_Z0 + P.STEM_SPIGOT_L if top_z is None else top_z
    up = prism & Box(60, 60, HEAD_Z0 + 20 - z_lo).moved(Pos(0, 0, (HEAD_Z0 + 20 + z_lo) / 2)) & below
    tilted = (prism & Box(60, 60, top_z - HEAD_Z0 + 20).moved(Pos(0, 0, (top_z + HEAD_Z0 - 20) / 2))).moved(TILT) - below
    return up + tilted


def led_stem_section():
    """The strip's slot on the bore's front wall (stage 15, scb-1xy), in the
    bore's own section (x across, +y the front, towards the user): the slot's
    width and depth (the strip and LED_CHANNEL_FIT), y_f its land, the flat
    the LEDs face, on the chord where the slot's corners meet the bore, so
    the neck's wall behind it is NECK_WALL at its edges and 2.5 in the middle;
    y_b the lips' back face; and the housing's half-width."""
    R = P.CABLE_BORE / 2
    sw, sd = P.LED_STRIP_W + P.LED_CHANNEL_FIT, P.LED_STRIP_T + P.LED_CHANNEL_FIT
    y_f = math.sqrt(R * R - (sw / 2) ** 2)
    return sw, sd, y_f, y_f - sd - P.LED_STEM_LIP[1], sw / 2 + P.LED_STEM_SIDE


def in_led_housing(x, y, m=0.3):
    """Whether (x, y), in the bore's section, is within m of the housing's
    solid (the lips, the side walls and the land), not in its slot."""
    sw, sd, y_f, y_b, half = led_stem_section()
    if y < y_b - m or abs(x) > half + m:
        return False
    slot = abs(x) < sw / 2 - m and y_f - sd + m < y < y_f - m
    opening = abs(x) < sw / 2 - P.LED_STEM_LIP[0] - m and y < y_f - m
    return not (slot or opening)


def socket_roof_apex():
    """Where the stem's bottom socket's 45 degree roof (socket_cut), carried
    on inwards, would meet the axis."""
    return PLATE_TOP + P.STEM_SPIGOT_L + 0.5 - 0.01 + P.SPIGOT_R + P.FIT


def led_housing():
    """The strip's housing up the stem (stage 15, scb-1xy): side walls and two
    lips, LED_STEM_LIP over the strip's back edges, round a slot on the bore's
    front wall, from the foot socket's roof to the top spigot's face. Its
    underside carries the socket's 45 degree roof on inwards, so the stem
    still prints upright with nothing hanging; everything else is upright
    walls, tilted 10 degrees above the mitre."""
    sw, sd, y_f, y_b, half = led_stem_section()
    R = P.CABLE_BORE / 2
    over = P.LED_STEM_LIP[0]
    H, zc = 200.0, 100.0
    h = Box(2 * half, R + 1 - y_b, H).moved(Pos(0, (R + 1 + y_b) / 2, zc)) & Cylinder(R + 0.6, H).moved(Pos(0, 0, zc))
    h -= Box(sw, sd, H + 2).moved(Pos(0, y_f - sd / 2, zc))
    h -= Box(sw - 2 * over, y_f - sd - y_b + 2, H + 2).moved(Pos(0, (y_f - sd + y_b) / 2, zc))
    # 0.1 over the roof's own cone, so their faces do not coincide (they made
    # the stem invalid), and stopped 1.0 short of its apex
    z_a = socket_roof_apex() + 0.1
    roof = Cone(z_a - 10.0, 1.0, z_a - 11.0).moved(Pos(0, 0, 10.0 + (z_a - 11.0) / 2))
    return mitred(h - roof, 10.0, led_bend_z())


def led_bend_z():
    """Where the strip leaves the bore's front wall (stage 25b, scb-4zi): the
    bend back out of it starts here, in the head frame, 2.0 under the top
    spigot's face, so the strip and its housing stop here and the strip
    runs back over the spigot in the band under the printer."""
    return HEAD_Z0 + P.STEM_SPIGOT_L - 2.0


def led_stem_z0():
    """The stem strip's foot: 0.5 above where both lips are whole."""
    sw, sd, y_f, y_b, half = led_stem_section()
    return socket_roof_apex() - math.hypot(sw / 2 - P.LED_STEM_LIP[0], y_b) + 0.5


def led_stem_strip():
    """The strip in its slot up the stem, LEDs out, 0.2 off the land (as in
    the base's channel), from led_stem_z0() to the top spigot's face."""
    sw, sd, y_f, y_b, half = led_stem_section()
    z0 = led_stem_z0()
    t = P.LED_STRIP_T
    return mitred(Box(P.LED_STRIP_W, t, 300).moved(Pos(0, y_f - 0.2 - t / 2, z0 + 150)), z0, led_bend_z())


def led_handover():
    """Where the head picks the strip up (scb-1xy, scb-9z0): the stem strip's
    end at the top spigot's face, in world terms: (the middle of its end, the
    way it runs on, the way its LEDs face). In the head's own frame (before
    TILT) it is x 0, y = y_f - 0.2 - LED_STRIP_T / 2, z HEAD_Z0 + STEM_SPIGOT_L,
    running up +z, LEDs to +y, 5.0 across x."""
    sw, sd, y_f, y_b, half = led_stem_section()
    y = y_f - 0.2 - P.LED_STRIP_T / 2
    p = (TILT * Location((0, y, led_bend_z()))).position       # stage 25b: where the strip leaves the front wall
    a = math.radians(P.HEAD_TILT)
    return p, Vector(0, -math.sin(a), math.cos(a)), Vector(0, math.cos(a), math.sin(a))


def ring_end(which):
    """The base strip's end (stage 18), at the ports: its middle (in the
    strip's thickness and height) and the polar angle there. "right" is the
    USB-C side (+x), "left" the barrel jack's (-x)."""
    z = P.LED_BAND_Z[0] + P.LED_STRIP_W / 2
    a, b = ell_ab(z)
    w = WALL + 0.2 + P.LED_STRIP_T / 2              # as led_path() lofts it
    x = port_gap_x()[1 if which == "right" else 0]   # the strip stops square at the gap's sides
    y = -(b - w) * math.sqrt(1 - (x / (a - w)) ** 2)
    return (x, y, z), math.atan2(y, x)


def led_link_points():
    if "link" in LEAD_ROUTES:
        return LEAD_ROUTES["link"][1]
    return led_link_points_stage15()


def led_link_points_stage15():
    """The link's route (LED_LINK; stage 18, scb-4f1): three wires from the
    base strip's end at the ports (LED_LINK_END: the barrel jack's side), up
    over the channel's lip, in past J12 (17.6 tall, so beside it, not over)
    between key 3's and key 4's stabilisers, over J11 and J2, under the
    plate at LED_LINK_Z to the bore, and up through the plate's spigot to the
    stem strip's foot. World (x, y, z). (Stage 15's route left from the
    channel's other end, by the rocker, round key 4's stabiliser.)"""
    (xs, ys, z_s), phi = ring_end(P.LED_LINK_END)
    d = math.radians(3.0) * (1 if P.LED_LINK_END == "right" else -1)   # back into the channel
    r_s = math.hypot(xs, ys)
    sw, sd, y_f, y_b, half = led_stem_section()
    z = P.LED_LINK_Z
    return [(xs, ys, z_s),
            ((r_s - 1.5) * math.cos(phi + d), (r_s - 1.5) * math.sin(phi + d), z - 1.5),
            (-17.0, -37.0, z), (-12.0, -29.0, z), (-6.0, -17.0, z), (-3.0, -5.0, z), (-1.0, 1.5, 24.0),
            (0.0, y_f - 0.2 - P.LED_STRIP_T / 2, led_stem_z0())]


# The board's plugs (stage 18, scb-da8): which header takes what, its housing's
# kind and how many leads. J1 (USB-C), J10-J13 take no lead inside.
PLUGS = {"J2": ("XH", 2, "the rocker (in the head, up the bore)"),
         "J3": ("XH", 2, "key 2's switch"), "J4": ("XH", 2, "key 3's switch"),
         "J5": ("XH", 2, "key 4's switch"), "J6": ("XH", 2, "key 1's switch"),
         "J7": ("XH", 3, "the base ring's right end (5 V, GND, data)"),
         "J8": ("PH", 5, "the printer's data, up the bore"), "J9": ("XH", 2, "the printer's power, up the bore")}


KEY_PLUG = ("J6", "J3", "J4", "J5")   # [decision, stage 18] key k + 1's plug: each key to the plug nearest
                                     # it, so no two keys' leads cross (it was J3 to J6 in key order)


def mated_plugs():
    """Each header's plug, mated (stage 18, scb-da8): over the header's own
    outline, from its top to XH_MATED_H (PH_MATED_H for J8) over the board,
    the datasheets' heights. {ref: (solid, top z)}."""
    out = {}
    for ref, (kind, n, _) in PLUGS.items():
        x0, y0, _, x1, y1, z1 = pcb_box(ref)
        top = BOARD_TOP + (P.XH_MATED_H if kind == "XH" else P.PH_MATED_H)
        out[ref] = (Box(x1 - x0, y1 - y0, top - z1).moved(Pos((x0 + x1) / 2, (y0 + y1) / 2, (z1 + top) / 2)), top)
    return out


# The leads' routes in the base (stage 18, scb-da8), [decision]: found on a
# 0.15 grid by enclosure/out/e18/route.py (each plug's leads straight up out
# of its top, over it under the plate (18.4; J8's 18.24), then down to where
# there is room: MID (15.85) over the board's tall capacitors, LOW (12.4)
# between the plugs' rows and under the switches, 14.0 under a switch to its
# pins, 14.85 for key 3's, over the link), each route an obstacle for the
# next; checked here on the real solids (lead_checks). World (x, y, z).
# {name: (leads, [points])}; a key's route ends between its switch's pins.
# J8's five leave its PH-5 plug as two groups, pins 1-2 and 3-5 ("J8:1-2"):
# as one round bundle (2.8) they would not pass over an XH plug (3.16 room).
LEAD_ROUTES = {
    "link": (3, [(-15.41, -43.5, 13), (-17.09, -41.24, 16.5), (-16.6, -37, 17), (-16.6, -37, 12.4),
                 (-15.7, -15.1, 12.4), (-19.45, -12.7, 12.4), (-23.2, -12.4, 12.4), (-25.6, -8.2, 12.4),
                 (-23.5, -3.85, 12.4), (-15.4, 2.15, 12.4), (-1, 2.6, 12.4), (-1, 2.6, 22.32), (0, 5.28, 42.97)]),
    "J9": (2, [(15.5, -11.18, 16.66), (15.5, -11.18, 18.4), (20.75, -11.2, 18.4), (20.8, -11.18, 15.85),
               (18.95, 1.1, 15.85), (4.4, 2.6, 15.85), (4.4, 2.6, 22.32)]),
    "J8:1-2": (2, [(1.55, -10.38, 14.86), (1.55, -10.38, 18.24), (-0.85, -3.4, 18.24), (-0.9, -3.4, 22.32)]),
    "J8:3-5": (3, [(6.55, -10.38, 14.86), (6.55, -10.38, 18.24), (2.6, -4.6, 18.24), (2.6, -4.6, 22.32)]),
    "J7": (3, [(-7.7, -11.03, 16.66), (-7.7, -11.03, 18.3), (-7.75, -15.4, 18.3), (-7.7, -15.4, 12.4),
               (12.05, -31.45, 12.4), (12.05, -40, 12.4), (12, -40, 14.6), (15.56, -41.92, 14.6),
               (13.8, -44.11, 13)]),
    "J4": (2, [(-3.4, -2.8, 16.66), (-3.4, -2.8, 18.4), (-3.4, -6.85, 18.4), (-3.4, -6.9, 15.85), (-13, -7, 15.85),
               (-13.3, -7.15, 15.85), (-13.45, -7.3, 15.85), (-14.35, -8.95, 15.85), (-14.5, -20.05, 15.85),
               (-14.5, -20.05, 14.85), (-28.3, -26.5, 14.85), (-30.25, -24.4, 14.85), (-30.55, -22.15, 14.85)]),
    # stage 25c (Adam 13 Dec, scb-4zi): J2's leads come up at the bore's RIGHT, in the rocker's lane (the head's
    # lanes are 25b's), so they no longer cross the printer's: along behind J8's plugs, up the right of J5's
    # corner (the leads there are 18.4 over the board, J5's run along y -7 only 15.85) and in to x 6.1
    "J2": (2, [(-4.2, -27.25, 16.66), (-4.2, -27.25, 18.4), (9.8, -14, 18.4), (9.8, -3, 18.4), (6.1, 0.2, 18.4),
               (6.1, 0.2, 22.32)]),
    "J5": (2, [(5.2, -2.8, 16.66), (5.2, -2.8, 18.4), (7.4, -7, 18.4), (7.4, -7, 15.85), (17, -7, 15.85),
               (17, -7, 18.4), (23.45, -8.95, 18.4), (23.5, -9, 14), (26.6, -19.3, 14), (26.45, -29.65, 14),
               (22.55, -30.7, 14), (22.25, -30.55, 14)]),
    "J3": (2, [(-12, -2.8, 16.66), (-12, -2.8, 18.4), (-11.95, 11, 18.4), (-12, 11, 15.85), (-16, 15.95, 15.85),
               (-16, 16, 14), (-16.45, 30.05, 14), (-18.55, 30.95, 14), (-21.7, 30.95, 14), (-22.15, 30.65, 14)]),
    "J6": (2, [(13.8, -2.8, 16.66), (13.8, -2.8, 18.4), (13.85, 11, 18.4), (13.8, 11, 15.85),
               (15.95, 15.95, 15.85), (16, 16, 14), (30.05, 16.4, 14), (31.25, 19.25, 14), (31.1, 19.85, 14),
               (30.65, 22.25, 14)]),
}
LEAD_SERVICE = 40.0     # [decision] each lead that long again, so the lid comes down 40 to unplug it


def key_pins(k):
    """Key k's switch's two pins: where a lead is soldered, on the pin's
    side, WIRE_OD / 2 off it, 0.6 over its tip. World (x, y, z)."""
    out = []
    z = PLATE_TOP - P.BK_BELOW - P.BK_PIN_L + 0.6
    for x, y in P.BK_PINS:
        p = (cap_frame(k) * Pos(x, P.SW_R + y, z)).position
        out.append((p.X, p.Y, p.Z))
    return out


def base_lead_paths():
    """Every lead group's path in the base (stage 18; the head's printer
    leads are lead_paths()): {name: (plug, leads, [polyline,
    ...], [length of each lead])}. A key's pair splits between its pins, each
    lead to its own pin's side."""
    out = {}
    for name, (n, pts) in LEAD_ROUTES.items():
        ref = name.split(":")[0]                # "J8:1-2": a plug's leads in groups
        ref = ref if ref in PLUGS else None
        L = tube_length(pts)
        lines = [pts]
        lens = [L] * n
        if ref in KEY_PLUG:
            k = KEY_PLUG.index(ref)
            m = pts[-1]
            lens = []
            for px, py, pz in key_pins(k):
                d = math.hypot(px - m[0], py - m[1])
                f = (d - P.BK_PIN_D / 2 - P.WIRE_OD / 2) / d
                end = (m[0] + f * (px - m[0]), m[1] + f * (py - m[1]), pz)
                lines.append([m, end])
                lens.append(L + math.dist(m, end))
        out[name] = (ref, n, lines, lens)
    return out


def lead_solids():
    """[(label, plug, solid)]: each group's route as its round bundle, a
    key's two ends as single leads."""
    out = []
    for name, (ref, n, lines, _) in base_lead_paths().items():
        sol = tube(lines[0], P.LED_LINK_D if name == "link" else bundle_d(n))
        for ln in lines[1:]:
            sol += tube(ln, P.WIRE_OD)
        what = "LED link wires (base strip's end to the stem strip)" if name == "link" else \
            f"Leads {ref} ({n}{'' if n == PLUGS[ref][1] else ' of ' + str(PLUGS[ref][1]) + ', pins ' + name.split(':')[1]}, " \
            f"to {PLUGS[ref][2]})"
        out.append((what, ref, sol))
    return out


def rocker_leads_points():
    """The rocker's two leads in the base (stage 18, scb-d5u): from J2's plug,
    up out of its top, under the plate to the bore's back, and up it. World."""
    if "J2" in LEAD_ROUTES:
        return LEAD_ROUTES["J2"][1]
    x0, y0, _, x1, y1, z1 = pcb_box("J2")
    xc, yc = (x0 + x1) / 2, (y0 + y1) / 2
    return [(xc, yc, z1 + 1.0), (xc, yc, P.LED_LINK_Z - 0.4), (1.0, -16.0, P.LED_LINK_Z - 0.4),
            (2.5, -4.0, P.LED_LINK_Z), (2.5, -4.0, PLATE_TOP + 2.0)]


def rocker_leads():
    return tube(rocker_leads_points(), bundle_d(P.ROCKER_LEADS))


def bore_leads():
    """The leads at rest up the stem's bore (stage 18; stage 25b: in the back
    half beside the seam's ribs), each WIRE_OD round, from the plate's spigot
    to just over the tilt plane, where the head's leads take them (lead_paths,
    from LEAD_AT), bent as the bore is: J8's five at the bore's back left,
    J9's two at the back right and the rocker's two (J2) beside them, the
    strip's housing on its front wall. [(label, solid)]."""
    d = P.WIRE_OD
    s = d + 0.05
    # stage 18 (scb-da8): they come up through the plate (J8's and J2's over
    # J4's and J5's plugs, J9's in front of them) and draw to these by
    # BORE_REST_Z, behind the strip's foot, and so up to the tilt plane
    dx, dy = LEAD_AT["data"]
    data = [(dx + 1.0 * math.cos(math.radians(90 + 72 * k)), dy + 1.0 * math.sin(math.radians(90 + 72 * k)))
            for k in range(5)]
    power = [(LEAD_AT["power"][0], LEAD_AT["power"][1] + o) for o in (0.6, -0.6)]
    rocker = [(LEAD_AT["rocker"][0], LEAD_AT["rocker"][1] + o) for o in (0.6, -0.6)]
    z0 = BORE_REST_Z
    z_end = HEAD_Z0 + 2.0

    def wires(xys, groups, to):
        out = None
        for x, y in xys:
            w = mitred(Cylinder(d / 2, 300).moved(Pos(x, y, z0 + 150)), z0, z_end)
            out = w if out is None else out + w
        for name, (n, pts) in LEAD_ROUTES.items():
            if name.split(":")[0] in groups:
                # (stage 25c: J2's come up the bore's right and rise straight to z 33 before they lean into
                # their lane, so they pass the power's leads, which lean in from the front, 2.5 clear)
                via = [(pts[-1][0], pts[-1][1], 33.0)] if name == "J2" else []
                out += tube([pts[-1]] + via + [(to[0], to[1], z0 + 0.5)], bundle_d(n))
        return out
    return [("Printer leads up the bore (J8's 5 at the left, J9's 2 at the right)",
             wires(data, ("J8",), LEAD_AT["data"]) + wires(power, ("J9",), LEAD_AT["power"])),
            ("Rocker leads up the bore (J2's 2)", wires(rocker, ("J2",), LEAD_AT["rocker"]))]


BORE_REST_Z = 40.0   # [decision, stage 18] the leads are at the bore's back by here, under the strip's foot


def tube(pts, d):
    """A round bundle d across along the polyline pts: cylinders and balls."""
    from build123d import Sphere
    out = None
    for a, b in zip(pts, pts[1:]):
        a, b = Vector(*a), Vector(*b)
        L = (b - a).length
        c = Cylinder(d / 2, L).moved(Location(Plane(origin=(a + b) * 0.5, z_dir=b - a)))
        out = c if out is None else out + c
    for p in pts[1:-1]:
        out += Sphere(d / 2).moved(Pos(*p))
    return out


def led_link():
    return tube(led_link_points(), P.LED_LINK_D)


# ---------------------------------------------------------------- the head (stage 13)
# Everything here is in the head frame (untilted); head(), led_path() and
# head_leads() lean it back with TILT.
def head_outer():
    """The original's box and R14 rounds. The body prints front down (stage
    17c, scb-2aw), so the front's edges meet the bed: each is a chamfer
    HEAD_BED_CHAMFER from the bed, tangent to the round, up to where the
    round is that steep (stages 13 to 17: 45 degree teardrops on the floor's
    and the top's edges, printed down then)."""
    (cx, cy, cz), (w, d, h) = head_box()
    R = P.HEAD_R
    o = fillet(Box(w, d, h).edges(), R).moved(Pos(cx, cy, cz))
    a = math.radians(P.HEAD_BED_CHAMFER)
    up = R * (1 - math.cos(a))                   # where it touches the round, 2.5 off the bed
    u_b = R * (1 - math.sin(a)) + up / math.tan(a)   # its edge on the bed, 9.6 in from the box's side
    f = Plane(origin=(cx, cy + d / 2, cz), x_dir=(1, 0, 0), z_dir=(0, -1, 0)) * \
        RectangleRounded(w - 2 * u_b, h - 2 * u_b, R - u_b)
    return o + extrude(f, amount=up, taper=-(90.0 - P.HEAD_BED_CHAMFER))


def head_inner():
    (cx, cy, cz), (w, d, h) = head_box()
    t = P.HEAD_WALL
    return fillet(Box(w - 2 * t, d - 2 * t, h - 2 * t).edges(), P.HEAD_R - t).moved(Pos(cx, cy, cz))


def head_seam():
    """The seam (stage 17c, scb-2aw): where the back's rounds meet the back
    face's flat. (half wide, half tall, the back face's y), head frame."""
    (cx, cy, cz), (w, d, h) = head_box()
    return w / 2 - P.HEAD_R, h / 2 - P.HEAD_R, cy - d / 2


def head_inside():
    """The body's inside (stage 17c): head_inner(), but from HEAD_R in from
    the back face to the lid's opening its back rounds, which would be
    ceilings as the body prints front down, close at 45 degrees instead."""
    (cx, cy, cz), (w, d, h) = head_box()
    R, t = P.HEAD_R, P.HEAD_WALL
    hx, hz, y_out = head_seam()
    inner = head_inner()
    keep = inner & Box(w, d, h).moved(Pos(cx, y_out + R + d / 2, cz))
    f = Plane(origin=(cx, y_out + t, cz), x_dir=(1, 0, 0), z_dir=(0, 1, 0)) * Rectangle(2 * hx, 2 * hz)
    return keep + (extrude(f, amount=R - t, taper=-45) & inner)


def head_opening():
    """The lid's opening through the back: the back face's flat, through the
    wall, its edges the rounds' tangent line. Head frame."""
    (cx, cy, cz), _ = head_box()
    hx, hz, y_out = head_seam()
    t = P.HEAD_WALL
    return Box(2 * hx, t + 2, 2 * hz).moved(Pos(cx, y_out + t / 2, cz))


def led_stem_y():
    """The strip's middle in y in the stem: flat on the bore's front wall,
    LEDs to +y (led_handover, stage 15)."""
    sw, sd, y_f, y_b, half = led_stem_section()
    return y_f - 0.2 - P.LED_STRIP_T / 2


def led_y():
    """The strip's middle in y round the head, head frame: the loop plane,
    LED_LOOP_GAP behind the printer's back face (stages 13 to 22 had it
    10.7 behind the head's middle with the stem 16 back: the same place in
    the head). The strip comes back to it from the stem's front wall in the
    band under the printer (head_strip_local, stage 25b), twists there and
    stays in that plane all round the head."""
    (cx, cy, cz), (w, d, h) = head_box()
    return cy + d / 2 - P.PRN_BODY_L - P.LED_LOOP_GAP


def led_prof(i, y0, y1, i1=None):
    """The head's inside in the strip's plane, inset i (rounds and all), from
    y0 to y1: a solid. With i1, its inset goes on to i1 at y1 (a taper)."""
    (cx, cy, cz), (w, d, h) = head_box()
    t = P.HEAD_WALL
    f = Plane(origin=(cx, y0, cz), x_dir=(1, 0, 0), z_dir=(0, 1, 0)) * \
        RectangleRounded(w - 2 * t - 2 * i, h - 2 * t - 2 * i, P.HEAD_R - t - i)
    if i1 is None or abs(i1 - i) < 1e-9:
        return extrude(f, amount=y1 - y0)
    return extrude(f, amount=y1 - y0, taper=math.degrees(math.atan((i1 - i) / (y1 - y0))))


def led_ring(i0, i1, y0, y1):
    """The band between the head's inside, inset i0 and i1, from y0 to y1:
    the section in the plane of the strip's loop, rounds and all."""
    return led_prof(i0, y0, y1) - led_prof(i1, y0 - 1, y1 + 1)


def led_floor_gap():
    """Where the strip is off the floor round the socket: from its end (-x),
    0.5 short of the socket's sleeve (stage 17, Adam: "a full circle of the
    head unit"; until then -16), to where the hairpin's bend comes down onto
    the floor (+x)."""
    return -(P.SPIGOT_R + P.FIT + P.SLEEVE_WALL + 0.5), 16.0


def led_z_twist():
    """Where the strip starts its twist: 1.0 up the loop plane from where
    its second bend ends (stage 25b; stages 13 to 24: just out of the
    socket's top)."""
    return HEAD_Z0 + P.LED_UNDER_Z + P.LED_BEND_R + 1.0


def led_lip():
    """The J pocket's hook (stage 17c), in the inset-y plane: (its tip's
    inset, its tip's y, the skin's top y). The tip is 0.8 out from the skin,
    0.45 over the strip's back face, 45 degrees above (the lead-in) and below
    it, the underside LED_CHANNEL_FIT / 2 clear of the strip's back edge."""
    yc = led_y()
    s0 = P.LED_SKIN[0]
    ti = s0 - 0.8
    back = P.LED_STRIP_T + 0.05                      # the strip's back face, out from the wall
    tip_y = yc - P.LED_STRIP_W / 2 - (P.LED_CHANNEL_FIT / 2 + 0.022) - (back - ti)
    return ti, tip_y, tip_y - (s0 - ti)


def head_channel():
    """The strip's J pocket round the head in the plane led_y() (stage 17c,
    scb-2aw; the body prints front down): the front rib, LED_RIB out from
    the wall, its underside a 45 degree gusset into the wall; a skin LED_SKIN
    from the wall rising from it past the strip's back edge, its top a hook
    over the strip, 45 degrees above (the lead-in) and below. The back rib
    and lips of stages 13 to 17 would hang over the strip as it prints. Cut
    where the strip is off the floor round the socket, and the skin where it
    bends up to the hairpin. The hairpin's leg has its own guide
    (hairpin_guide, stage 20; stage 17c's would not print)."""
    yc = led_y()
    half = P.LED_STRIP_W / 2 + P.LED_CHANNEL_FIT / 2
    rt, rh = P.LED_RIB
    s0, st = P.LED_SKIN
    y_f = yc + half                                   # the pocket's floor, the rib's back face
    rib = led_ring(-0.5, rh, y_f, y_f + rt)
    gus = led_prof(-0.5, y_f + rt, y_f + rt + rh) - led_prof(rh, y_f + rt, y_f + rt + rh + 0.5, -0.5)
    ti, ty, top = led_lip()
    skin = led_ring(s0, s0 + st, top, y_f + 0.01)
    up = led_prof(s0, top, ty, ti) - led_prof(s0 + st, top - 0.5, ty + 0.5)
    down = led_prof(ti, ty, ty + (s0 - ti), s0) - led_prof(s0 + st, ty - 0.5, ty + (s0 - ti) + 0.5)
    lip = up + down
    g0, g1 = led_floor_gap()
    x_leg = 2 * P.LED_HAIRPIN_R
    ch = rib + gus
    ch -= Box(g1 - g0, 40, 20).moved(Pos((g0 + g1) / 2, yc, HEAD_Z0 + 10))
    # no skin where the strip bends up off the floor to the hairpin
    x1 = x_leg + P.LED_FLOOR_BEND_R + 0.5
    sk = skin + lip
    sk -= Box(x1 - g0, 40, 20).moved(Pos((g0 + x1) / 2, yc, HEAD_Z0 + 10))
    return ch + sk


def below(z):
    return Box(400, 400, 200).moved(Pos(0, 0, z - 100))


def above(z):
    return Box(400, 400, 200).moved(Pos(0, 0, z + 100))


def socket_side_cut(z0, length, back=90.0):
    """The head's socket (stage 17c): socket_cut, for a body that prints on
    its side, -y up. Its bore and groove each get a roof (flat at their own
    radius, 35 degree ears, Bambu's limit 31) except over the last 1.0 below
    the groove's floor, where the round bore is the ledge the top hook
    catches on (the hook sits 13 degrees off the top, x 1.5 to 3.5). The
    key's slot is at +x, its faces flat: 1.8 deep, a bridge. Head frame."""
    r = P.SPIGOT_R + P.FIT
    top = z0 + length
    g_lo = top - 2.8 - 0.1
    r_g = r + P.SNAP_HOOK + 0.2
    c = socket_cut(z0, length, back)

    def roof(rr, za, zb):
        a = math.radians(35.0)
        tx, ty = rr * math.sin(a), rr * math.cos(a)  # where the 35 degree ears touch the round
        fx = tx - (rr - ty) / math.tan(a)            # the flat's half width at rr
        pts = [(-tx, -ty), (-fx, -rr), (fx, -rr), (tx, -ty)]
        f = Plane.XY.offset(za) * make_face(Polyline(*pts, close=True))
        return extrude(f, amount=zb - za)
    c += roof(r, z0 - 0.01, g_lo - 1.0)
    c += roof(r_g, groove_floor(top, r_g, back), g_lo + 1.8)    # stage 21: from the cone floor's top edge
    return c


def socket_rim():
    """Stage 22 (scb-21j): the head socket's 45 degree roof (socket_cut)
    came out through the sleeve's flat top (sleeve_solid) in a knife edge,
    under two lines for its last 0.8 (0.60 at its thinnest, the thin-wall
    scan). This round hole, SOCKET_RIM wider than where the roof comes out,
    cuts it back to a square edge SOCKET_RIM thick. Head frame."""
    r = P.SPIGOT_R + P.FIT
    z_c = HEAD_Z0 + P.STEM_SPIGOT_L + 0.5          # where the roof starts, r out
    z1 = HEAD_Z0 + P.STEM_SPIGOT_L + P.SLEEVE_OVER  # the sleeve's top
    rho = r - (z1 - z_c) + P.SOCKET_RIM
    z_lo = z_c + (r - rho) - 0.01
    return Cylinder(rho, z1 + 1 - z_lo).moved(Pos(0, 0, (z1 + 1 + z_lo) / 2))


def sleeve_solid():
    """The socket's sleeve inside the head, and what holds it as the body
    prints on its front (stage 17c): a round boss sticking out of a wall, so
    under it (+y, down as it prints) a block no wider than the sleeve, its
    underside 45 degrees from the sleeve's bottom at its end to the floor
    (y 26 there). Head frame, before the bore is cut."""
    r = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    L = P.STEM_SPIGOT_L + P.SLEEVE_OVER
    z1 = HEAD_Z0 + L
    sl = Cylinder(r, L).moved(Pos(0, 0, HEAD_Z0 + L / 2))
    R = 40.0
    prof = [(0, 0, z1), (0, r, z1), (0, r + R, z1 - R), (0, 0, z1 - R)]
    return sl + extrude(make_face(Polyline(*prof, close=True)), amount=r, both=True, dir=(1, 0, 0))


def hairpin_guide():
    """The hairpin's guide (stage 20, scb-dp1): a slot for the leg it comes
    down to the floor on, in a wedge on the floor, open behind (-y) and
    closed in front, LED_CHANNEL_FIT / 2 round the strip. Pushed forward
    into the slot, the leg stands where it was bent and cannot fall over
    sideways or forward. The body prints front down (-y up), so the wedge
    rises from the floor 45 degrees towards the back: its top runs y + z =
    k, LED_GUIDE_CLEAR from the printer's back bottom edge, up to its back
    face LED_GUIDE_BACK behind the strip's back edge. The outer fin is
    LED_GUIDE_T, and stops above the floor bend, which passes under it; the
    inner one runs into the socket's sleeve. Head frame. Returns (the
    guide, k, the slot's front stop y)."""
    (cx, cy, cz), (w, d, h) = head_box()
    yc = led_y()
    W, T = P.LED_STRIP_W, P.LED_STRIP_T
    g = P.LED_CHANNEL_FIT / 2
    x_leg = 2 * P.LED_HAIRPIN_R
    x0 = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL - 0.5                 # into the sleeve
    x1 = x_leg + T / 2 + g + P.LED_GUIDE_T
    z0 = HEAD_Z0 + P.HEAD_WALL - 0.5                               # into the floor
    y_b = yc - W / 2 - P.LED_GUIDE_BACK
    y_pr = cy + d / 2 - P.PRN_BODY_L                               # the printer's back face
    z_pr = cz - P.PRN_BODY_WH[1] / 2                               # ...and its bottom
    k = y_pr + z_pr - P.LED_GUIDE_CLEAR * math.sqrt(2)
    prof = [(0, y_b, z0), (0, y_b, k - y_b), (0, k - z0, z0)]
    wedge = extrude(make_face(Polyline(*prof, close=True)), amount=x1 - x0, dir=(1, 0, 0)).moved(Pos(x0, 0, 0))
    y_s = yc + W / 2 + g
    z_t = k - y_b + 1                                              # over the wedge's top, at its back face
    slot = Box(T + 2 * g, y_s - y_b + 1, z_t - z0 + 1).moved(Pos(x_leg, (y_s + y_b - 1) / 2, (z_t + z0 - 1) / 2))
    z_bend = HEAD_Z0 + P.HEAD_WALL + 0.05 + T / 2 + P.LED_FLOOR_BEND_R   # where the leg meets the bend
    xo = x_leg + T / 2 + g
    under = Box(x1 + 1 - xo, y_s - y_b + 1, z_bend + g - z0 + 1).moved(
        Pos((xo + x1 + 1) / 2, (y_s + y_b - 1) / 2, (z_bend + g + z0 - 1) / 2))
    return wedge - slot - under, k, y_s


def lid_snap_sizes():
    """The lid's snaps along y and out from the head's middle (stage 17c,
    scb-2aw; stage 21 the one hook, scb-fa4): (y_p the lid's inside face,
    y_top each arm's top, A the rib's lip's inner face, B the rib's inner
    face over the printer, a_out each arm's outer face, y_g where the lip's
    45 degree back face meets its inner face). The hook's back face starts
    0.2 over the arm's underside at its tip (lid_hook_y0) and rises HOOK_BACK
    out, HOOK_PROUD proud, then its tip, then the lead-in back to the arm.
    With the arm bent HOOK_PRELOAD, its back face lies on the lip's. The lip
    is HOOK_PROUD + 0.2 deep, so the hook's tip clears the rib behind it by
    0.3 with the arm straight. Head frame."""
    hx, hz, y_out = head_seam()
    y_p = y_out + P.HEAD_WALL
    y_top = y_p + P.SNAP_SLIT + P.HOOK_ARM + P.SNAP_H
    B = P.PRN_BODY_WH[1] / 2 + P.LID_RIB[1]
    A = B - (P.HOOK_PROUD + 0.2)
    a_out = A - P.HOOK_FIT
    y_g = y_top - P.SNAP_H + 0.2 + P.HOOK_FIT + P.HOOK_PRELOAD
    return y_p, y_top, A, B, a_out, y_g


def lid_hook_y0():
    """Where each lid hook's back face leaves its arm, y (stage 21)."""
    return lid_snap_sizes()[1] - P.SNAP_H + 0.2


def lid_snap_at():
    """Each snap: (sx, sz, the hook's middle x, the arm's root x, its tip x),
    the top pair then the bottom pair. Each arm runs outwards from its root,
    its hook at its tip (stage 21: the one hook, HOOK_W flush with the tip)."""
    out = []
    for sz in (1, -1):
        for sx in (-1, 1):
            xh = sx * P.LID_SNAP_X
            xt = xh + sx * P.HOOK_W / 2
            out.append((sx, sz, xh, xt - sx * P.HOOK_ARM, xt))
    return out


def hook_profile(a_out, y0, back=None):
    """The one hook in section (stage 21, scb-fa4), as (out, along the push):
    from the arm's outer face a_out, its back face leaving the arm at y0 and
    going HOOK_PROUD out at back degrees from the push (HOOK_BACK), its tip
    HOOK_TIP, then the HOOK_LEAD lead-in back to the arm; 0.3 into the arm.
    Until stage 21 this was 17c's hook: SNAP_HOOK (0.6) proud, 45 and 30."""
    h = P.HOOK_PROUD
    b = P.HOOK_BACK if back is None else back
    y1 = y0 + (h / math.tan(math.radians(b)) if b < 89.99 else 0.0)
    lead = h / math.tan(math.radians(P.HOOK_LEAD))
    return [(a_out - 0.3, y0), (a_out, y0), (a_out + h, y1), (a_out + h, y1 + P.HOOK_TIP),
            (a_out, y1 + P.HOOK_TIP + lead), (a_out - 0.3, y1 + P.HOOK_TIP + lead)]


def lid_hook(sx, sz, xh):
    """One arm's hook, HOOK_W wide round xh, 0.3 into the arm. Head frame."""
    (cx, cy, cz), _ = head_box()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    prof = hook_profile(a_out, lid_hook_y0())
    w = P.HOOK_W
    return extrude(make_face(Polyline(*[(xh - w / 2, y, cz + sz * o) for o, y in prof], close=True)), amount=w,
                   dir=(1, 0, 0))


def lid_arms(hooks=True):
    """The lid's four snap arms on their posts (stage 17c, scb-2aw; stage 21
    the one hook's arm): each HOOK_T thick, HOOK_ARM long from its root to its
    tip, its underside rising 45 degrees from SNAP_SLIT over the lid at the
    root, SNAP_H tall at the tip; its post HOOK_POST along the edge and
    thick, standing on the lid; the hook at its tip. Head frame."""
    (cx, cy, cz), _ = head_box()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    t, ps = P.HOOK_T, P.HOOK_POST
    out = None
    for sx, sz, xh, xr, xt in lid_snap_at():
        y_u = y_p + P.SNAP_SLIT
        prof = [(xr, y_u), (xt, y_u + P.HOOK_ARM), (xt, y_top), (xr - sx * 0.01, y_top), (xr - sx * 0.01, y_u)]
        o0 = a_out - t
        arm = extrude(make_face(Polyline(*[(x, y, cz + sz * o0) for x, y in prof], close=True)), amount=t, dir=(0, 0, sz))
        post = Box(ps, y_top - y_p + 0.01, ps).moved(Pos(xr - sx * ps / 2, (y_top + y_p - 0.01) / 2, cz + sz * (a_out - ps / 2)))
        s = arm + post
        if hooks:
            s += lid_hook(sx, sz, xh)
        out = s if out is None else out + s
    return out


def lid_hooks():
    """The four hooks alone (stage 17c), head frame."""
    out = None
    for sx, sz, xh, xr, xt in lid_snap_at():
        h_ = lid_hook(sx, sz, xh)
        out = h_ if out is None else out + h_
    return out


def lid_snap_forces():
    """The head's lid's snaps: hook_forces() for an arm whose height falls
    from HOOK_ARM + SNAP_H at the root to SNAP_H at the tip (the 45 degree
    underside)."""
    return hook_forces(lambda s: P.SNAP_H + P.HOOK_ARM - s)


def hook_forces(height, back=None):
    """The one hook on an arm height(s) tall s from its root (stage 21,
    scb-fa4): (strain going in, the arm's stiffness at the hook's near end
    N/mm, the force there with the arm bent its overlap N, to pull a hook off
    N, to push it on N, the pull-in its preload gives home N). Going in, the
    arm bends HOOK_PROUD - HOOK_FIT and 0.1 for a catch printed tight, at the
    hook's near end (beam()). Pulled off, the back face (HOOK_BACK, friction
    SNAP_MU) slides over the catch with the arm bent its overlap; pushed on,
    the lead-in (HOOK_LEAD). A square back face does not slide: its pull is
    None. Until stage 21 (snap_forces) the strain was taken over the arm's
    whole length and the force at the hook's middle, 1.0 further out."""
    b = P.HOOK_BACK if back is None else back
    a = P.HOOK_ARM - P.HOOK_W
    over = P.HOOK_PROUD - P.HOOK_FIT
    strain = beam(a, P.HOOK_T, height, over + 0.1)[2]
    k, f, _ = beam(a, P.HOOK_T, height, over)
    r = slide(b)
    return (strain, k, f, None if r is None else f * r, f * slide(P.HOOK_LEAD),
            k * P.HOOK_PRELOAD * slide(b, back=True))


def lid_crush_ribs():
    """Two crush ribs on each of the lid's side edges (LID_CRUSH), at a
    third and two thirds of its height, from 1.0 under its face to its
    inside: each stands LID_CRUSH[0] into the opening's side. Head frame."""
    (cx, cy, cz), _ = head_box()
    hx, hz, y_out = head_seam()
    e, r = P.LID_CRUSH
    out = None
    for sx in (-1, 1):
        for z in (cz - hz / 2, cz + hz / 2):
            c = Cylinder(r, P.HEAD_WALL - 1.0).moved(Rot(90, 0, 0)).moved(
                Pos(sx * (hx + e - r), y_out + 1.0 + (P.HEAD_WALL - 1.0) / 2, z))
            out = c if out is None else out + c
    return out


def snap_ribs():
    """The body's four ribs the lid's hooks click behind (stage 17c, scb-2aw):
    each LID_RIB[0] wide round its hook, rising from the front wall LID_RIB[1]
    over the printer's top (under its bottom) to the lid's inside, where its
    end is the lid's stop. Its back end is a lip HOOK_PROUD + 0.2 deeper,
    which the hook passes, its back face 45 degrees (an overhang as the body
    prints front down). Out from the middle it stops LID_RIB[2] short of the
    strip pocket's skin, and joins the wall in front of the LED rib's gusset.
    Head frame."""
    (cx, cy, cz), (w, d, h) = head_box()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    t = P.HEAD_WALL
    W = h / 2 - t
    S = W - P.LED_SKIN[0] - P.LED_SKIN[1] - P.LID_RIB[2]
    yc = led_y()
    rt, rh = P.LED_RIB
    y_j = yc + P.LED_STRIP_W / 2 + P.LED_CHANNEL_FIT / 2 + rt + rh + 0.5
    y_w = cy + d / 2 - t + 0.5
    prof = [(y_p, A), (y_g, A), (y_g + (B - A), B), (y_w, B), (y_w, W + 1.0), (y_j, W + 1.0), (y_j, S), (y_p, S)]
    rw = P.LID_RIB[0]
    out = None
    for sx, sz, xh, xr, xt in lid_snap_at():
        r = extrude(make_face(Polyline(*[(xh - rw / 2, y, cz + sz * o) for y, o in prof], close=True)), amount=rw, dir=(1, 0, 0))
        out = r if out is None else out + r
    return out & head_outer()


def pry_notch():
    """The pry notch (stage 17c): in the body under the lid's bottom edge,
    its middle, LID_PRY wide and deep, from the back face to 1.5 behind the
    lid's inside, so a fingernail or a coin's edge gets behind the lid and
    levers it out on the notch's edge. Out of sight under the head. Head frame."""
    (cx, cy, cz), _ = head_box()
    hx, hz, y_out = head_seam()
    pw, pd = P.LID_PRY
    y1 = y_out + P.HEAD_WALL + 1.5
    return Box(pw, y1 - y_out + 1, pd + 0.01).moved(Pos(cx, (y1 + y_out - 1) / 2, cz - hz - pd / 2 + 0.005))


def head_lid_local():
    """The lid (stage 17c, scb-2aw): the back face's flat, FIT less round,
    HEAD_WALL thick, in the body's opening and flush with it; its four snap
    arms and the crush ribs on its side edges. Nothing is fixed to it (stage
    22, scb-s0v: the rocker went under the head's floor), so it comes off
    free. It prints outer face down, the arms up. Head frame."""
    (cx, cy, cz), _ = head_box()
    hx, hz, y_out = head_seam()
    t, F = P.HEAD_WALL, P.FIT
    lid = Box(2 * hx - 2 * F, t, 2 * hz - 2 * F).moved(Pos(cx, y_out + t / 2, cz))
    lid += lid_crush_ribs()
    return cut_arrows(lid + lid_arms(), "head_lid", "head")    # stage 23 (scb-6cl): A's


def head_local(guide=True, rim=True):
    """The head body and its lid, head frame (stage 17c, scb-2aw). guide:
    with the hairpin's guide (stage 20; the joint 2 test piece leaves it
    out, so Test prints 9's file stays as printed). Stage 22 (scb-s0v): the
    rocker's pod under the floor, its opening and clip room. rim: the
    socket's top cut back to a square edge (stage 22, scb-21j; the joint 2
    test piece leaves it out, so Test prints 10's file stays as it is)."""
    (cx, cy, cz), (w, d, h) = head_box()
    body = head_outer() + rocker_pod() - head_inside() - head_opening()
    front = cy + d / 2
    pw, ph, pz = head_port()
    body -= Box(pw, 20, ph).moved(Pos(0, front, pz))              # the printer's port
    body -= pry_notch()
    # the socket's sleeve and what holds it as the body prints on its front
    body += sleeve_solid() & head_inner()
    # the LED strip's J pocket, and the four ribs the lid's hooks click behind
    body += head_channel() & head_inner()
    body += snap_ribs()
    if guide:
        body += hairpin_guide()[0]
    body -= socket_side_cut(HEAD_Z0, P.STEM_SPIGOT_L, P.STEM_RELEASE[1])
    if rim:
        body -= socket_rim()
    body -= bracket_seats()
    body -= head_rocker_cuts()
    body = cut_arrows(body, "head", "head")    # stage 23 (scb-6cl): A's and G's
    return body, head_lid_local()


def bracket_seats():
    """Where each bracket's wide end lies on the front wall's back face, its
    outer 1.2 is past the face's flat, over the inside's round, which comes
    0.07 into it (stage 17 cut this with the cradles, stage 17c dropped
    them): let in there flat, FIT round the end, 0.5 deep. It opens
    upwards as the body prints front down. Head frame."""
    (cx, cy, cz), _ = head_box()
    bw = P.PRN_BODY_WH[0]
    t, h0, _, _ = P.PRN_BRACKET
    _, y_f = screw_axes()
    x0, x1 = bw / 2, bw / 2 + t + P.FIT
    s = Box(x1 - x0, 0.5, h0 + 2 * P.FIT).moved(Pos((x0 + x1) / 2, y_f - 0.25, cz))
    return s + s.mirror(Plane.YZ)


# How the head goes together (stage 17c, scb-2aw): the printer goes in from the
# front, everything else from behind with the lid off. head_checks() checks each step.
# Stage 22 (scb-s0v): the rocker goes in from below, and its plug under the printer.
HEAD_ASSEMBLY = [
    "The rocker: solder a 2-pin XH header on two short wires to its tabs, heat-shrink over each; feed the "
    "header and wires up through the opening in the pod under the head's floor, in front of the socket, "
    "then push the rocker in from below, body first, its long side across, until its clips snap over the "
    "panel.",
    "Lay the LED strip in its housing on the stem's front half (H1) and the printer's data and power leads "
    "and the rocker's two (J2's, housings on) in their jaws in the back half (H2), their ends past the "
    "stem's two ends; click H1 onto H2 along the seam (four clicks a side), push the stem into the base "
    "until it clicks, then the head onto the stem's spigot until it clicks (a firm pull takes it off again), "
    "the strip and wires coming up through the socket into the head's open back.",
    "From behind: twist the strip at the riser and over in a hairpin, down onto the floor; push the "
    "hairpin's leg forward into its slot in the guide on the floor, between the two fins and against the "
    "slot's end, the bend under the outer fin; then press the strip into its pocket all round, its edge "
    "past the pocket's hook, with a pencil's blunt end (a finger is too fat past the back's 45 degree "
    "closing), and a fingernail or a spudger beside each of the lid's ribs and by the socket.",
    "J2's two wires: take them up behind where the printer goes and left over the strip's twist; their "
    "housing is on (the stem is in two halves, so it never went up the bore), and, reaching in through "
    "the printer's port, plug it onto the rocker's header; lay the plug on the floor "
    "left of the socket's buttress, along the head, under where the printer goes.",
    "Draw the printer's two leads out through the port and plug them into the printer's back (the data plug "
    "top left and the power plug top right, seen from behind), the printer outside.",
    "Slide the printer in through the port, back first, the leads going in ahead of it, until the bezel "
    "rests on the head's front face.",
    "From behind, through the open back: thread each clear bracket on its screw and slide it forward along "
    "the printer's side groove; turn each screw home on a PH1 (shaft at least 45 long): its tip pushes the "
    "bracket forward onto the front wall's back face, clamping the wall against the bezel.",
    "Set the lid in its opening and press it home, top edge then bottom: each of its four hooks clicks "
    "behind its rib. Nothing is fixed to the lid and no wire runs to it.",
    "To take the lid off: a coin or a fingernail in the notch under its bottom edge, lever it out, then "
    "pull the top edge; it comes away free. To take the printer out: undo both side screws and slide the "
    "brackets off backwards; slide the printer out and unplug it. With the printer out, the rocker's plug "
    "is under where it was.",
]


def head():
    body, lid = head_local()
    return [named(body.moved(TILT), "Head body", "white"), named(lid.moved(TILT), "Head lid (snaps on)", "white")]


def strip_arc(cy, cz, R, up):
    """A quarter of the strip round (cy, cz), in the head frame, its middle R
    out (stage 25b): up, the first bend (from +z round to -y, its centre
    behind and under it), else the second (from -y round to +z, its centre
    above and in front)."""
    W, T = P.LED_STRIP_W, P.LED_STRIP_T
    ring = (Cylinder(R + T / 2, W) - Cylinder(R - T / 2, W + 1)).moved(Rot(0, 90, 0)).moved(Pos(0, cy, cz))
    q = R + T
    if up:
        return ring & Box(W + 2, q, q).moved(Pos(0, cy + q / 2, cz + q / 2))
    return ring & Box(W + 2, q, q).moved(Pos(0, cy - q / 2, cz - q / 2))


def strip_run_local():
    """The strip from the bore's front wall to the loop plane (stage 25b):
    up the wall to led_bend_z(), back in the band under the printer (its
    middle LED_UNDER_Z over the floor's outside) and up behind the printer to
    led_z_twist(), two bends of LED_BEND_R. Head frame."""
    W, T, R = P.LED_STRIP_W, P.LED_STRIP_T, P.LED_BEND_R
    y0, yc = led_stem_y(), led_y()
    zb = led_bend_z()
    zr = HEAD_Z0 + P.LED_UNDER_Z
    z1 = zr - R                                       # the first bend's centre height, under the band
    z1 = zb
    assert abs((zb + R) - zr) < 0.31, (zb + R, zr)
    run = Box(W, (y0 - R) - (yc + R), T).moved(Pos(0, ((y0 - R) + (yc + R)) / 2, zr))
    up = Box(W, T, led_z_twist() - (zr + R)).moved(Pos(0, yc, (led_z_twist() + zr + R) / 2))
    stub = Box(W, T, 0.5).moved(Pos(0, y0, zb))       # 0.25 over the stem strip's end, so they are one piece
    return stub + strip_arc(y0 - R, zb, R, True) + run + strip_arc(yc + R, zr + R, R, False) + up


def head_strip_local():
    """The strip in the head, head frame: from the bore's front wall (the
    hand-over, led_bend_z) back in the band under the printer and up behind
    it (strip_run_local, stage 25b), a 90 degree twist (LED_TWIST_L) that
    turns its LEDs from the front (+y) to the right (+x), a hairpin over to
    the right, its leg down in its guide (hairpin_guide) to the floor, then
    round the head flat on its inside, LEDs into the wall: the floor's right
    run, the right wall, the top, the left wall and the floor's left run, to
    its end short of the socket."""
    yc = led_y()
    W, T = P.LED_STRIP_W, P.LED_STRIP_T
    z_tw = led_z_twist()
    z_top = z_tw + P.LED_TWIST_L
    up = strip_run_local()
    secs = [Pos(0, yc, z_tw + P.LED_TWIST_L * k / 6) * Rot(0, 0, -90 * k / 6) * Rectangle(W, T) for k in range(7)]
    twist = loft(secs)
    R = P.LED_HAIRPIN_R
    hp = (Cylinder(R + T / 2, W) - Cylinder(R - T / 2, W + 1)).moved(Rot(90, 0, 0)).moved(Pos(R, yc, z_top))
    hp &= Box(4 * R, 2 * W, 2 * R).moved(Pos(R, yc, z_top + R))
    x_leg = 2 * R
    zf = HEAD_Z0 + P.HEAD_WALL + 0.05 + T / 2                     # the floor run's middle
    rb = P.LED_FLOOR_BEND_R
    leg = Box(T, W, z_top - (zf + rb)).moved(Pos(x_leg, yc, (z_top + zf + rb) / 2))
    bend = (Cylinder(rb + T / 2, W) - Cylinder(rb - T / 2, W + 1)).moved(Rot(90, 0, 0)).moved(Pos(x_leg + rb, yc, zf + rb))
    bend &= Box(rb + T, W + 2, rb + T).moved(Pos(x_leg + rb - (rb + T) / 2, yc, zf + rb - (rb + T) / 2))
    loop = led_ring(0.05, 0.05 + T, yc - W / 2, yc + W / 2)
    g0, g1 = led_floor_gap()
    loop -= Box(x_leg + rb - g0, 30, 30).moved(Pos((x_leg + rb + g0) / 2, yc, HEAD_Z0 + 15))
    return up + twist + hp + leg + bend + loop


# Where the leads sit in the bore's back half (stage 25b, scb-4zi): x, y in the bore's section (+y the
# front), the strip's housing on the front wall; the seam's ribs inside the bore at |x| 4.3 to 7.3,
# |y| under SEAM_RIB_T / 2. The data (5) at the left, the power's two (J9) and the rocker's two (J2)
# at the right, each group in its lane (LEAD_LANE) beside the strip's band under the printer.
LEAD_AT = {"data": (-4.4, -2.4), "power": (3.6, -2.4), "rocker": (5.6, -1.6)}


def lead_paths():
    """The printer's two leads, each from the stem's bore beside the strip,
    back in the band under the printer in its lane (LEAD_AT; the sleeve
    trimmed, the strip beside them), up behind the printer's plugs
    (LEAD_BACK_Y) and into its plug from behind, every bend WIRE_BEND_MIN
    (stage 17: to the real sockets, the data's at the top left seen from
    behind and the power's at the top right). The power lead rises at x 30,
    clear of the right screw's screwdriver (x 36.7), and 5 behind the data's
    rise, so the rocker's leads (J2, at the rise before it) pass in front of
    it. [(points, wires)], head frame."""
    (cx, cy, cz), (w, d, h) = head_box()
    y_plug = cy + d / 2 - P.PRN_BODY_L - P.PRN_PLUG_OUT
    yb = P.LEAD_BACK_Y
    sx, sz = P.PRN_SERIAL[:2]
    px, pz = P.PRN_POWER[:2]
    (xd, yd), (xp, yp) = LEAD_AT["data"], LEAD_AT["power"]
    zb = HEAD_Z0 + P.LED_UNDER_Z
    z0 = HEAD_Z0 + 1
    return [([(xd, yd, z0), (xd, yd, zb), (xd, yb, zb), (xd, yb, HEAD_Z0 + 32), (sx, yb, HEAD_Z0 + 32), (sx, yb, cz + sz),
              (sx, y_plug, cz + sz)], 5),
            ([(xp, yp, z0), (xp, yp, zb), (xp, yb - 5, zb), (xp, yb - 5, HEAD_Z0 + 32), (30.0, yb - 5, HEAD_Z0 + 32),
              (30.0, yb - 5, cz + pz), (px, y_plug, cz + pz)], 2)]


def head_leads_local():
    """The two leads as round bundles along lead_paths(): head frame."""
    out = None
    for pts, n in lead_paths():
        path = FilletPolyline(*pts, radius=P.WIRE_BEND_MIN)
        s = sweep(Plane(origin=pts[0], z_dir=(0, 0, 1)) * Circle(bundle_d(n) / 2), path=path)
        out = s if out is None else out + s
    return out


def head_leads():
    return named(head_leads_local().moved(TILT), "Printer leads (J8 data, J9 power)", "comp")


def led_path():
    """The strip: the U channel round the base wall (not the port sector), the
    three wires from its end to the stem strip (LED_LINK), the stem strip in
    its slot up the bore, LEDs out to the front (stage 15), and round the head
    in its channel (head_strip_local, stage 13)."""
    lo = P.LED_BAND_Z[0]
    strip = ell_loft([lo, lo + P.LED_STRIP_W], WALL + 0.2) - ell_loft([lo - 1, lo + P.LED_STRIP_W + 1], WALL + 0.2 + P.LED_STRIP_T)
    strip -= port_sector()
    riser = led_stem_strip()
    return [named(strip, "LED strip base channel", "led"), named(riser, "LED strip up the stem", "led"),
            named(head_strip_local().moved(TILT), "LED strip in the head", "led"),
            named(led_link(), "LED link wires (base strip's end to the stem strip)", "led")]


def lid_floor_and_lip():
    """The lid's floor, the base's outside from the bed to LID_FLOOR, and its
    lip, a ring from WALL + FIT to 2.0 further in, up to z 4.5: (floor, lip)."""
    outer = ell_loft([0.0, 2.05, 4.0], 0.0) & Box(200, 200, P.LID_FLOOR).moved(Pos(0, 0, P.LID_FLOOR / 2))
    lip_z1 = 4.5
    lip = ell_loft([P.LID_FLOOR, lip_z1], WALL + P.FIT) - ell_loft([P.LID_FLOOR - 1, lip_z1 + 1], WALL + P.FIT + 2.0)
    return outer, lip


def lid(whole=True):
    """The base's lid; not whole, without its ballast pockets and the feet's
    recesses (Test prints 10's D, stage 21: cut short, a recess's roof hung
    out over the bed). Built once per change to what it is made from, then read
    from out/cache (scb-0m9s: every check that took lid() rebuilt it, 15 s each)."""
    shell = cached("lid", lid_whole_shell) if whole else cached("lid_part", lid_part_shell)
    return [named(shell, "Lid with PCB bosses", "white")]


def lid_whole_shell():
    return lid_shell(True)


def lid_part_shell():
    return lid_shell(False)


def lid_shell(whole):
    outer, lip = lid_floor_and_lip()
    plate_ = outer + lip
    bosses = None
    for n, (hx, hy) in P.PCB_HOLES.items():
        x, y = pcb_xy(hx, hy)
        plate_ += boss(x, y)
        b = Cylinder(P.BOSS_D / 2, 10).moved(Pos(x, y, 5))
        bosses = b if bosses is None else bosses + b
    # the ballast pockets' walls (stage 18, scb-apk), cut off the pins' fields below
    if whole:
        fill, raised = ballast_solids()
        v0 = plate_.volume
        plate_ += raised
        if plate_.volume < v0:              # a fuse that fails leaves a fragment (stage 18: 22 mm3 of lid)
            sys.exit(f"lid: the ballast pockets' walls did not fuse ({v0:.0f} to {plate_.volume:.0f} mm3)")
    # stage 6: the board sits 1.15 lower (rocker option R1), so the floor is
    # let down LID_RELIEF under each connector's pins, and the bosses' 45
    # degree feet cut back where pins come near (J1's legs, 4.8 from H4)
    for f in P.PCB_PIN_FIELDS.values():
        plate_ -= pin_field(f, P.LID_RELIEF_MARGIN, P.LID_FLOOR - P.LID_RELIEF, P.LID_RELIEF + 1.6) - bosses
    # stage 22 (scb-21j): and between two reliefs that come within two lines of each other,
    # which left a ridge of floor under two lines (whole only: Test prints 10's D stays as it is)
    for g in pin_gaps() if whole else ():
        plate_ -= extrude(Plane.XY.offset(P.LID_FLOOR - P.LID_RELIEF) * g, P.LID_RELIEF + 1.6) - bosses
    if whole:
        plate_ -= fill                      # the pockets, open upwards (they print so)
    # the board's fixing (stage 21, scb-aeh): a peg on each boss, in a groove for its root's
    # round, and four hooks over its edge in their slots (until then a screw into an insert)
    pg, grooves = pegs()
    plate_ = plate_ - grooves + pg
    arms_b, slots_b = board_hooks()
    plate_ = plate_ - slots_b + arms_b
    # the feet's recesses (scb-wza)
    for ang in P.FOOT_ANGLES if whole else ():
        x, y = foot_xy(ang)
        plate_ -= Cylinder(P.FOOT[0] / 2 + 0.2, P.FOOT_RECESS + 1).moved(Pos(x, y, (P.FOOT_RECESS - 1) / 2))
    # the snaps (stage 19, scb-yx3): the lip and the floor cut away round each
    # arm, the arms put in standing on the bed, and the pry notch at the back
    slots, rooms = base_snap_rooms()
    plate_ -= slots + rooms
    plate_ += base_lid_arms()
    plate_ -= base_pry_notch()
    if whole:                               # stage 23 (scb-6cl): B's, on the ballast's rim
        plate_ = cut_arrows(plate_, "lid")
    return plate_


# ---------------------------------------------------------------- the base's lid snaps (stage 19)
def base_snap_heights():
    """The base's lid's snaps' heights (stage 19, scb-yx3): (z_g, h0, z_lead).
    Each catch's face rises from the base's foot to z_g, then its top goes 45
    degrees back into the wall; each hook's back face starts at h0 on the
    arm's outer face, HOOK_FIT + HOOK_PRELOAD under z_g, so with the arm
    bent the preload it lies on the catch's top (17c's y_g); its lead-in
    meets the arm again at z_lead."""
    z_g = P.LID_FLOOR + P.BASE_CATCH[2]
    h0 = z_g - P.HOOK_FIT - P.HOOK_PRELOAD
    return z_g, h0, hook_profile(0.0, h0)[-1][1]


def wall_r(z, phi):
    """The base wall's inside at height z and polar angle phi (radians)."""
    a, b = ell_ab(z)
    return ell_r((a - WALL, b - WALL), phi)


def catch_r(phi):
    """A catch's face at polar angle phi (radians): BASE_CATCH[1] inside the
    wall's inside at the hook's top, where the wall leans in most over the
    hook. The arm's outer face is HOOK_FIT inside it."""
    return wall_r(base_snap_heights()[2], phi) - P.BASE_CATCH[1]


def base_snap_at():
    """Each snap (stage 19): (degrees, turn, then radians: its hook's middle,
    the arm's tip, its root, its post's far end, the slot's end SNAP_END past
    the tip), from BASE_SNAP_ANGLES and BASE_SNAP_TURN, along the arm's outer
    face. The one hook (stage 21): HOOK_W flush with the tip, HOOK_ARM from
    the root."""
    out = []
    for ang, sd in zip(P.BASE_SNAP_ANGLES, P.BASE_SNAP_TURN):
        ph = math.radians(ang)
        r = catch_r(ph) - P.HOOK_FIT
        tip = ph + sd * P.HOOK_W / 2 / r
        root = tip - sd * P.HOOK_ARM / r
        out.append((ang, sd, ph, tip, root, root - sd * P.HOOK_POST / r, tip + sd * P.SNAP_END / r))
    return out


def arc_face(t0, t1, r_in, r_out):
    """A face between radii r_in(phi) and r_out(phi) (functions or numbers),
    polar angles t0 to t1 (radians), sampled about every 0.5 mm."""
    lo, hi = min(t0, t1), max(t0, t1)
    n = max(4, int((hi - lo) * 100) + 1)
    ri = r_in if callable(r_in) else (lambda t: r_in)
    ro = r_out if callable(r_out) else (lambda t: r_out)
    ts = [lo + (hi - lo) * i / n for i in range(n + 1)]
    pts = [(ro(t) * math.cos(t), ro(t) * math.sin(t)) for t in ts] + \
          [(ri(t) * math.cos(t), ri(t) * math.sin(t)) for t in reversed(ts)]
    return make_face(Polyline(*pts, close=True))


def arc_band(t0, t1, r_in, r_out, z0, z1):
    """arc_face() from z0 to z1."""
    return extrude(Plane.XY.offset(z0) * arc_face(t0, t1, r_in, r_out), z1 - z0)


def arm_out(t):
    """A base lid's arm's outer face at polar angle t: HOOK_FIT inside its catch's."""
    return catch_r(t) - P.HOOK_FIT


def arm_back(t):
    """The room behind an arm, HOOK_ROOM inside it: where the slot and the lip's gap start."""
    return arm_out(t) - P.HOOK_T - P.HOOK_ROOM


def base_hook(ph):
    """The one hook on the arm at polar angle ph (radians), HOOK_W wide."""
    h0 = base_snap_heights()[1]
    prof = hook_profile(arm_out(ph), h0)
    hk = extrude(make_face(Polyline(*[(r, 0, z) for r, z in prof], close=True)), amount=P.HOOK_W / 2, both=True,
                 dir=(0, 1, 0))
    return hk.moved(Rot(0, 0, math.degrees(ph)))


def base_lid_hooks():
    """The base's lid's four hooks alone (stage 19)."""
    out = None
    for snap in base_snap_at():
        hk = base_hook(snap[2])
        out = hk if out is None else out + hk
    return out


def peg(x, y, d):
    """A peg d across on the boss at (x, y) (stage 21, scb-aeh), from the
    boss's top up through the board's hole to PEG_TIP over the board, its
    tip a PEG_CHAMFER 45 degree chamfer, its root a PEG_FILLET round in a
    groove as wide and deep let into the boss's top, so the board sits flat
    on the boss. It prints standing. Returns (peg, groove)."""
    from build123d import Torus
    r, f, c = d / 2, P.PEG_FILLET, P.PEG_CHAMFER
    z0, z1 = BOARD_Z - f, BOARD_TOP + P.PEG_TIP
    g = Cylinder(r + f, f + 0.01).moved(Pos(x, y, BOARD_Z - f / 2 + 0.005))
    pg = Cylinder(r, z1 - c - z0).moved(Pos(x, y, z0 + (z1 - c - z0) / 2))
    pg += Cone(r, r - c, c).moved(Pos(x, y, z1 - c / 2))
    pg += Cylinder(r + f, f).moved(Pos(x, y, z0 + f / 2)) - Torus(r + f, f).moved(Pos(x, y, BOARD_Z))
    return pg, g


def pegs():
    """The board's pegs (stage 21, scb-aeh): peg() on each boss, PEG_D
    across. Returns (pegs, grooves)."""
    pegs_ = grooves = None
    for hx, hy in P.PCB_HOLES.values():
        pg, g = peg(*pcb_xy(hx, hy), P.PEG_D)
        pegs_ = pg if pegs_ is None else pegs_ + pg
        grooves = g if grooves is None else grooves + g
    return pegs_, grooves


def boss(x, y):
    """A board boss on the lid's floor at (x, y): BOSS_D across, BOSS_H tall,
    on a 45 degree foot 1.5 out."""
    b = Cylinder(P.BOSS_D / 2, P.BOSS_H).moved(Pos(x, y, P.LID_FLOOR + P.BOSS_H / 2))
    return b + Cone(P.BOSS_D / 2 + 1.5, P.BOSS_D / 2, 1.5).moved(Pos(x, y, P.LID_FLOOR + 0.75))


def board_hook_at():
    """The board's hooks (stage 21, scb-aeh), from BOARD_HOOKS, in the board's
    frame (its centre at the origin): for each, (kind, (the arm's inner face,
    out from the centre or the flat's y), and the arm's span along the edge:
    (its tip, root, post's far end, the slot's end), radians on the round
    edge or x on the flat; the hook's middle; its turn)."""
    out = []
    for kind, at, sd in P.BOARD_HOOKS:
        if kind == "arc":
            a_in = P.PCB_R + P.HOOK_FIT
            u = 1.0 / a_in
            ph = math.radians(at)
        else:
            a_in = P.PCB_FLAT + P.HOOK_FIT
            u = 1.0
            ph = at
        tip = ph + sd * P.HOOK_W / 2 * u
        root = tip - sd * P.HOOK_ARM * u
        out.append((kind, a_in, (tip, root, root - sd * P.HOOK_POST * u, tip + sd * P.SNAP_END * u), ph, sd))
    return out


def board_hook_band(kind, t0, t1, r0, r1, z0, z1):
    """A band of the board's edge (stage 21), board frame then moved to the
    world: between t0 and t1 along the edge (radians round it, or x along
    the flat) and r0 to r1 out (from its centre, or y)."""
    if kind == "arc":
        s = arc_band(t0, t1, r0, r1, z0, z1)
    else:
        lo, hi = min(t0, t1), max(t0, t1)
        s = Box(hi - lo, r1 - r0, z1 - z0).moved(Pos((lo + hi) / 2, (r0 + r1) / 2, (z0 + z1) / 2))
    return s.moved(Pos(*pcb_xy(0, 0), 0))


def board_hook(kind, a_in, ph):
    """The one hook on a board hook's arm, HOOK_W wide round ph, over the
    board's edge: its back face, 45 degrees from the push, an underside as
    the lid prints, leaves the arm HOOK_FIT + HOOK_PRELOAD under the board's
    top, so with the arm bent the preload it lies on the board's top edge
    and holds it down. World frame."""
    y0 = BOARD_TOP - P.HOOK_FIT - P.HOOK_PRELOAD
    prof = [(a_in - o, z) for o, z in hook_profile(0.0, y0)]
    w = P.HOOK_W
    if kind == "arc":
        hk = extrude(make_face(Polyline(*[(r, 0, z) for r, z in prof], close=True)), amount=w / 2, both=True,
                     dir=(0, 1, 0)).moved(Rot(0, 0, math.degrees(ph)))
    else:
        hk = extrude(make_face(Polyline(*[(ph - w / 2, y, z) for y, z in prof], close=True)), amount=w,
                     dir=(1, 0, 0))
    return hk.moved(Pos(*pcb_xy(0, 0), 0))


def board_hooks(hooks=True):
    """The lid's four hooks over the board's edge (stage 21, scb-aeh): each
    arm HOOK_T thick, HOOK_FIT outside the board's edge, HOOK_ARM from its
    root to its tip, standing on the bed to BOARD_HOOK_TOP in a slot through
    the floor, from BASE_SNAP_OUT under the board's edge to HOOK_ROOM behind
    the arm, and on HOOK_POST past its root on the floor. World frame.
    Returns (arms with their hooks, slots)."""
    arms = slots = None
    for kind, a_in, (tip, root, post, end), ph, sd in board_hook_at():
        a_out = a_in + P.HOOK_T
        arm = board_hook_band(kind, post, tip, a_in, a_out, 0.0, P.BOARD_HOOK_TOP)
        if hooks:
            arm += board_hook(kind, a_in, ph)
        sl = board_hook_band(kind, root, end, a_in - P.BASE_SNAP_OUT, a_out + P.HOOK_ROOM, -1.0,
                             P.LID_FLOOR + 0.01)
        arms = arm if arms is None else arms + arm
        slots = sl if slots is None else slots + sl
    return arms, slots


def board_hook_rooms():
    """Each board hook's arm, post, slot and the room behind it, from the bed
    up to BOARD_HOOK_TOP: what the ballast pockets keep clear of (stage 21)."""
    out = None
    for kind, a_in, (tip, root, post, end), ph, sd in board_hook_at():
        r = board_hook_band(kind, post, end, a_in - P.BASE_SNAP_OUT, a_in + P.HOOK_T + P.HOOK_ROOM, 0.0,
                            P.BOARD_HOOK_TOP)
        out = r if out is None else out + r
    return out


def base_lid_arms(hooks=True):
    """The base's lid's four snap arms (stage 19, scb-yx3; stage 21 the one
    hook's): each a piece of the lid's lip, HOOK_T thick, HOOK_FIT inside its
    catch's face, HOOK_ARM from its root to its tip; it stands on the bed in
    its slot through the floor, up to BASE_SNAP_TOP, and goes on HOOK_POST
    past its root as its post, on the floor and against the lip's end; the
    hook at its tip."""
    out = None
    for ang, sd, ph, tip, root, post, end in base_snap_at():
        s = arc_band(post, tip, lambda t: arm_out(t) - P.HOOK_T, arm_out, 0.0, P.BASE_SNAP_TOP)
        if hooks:
            s += base_hook(ph)
        out = s if out is None else out + s
    return out


def base_snap_rooms():
    """(slots, rooms): what is cut from the lid round each arm (stage 19). The
    slot through the floor, from HOOK_ROOM inside the arm to BASE_SNAP_OUT
    outside it, from its root to SNAP_END past its tip, so the arm stands on
    the bed free but at its root; and the lip over the same span, from the
    room behind the arm outwards, where the catch comes down past the arm."""
    slots = rooms = None
    for ang, sd, ph, tip, root, post, end in base_snap_at():
        s = arc_band(root, end, arm_back, lambda t: arm_out(t) + P.BASE_SNAP_OUT, -1.0, P.LID_FLOOR + 0.01)
        r = arc_band(root, end, arm_back, 70.0, P.LID_FLOOR, 10.0)
        slots = s if slots is None else slots + s
        rooms = r if rooms is None else rooms + r
    return slots, rooms


def base_catches():
    """The base's four catches (stage 19, scb-yx3), 17c's ribs' lips: each
    BASE_CATCH[0] wide round its hook, a block on the wall's inside from the
    base's foot (on the bed), its face at catch_r() straight up to z_g, then
    its top 45 degrees back into the wall. Kept 1.0 inside the base's outside."""
    z0 = P.LID_FLOOR
    z_g = base_snap_heights()[0]
    out = None
    for ang, sd, ph, *_ in base_snap_at():
        r = catch_r(ph)
        prof = [(r, z0), (r, z_g), (r + 6, z_g + 6), (r + 6, z0)]
        c = extrude(make_face(Polyline(*[(x, 0, z) for x, z in prof], close=True)), amount=P.BASE_CATCH[0] / 2,
                    both=True, dir=(0, 1, 0)).moved(Rot(0, 0, ang))
        out = c if out is None else out + c
    zs = [z0] + [row[0] for row in P.BASE_ELLIPSES if z0 + 0.5 < row[0] < 12.0] + [12.0]
    return out & ell_loft(zs, 1.0)


def base_pry_notch():
    """The pry notch (stage 19): in the lid's rim at BASE_PRY[2] (the back),
    BASE_PRY[0] wide and [1] deep, from 0.1 inside the base wall's inside
    (the lip's outside at its foot, which it leaves whole) out through the
    rim, under the base's foot: a coin in it levers the lid down off it."""
    w, d, ang = P.BASE_PRY
    r_in = wall_r(P.LID_FLOOR, math.radians(ang)) - 0.1
    return Box(20, w, d + 1).moved(Pos(r_in + 10, 0, P.LID_FLOOR - d + (d + 1) / 2)).moved(Rot(0, 0, ang))


_BALLAST = {}


def ballast_top():
    """The pockets' rim and the epoxy's level: BALLAST_BOARD_CLEAR under the board."""
    return BOARD_Z - P.BALLAST_BOARD_CLEAR


def antenna_box():
    """The ESP32-S3-MINI-1's antenna: the last ANTENNA_L of U5 at its +y end
    (over the board's flat), world (x0, y0, x1, y1)."""
    x0, y0, _, x1, y1, _ = pcb_box("U5")
    return x0, y1 - P.ANTENNA_L, x1, y1


def pin_face(f, grow):
    """A connector's pins under the board (PCB_PIN_FIELDS) in plan, as the
    rounded box round its pads, grown by grow (pin_field's outline)."""
    x0, y0, x1, y1, r = f
    r += grow
    (x0, y0), (x1, y1) = pcb_xy(x0, y0), pcb_xy(x1, y1)
    s = Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(x1 - x0 + 2 * r, y1 - y0 + 0.001) if y1 > y0 else None
    if x1 > x0:
        q = Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(x1 - x0, y1 - y0 + 2 * r)
        s = q if s is None else s + q
    for x in {x0, x1}:
        for y in {y0, y1}:
            c = Pos(x, y) * Circle(r)
            s = c if s is None else s + c
    return s


def closing_gaps(shapes):
    """Where two of shapes (faces in plan) come within a little over THIN
    of each other (stage 22, scb-21j): the pieces a closing by a disc that
    wide adds between them, each a face. Whatever is left between them is
    narrower than two lines, so it goes too."""
    from build123d import Kind, offset
    sys.path.insert(0, str(HERE))
    from slicecheck import THIN
    d = THIN / 2 + 0.05
    grown = [f_ for s_ in shapes for f_ in offset(s_, d, kind=Kind.ARC).faces()]
    merged, kept = grown[0], shapes[0]
    for f_ in grown[1:]:
        merged = merged + f_                       # those that now overlap shrink back as one
    for s_ in shapes[1:]:
        kept = kept + s_
    gaps = offset(merged.clean(), -d, kind=Kind.ARC) - kept
    return [f_ for f_ in gaps.faces() if f_.area > 0.05]     # the closing's own rounding aside


def pin_gaps():
    """closing_gaps of the pins' reliefs under the board (stage 22, scb-21j:
    between J11's and J12's, and J1's and J12's, a ridge of the lid's floor
    0.6 wide and LID_RELIEF tall was left)."""
    if "pin_gaps" not in _BALLAST:
        _BALLAST["pin_gaps"] = closing_gaps([pin_face(f, P.LID_RELIEF_MARGIN) for f in P.PCB_PIN_FIELDS.values()])
    return _BALLAST["pin_gaps"]


def ballast_faces():
    """The lid's ballast pockets in plan (stage 18, scb-apk), as (void, wall):
    void, where the filler goes, is everything inside the lid's lip (at the
    pockets' rim, BALLAST_WALL in) that keeps BALLAST_WALL from the board's
    pins (and their LID_RELIEF_MARGIN), the lid's bosses, the base's corbels
    (FIT past them), the snaps (stage 19: their arms, posts and rooms), and ANTENNA_KEEPOUT from the antenna;
    wall is the rest of the region, raised to the rim but where the lid must
    stay down (the pins, the corbels, the snaps). Under the board and round
    it."""
    if "faces" in _BALLAST:
        return _BALLAST["faces"]
    from build123d import offset
    top = ballast_top()
    a, b = ell_ab(top)
    lip = WALL + 2 * P.FIT + 2.0                    # the lid's lip's inside (lid_lip_room)
    region = oval(a - lip, b - lip)
    w = P.BALLAST_WALL
    keep_void, keep_wall = [], []

    for f in P.PCB_PIN_FIELDS.values():
        keep_void.append(pin_face(f, P.LID_RELIEF_MARGIN + w))
        keep_wall.append(pin_face(f, P.LID_RELIEF_MARGIN))
    boss_r = P.BOSS_D / 2 + 1.5 + 0.3                # past the boss's 45 degree foot (on its edge, the fuse fails)
    bosses = None
    for hx, hy in P.PCB_HOLES.values():
        c = Pos(*pcb_xy(hx, hy)) * Circle(boss_r)
        bosses = c if bosses is None else bosses + c
        keep_void.append(Pos(*pcb_xy(hx, hy)) * Circle(boss_r + 0.01))
    for ang in CORBEL_ANGLES:                       # the corbels' pillars come down to the lid
        r_in, r_p, c = corbel_rs(ang)
        r0 = max(r_in, r_p) - P.FIT
        rect = Rot(0, 0, ang) * Pos((r0 + 70) / 2, 0) * Rectangle(70 - r0, P.CORBEL_W + 2 * P.FIT)
        keep_void.append(offset(rect, w))
        keep_wall.append(rect)
    for ang, sd, ph, tip, root, post, end in base_snap_at():     # stage 19: each snap's arm, post and room
        room = arc_face(post, end, arm_back, 70.0)
        keep_void.append(offset(room, w))
        keep_wall.append(room)
    for face_ in board_hook_rooms().faces().filter_by(Axis.Z):      # stage 21: the board's hooks
        if face_.center().Z < 0.01:
            room = face_
            keep_void.append(offset(room, w))
            keep_wall.append(room)
    x0, y0, x1, y1 = antenna_box()
    keep_void.append(offset(Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(x1 - x0, y1 - y0), P.ANTENNA_KEEPOUT))
    void = offset(region, -w)
    for k in keep_void:
        void = void - k
    # the walls: all the rest of the region, but where the lid must stay
    # down (an offset of void, with its holes, came out wrong: walls missing
    # round J7's, J8's and J9's pins)
    wall = region
    for k in keep_wall:
        wall = wall - k
    # stage 22 (scb-21j): where two of those come within two lines of each other they left a
    # sliver of wall between them, under two lines (0.57 between J11's and J12's pins, 0.60
    # between J1's and J12's, the thin-wall scan): the wall there is two lines or none
    for g in closing_gaps(keep_wall):
        wall = wall - g
    wall = wall.fix()                       # its cuts can leave an invalid face, which no fuse takes
    if not (void.is_valid and wall.is_valid):
        sys.exit("ballast: the pockets' outline is not a valid face")
    _BALLAST["faces"] = (void, wall)
    return void, wall


def ballast_solids():
    """(fill, raised): the shot and epoxy in the pockets, from BALLAST_FLOOR
    over the bed to ballast_top(), the floor kept over each foot's recess;
    and the pockets' walls, up from the lid's floor to the same rim."""
    if "solids" in _BALLAST:
        return _BALLAST["solids"]
    void, wall = ballast_faces()
    top = ballast_top()
    fill = extrude(Plane.XY.offset(P.BALLAST_FLOOR) * void, top - P.BALLAST_FLOOR)
    for ang in P.FOOT_ANGLES:
        x, y = foot_xy(ang)
        fill -= Cylinder(P.FOOT[0] / 2 + 0.2 + P.BALLAST_FLOOR, P.FOOT_RECESS + P.BALLAST_FLOOR).moved(
            Pos(x, y, (P.FOOT_RECESS + P.BALLAST_FLOOR) / 2))
    raised = extrude(Plane.XY.offset(P.LID_FLOOR - 0.01) * wall, top - P.LID_FLOOR + 0.01)
    _BALLAST["solids"] = (fill, raised)
    return fill, raised


def ballast():
    fill = ballast_solids()[0]
    v = fill.volume / 1000.0
    g = ", ".join(f"{v * d:.0f} g of {k}" for k, d in P.BALLAST_FILLS.items())
    return [named(fill, f"Ballast filler in the lid ({v:.1f} cm3: {g})", "ballast")]


def lid_hardware():
    """The feet, for the viewer and the checks: each bumper in its recess
    (stage 19: the six magnets went, scb-yx3), a dome FOOT[0] across at its
    flat base, stuck to the recess's floor, and FOOT[1] tall (stage 22, the
    ordered bumpers' listing; until then a cylinder)."""
    from build123d import Sphere
    feet = None
    fd, fh = P.FOOT
    R = ((fd / 2) ** 2 + fh * fh) / (2 * fh)       # the dome's sphere
    for ang in P.FOOT_ANGLES:
        x, y = foot_xy(ang)
        f = Sphere(R).moved(Pos(x, y, P.FOOT_RECESS - fh + R)) & \
            Box(fd + 2, fd + 2, fh).moved(Pos(x, y, P.FOOT_RECESS - fh / 2))
        feet = f if feet is None else feet + f
    return [named(feet, f"Feet ({len(P.FOOT_ANGLES)} clear domed bumpers, {fd:g} x {fh:g})", "comp")]


def foot_xy(ang):
    t = math.radians(ang)
    r = ell_r(ell_ab(0.0), t) - P.FOOT_RIM - P.FOOT[0] / 2 - 0.2
    return r * math.cos(t), r * math.sin(t)


def LID_FLOOR_PLAIN_GAP():
    return BOARD_Z - P.PCB_UNDER_MAX - P.LID_FLOOR


# ---------------------------------------------------------------- checks
def vol(s):
    return s.volume if s is not None else 0.0


def screwdriver_paths(r=None):
    """Each printer screw's screwdriver: a shaft r round (SCREWDRIVER_CHECK
    across unless given) on the screw's axis, from 60 behind the head's back
    face to the screw's head; and the screw's own way in, its head's round
    from outside to where it sits. Stage 17c: in through the open back, the
    lid off. [(driver, screw's way)], head frame."""
    (cx, cy, cz), (w, d, h) = head_box()
    y_out = cy - d / 2
    r = P.SCREWDRIVER_CHECK / 2 if r is None else r
    y_h = cy + d / 2 - P.PRN_BODY_L + P.PRN_SCREW_HEAD_Y
    hd = P.PRN_SCREW[1]
    out = []
    for x, z in screw_axes()[0]:
        drv = Cylinder(r, y_h - (y_out - 60)).moved(Rot(90, 0, 0)).moved(Pos(x, (y_h + y_out - 60) / 2, z))
        way = Cylinder(hd / 2, y_h - (y_out - 1)).moved(Rot(90, 0, 0)).moved(Pos(x, (y_h + y_out - 1) / 2, z))
        out.append((drv, way))
    return out


def screwdriver_look(k):
    """The screwdriver for the pictures: a PH1's shaft SCREWDRIVER[1] long
    from printer screw k's head, its handle behind (stage 17c: through the
    open back, the lid off). Head frame."""
    (cx, cy, cz), (w, d, h) = head_box()
    y_h = cy + d / 2 - P.PRN_BODY_L + P.PRN_SCREW_HEAD_Y
    x, z = screw_axes()[0][k]
    sd, sl = P.SCREWDRIVER
    shaft = Cylinder(sd / 2, sl).moved(Rot(90, 0, 0)).moved(Pos(x, y_h - sl / 2, z))
    handle = Cylinder(14.0, 90.0).moved(Rot(90, 0, 0)).moved(Pos(x, y_h - sl - 45.0, z))
    return shaft + handle


def rocker_at():
    """The rocker's middle on its panel's outside, the pod's underside (stage
    22, scb-s0v: under the head's floor, in front of the stem, its long side
    across; stages 17b to 21 it was on the back face, then in the lid):
    (x, y, z), head frame."""
    x, y = P.ROCKER_FLOOR_AT
    return x, y, HEAD_Z0 - P.ROCKER_POD


def rocker_pod():
    """The pod under the head's floor (stage 22, scb-s0v): ROCKER_POD_WALL
    round the rocker's opening and its clip room, its underside the panel
    and the bezel's pad, ROCKER_POD under the floor's outside. The body
    prints front down (+y down), so the pod's front face rises 45 degrees
    from its underside's front edge into the floor and the front's round;
    its back and sides stand straight up as it prints. Head frame, nothing
    of it inside the head."""
    x, y, z = rocker_at()
    (bw, bh), (fw, fh), _ = rocker_dims()
    c, t = P.ROCKER_CLIP_ROOM, P.ROCKER_POD_WALL
    hx_ = (bw + fw) / 2 + c + t
    y0, y1 = y - ((bh + fh) / 2 + c + t), y + (bh + fh) / 2 + c + t
    zt = HEAD_Z0 + P.HEAD_WALL
    prof = [(0, y0, zt), (0, y0, z), (0, y1, z), (0, y1 + zt - z, zt)]
    pod = extrude(make_face(Polyline(*prof, close=True)), amount=hx_, both=True, dir=(1, 0, 0)).moved(Pos(x, 0, 0))
    return pod - head_inner()


def head_rocker_cuts():
    """The rocker's opening through the pod's underside, square to it: the
    body plus ROCKER_FIT, through ROCKER_PANEL, the fit tested on Test prints
    3 (there too the 8.3 ran up the wall as it printed, its end a bridge
    across the 13.0); over it the clip room, ROCKER_CLIP_ROOM past the
    opening each side, on up through the floor into the head. As the body
    prints front down, the clip room's back end is a flat ceiling held at
    both sides, a bridge of 16.1 x 5.0. Head frame."""
    x, y, z = rocker_at()
    t = P.ROCKER_PANEL
    (bw, bh), (fw, fh), _ = rocker_dims()
    c = P.ROCKER_CLIP_ROOM
    hole = Box(bw + fw, bh + fh, t + 2).moved(Pos(x, y, z + t / 2))
    top = HEAD_Z0 + P.HEAD_WALL + 1.0
    room = Box(bw + fw + 2 * c, bh + fh + 2 * c, top - z - t).moved(Pos(x, y, (z + t + top) / 2))
    return hole + room


def head_rocker():
    """The rocker in place (stage 22): its body up through the panel and
    ROCKER_DEPTH over it, tabs and all, and its bezel and paddle
    ROCKER_BEZEL_T under the pad. (body, bezel), head frame."""
    x, y, z = rocker_at()
    (bw, bh), _, (zw, zh) = rocker_dims()
    deep = P.ROCKER_PANEL + P.ROCKER_DEPTH
    body = Box(bw, bh, deep).moved(Pos(x, y, z + deep / 2))
    bezel = Box(zw, zh, P.ROCKER_BEZEL_T).moved(Pos(x, y, z - P.ROCKER_BEZEL_T / 2))
    return body, bezel


def rocker_dims():
    """The rocker's sizes across x and along y in the head frame (stage 25b:
    turned 90 degrees, ROCKER_TURNED, its long side along y): (body, fit,
    bezel), each (x, y)."""
    out = []
    for v in (P.ROCKER_BODY, P.ROCKER_FIT, P.ROCKER_BEZEL):
        out.append((v[1], v[0]) if P.ROCKER_TURNED else tuple(v))
    return out


def rocker_handover():
    """Where the rocker's wires (J2's two) leave the stem: their middle at the
    top spigot's face (LEAD_AT["rocker"]). Head frame (x, y, z)."""
    x, y = LEAD_AT["rocker"]
    return x, y, HEAD_Z0 + P.STEM_SPIGOT_L


def rocker_lead_path():
    """J2's two leads in the head, then the rocker's short wires on from the
    plug, as one path (stage 25b, scb-4zi): from the bore up to the band
    under the printer, back in its right lane to LEAD_BACK_Y, up to
    ROCKER_LEAD_UP (over the lid's lower rib, behind the strip), right to
    the plug's x, down and forward into the plug's back end, through the
    plug (ROCKER_PLUG, lying along y) and on to the rocker's tabs at its
    back end. Every bend WIRE_BEND_MIN. Head frame."""
    hx, hy = LEAD_AT["rocker"]
    px, py, pz = P.ROCKER_PLUG
    zb, zu, zw = HEAD_Z0 + P.LED_UNDER_Z, HEAD_Z0 + P.ROCKER_LEAD_UP, HEAD_Z0 + pz
    x, y, z = rocker_at()
    (bw, bh), _, _ = rocker_dims()
    ye = y - bh / 2 - bundle_d(2) / 2 - 0.1
    yb = P.LEAD_BACK_Y
    return [(hx, hy, HEAD_Z0 + 1), (hx, hy, zb), (hx, yb, zb), (hx, yb, zu), (px, yb, zu), (px, yb, zw), (px, ye, zw)]


def rocker_lead_lengths():
    """(J2's leads from the bore to the plug's back end, the rocker's short
    wires from the plug's front end to its tabs), along rocker_lead_path()."""
    pts = rocker_lead_path()
    px, py, pz = P.ROCKER_PLUG
    zw = HEAD_Z0 + pz
    r = P.WIRE_BEND_MIN
    up = FilletPolyline(*pts[:-1], (px, py, zw), radius=r).length
    on = pts[-1][1] - (py + P.XH_PLUG_L)
    return up, on


def rocker_plug():
    """The rocker's XH-2 plug, mated (stage 22): J2's leads' housing on the
    rocker's header, XH2_HOUSING across and tall by XH_PLUG_L along the
    wires, lying along y under the printer on the leads' path, from
    ROCKER_PLUG's back end. Head frame."""
    px, py, pz = P.ROCKER_PLUG
    w_, d_ = P.XH2_HOUSING
    return Box(w_, P.XH_PLUG_L, d_).moved(Pos(px, py + P.XH_PLUG_L / 2, HEAD_Z0 + pz))


def rocker_leads_local():
    """The leads and wires as one round bundle along rocker_lead_path():
    (the solid, the path's length). Head frame."""
    pts = rocker_lead_path()
    path = FilletPolyline(*pts, radius=P.WIRE_BEND_MIN)
    s = sweep(Plane(origin=pts[0], z_dir=(0, 0, 1)) * Circle(bundle_d(2) / 2), path=path)
    return s, path.length


def head_rocker_parts():
    """The rocker, its leads and its plug, named, in place (TILT)."""
    body, bezel = head_rocker()
    return [named((body + bezel).moved(TILT), "Power rocker (under the head, on J2)", "stab"),
            named(rocker_leads_local()[0].moved(TILT), "Rocker leads (to J2)", "comp"),
            named(rocker_plug().moved(TILT), "Rocker's XH-2 plug, mated (under the printer)", "plate")]


def rocker_light():
    """Does the rocker shade the head's LED band? Rays from the strip's LEDs
    round its loop (they face the wall, outwards), every 10 degrees within
    LED_BEAM of the way each faces, to the head's outside: how many meet the
    rocker's body or bezel. (rays, blocked), head frame."""
    import numpy as np
    (cx, cy, cz), (w, d, h) = head_box()
    t = P.HEAD_WALL
    i = 0.05                                       # the LEDs' face, off the inside
    hw, hh, rr = w / 2 - t - i, h / 2 - t - i, P.HEAD_R - t - i
    body, bezel = head_rocker()
    boxes = [(np.array(tuple(b.bounding_box().min)), np.array(tuple(b.bounding_box().max))) for b in (body, bezel)]
    pts = []                                       # (point, facing) round the loop in the plane y = led_y()
    yc = led_y()
    for s in np.linspace(0, 1, 160, endpoint=False):
        a = 2 * math.pi * s
        dx, dz = math.cos(a), math.sin(a)
        # the rounded rectangle's point in direction a, and its outward normal
        k = min(hw / max(abs(dx), 1e-9), hh / max(abs(dz), 1e-9))
        qx, qz = dx * k, dz * k
        cxr, czr = max(-(hw - rr), min(hw - rr, qx)), max(-(hh - rr), min(hh - rr, qz))
        nx, nz = qx - cxr, qz - czr
        n = math.hypot(nx, nz)
        if n < 1e-9:
            continue
        nx, nz = nx / n, nz / n
        for dy in (-P.LED_STRIP_W / 4, 0.0, P.LED_STRIP_W / 4):
            pts.append((np.array([cx + cxr + nx * rr, yc + dy, cz + czr + nz * rr]), np.array([nx, 0.0, nz])))
    rays = blocked = 0
    beam = math.radians(P.LED_BEAM)
    for p, f in pts:
        side = np.array([f[2], 0.0, -f[0]])
        for a in np.arange(-beam, beam + 1e-9, math.radians(10)):
            for b in np.arange(-beam, beam + 1e-9, math.radians(10)):
                if a * a + b * b > beam * beam + 1e-9:
                    continue
                v = f * math.cos(math.hypot(a, b)) + side * math.sin(a) + np.array([0.0, 1.0, 0.0]) * math.sin(b)
                v /= np.linalg.norm(v)
                rays += 1
                L = 60.0
                for lo, hi in boxes:               # slab test, 0 < t < L
                    with np.errstate(divide="ignore", invalid="ignore"):
                        t1, t2 = (lo - p) / v, (hi - p) / v
                    tmin = np.nanmax(np.where(v != 0, np.minimum(t1, t2), np.where((p >= lo) & (p <= hi), -np.inf, np.inf)))
                    tmax = np.nanmin(np.where(v != 0, np.maximum(t1, t2), np.where((p >= lo) & (p <= hi), np.inf, -np.inf)))
                    if tmax >= max(tmin, 0.0) and tmin < L:
                        blocked += 1
                        break
    return rays, blocked


def rocker_finger():
    """A finger on the rocker's paddle from below, square to it (along the
    head's -z: down and forward by the lean), HAND_FINGER across and 60
    long, its end on the paddle. World."""
    x, y, z = rocker_at()
    fr = P.HAND_FINGER[0] / 2
    zp = z - P.ROCKER_BEZEL_T
    return Cylinder(fr, 60.0).moved(Pos(x, y, zp - 30.0)).moved(TILT)


def rocker_checks(body_h, lid_h):
    """The rocker under the head's floor (stage 22, scb-s0v): its pod, pad,
    panel and opening; going in from below; its gaps to everything in the
    head, and the printer over it; the pod and bezel to the stem; its leads
    and its plug under the printer; a finger on its paddle from below; the
    LED band. The lid carries nothing. Returns (fails, notes)."""
    fails, notes = [], []
    pr = printer_parts()
    rb, bz = head_rocker()
    x, y, z = rocker_at()
    (cx, cy, cz), (w, d, h) = head_box()
    t, T = P.ROCKER_PANEL, P.HEAD_WALL
    (bw, bh), (fw, fh), (zw, zh) = rocker_dims()
    m = P.ROCKER_PAD_MARGIN
    st = stem()[0].moved(TILT.inverse())

    def gap(a, b):
        # (the volume of a & b already catches a part inside the other: -1.0; scb-vg28)
        return -1.0 if vol(a & b) > 0.01 else a.distance_to(b)
    # the pod: its underside ROCKER_POD under the floor's outside, the pad (the bezel and
    # ROCKER_PAD_MARGIN past it) flat on it, the pod clear of the stem
    pod = rocker_pod()
    pbb = pod.bounding_box()
    pad_in = Box(zw + 2 * m, zh + 2 * m, 0.2).moved(Pos(x, y, z + 0.1))
    pad_in -= Box(bw + fw, bh + fh, 1.0).moved(Pos(x, y, z + 0.1))   # round its opening
    flat = vol(pad_in & body_h) / pad_in.volume
    y_flat = cy + d / 2 - P.HEAD_R                                     # where the floor's flat outside ends
    notes.append(f"the rocker (stage 22): under the head's floor at ({x:g}, {y:g}), its long side across, in a "
                 f"pod {pbb.size.X:.1f} wide, {2 * (y - pbb.min.Y):.1f} long and {P.ROCKER_POD:g} deep under the "
                 f"floor's outside, its front face 45 degrees up to the floor; its pad ({zw + 2 * m:g} x "
                 f"{zh + 2 * m:g}) {100 * flat:.0f}% on the pod's underside; the pod's underside runs y "
                 f"{pbb.min.Y:.1f} to {2 * y - pbb.min.Y:.1f}, the floor's flat to y {y_flat:.1f}")
    if flat < 0.999:
        fails.append(f"the rocker's pad is not flat on the pod ({100 * flat:.1f}% on it)")
    # the panel: ROCKER_PANEL round the opening, out to the clips' room, nothing over it there
    rw, rh = bw + fw + 2 * P.ROCKER_CLIP_ROOM, bh + fh + 2 * P.ROCKER_CLIP_ROOM

    def ring(z0, z1):
        return (Box(rw, rh, z1 - z0) - Box(bw + fw, bh + fh, z1 - z0 + 1)).moved(Pos(x, y, (z0 + z1) / 2))
    panel = vol(ring(z, z + t) & body_h) / ring(z, z + t).volume
    over = vol(ring(z + t, HEAD_Z0 + T + 2) & (body_h + lid_h))
    if panel < 0.999 or over > 0.001:
        fails.append(f"the rocker's panel is not {t:g} round its opening ({100 * panel:.0f}% there, {over:.2f} mm3 "
                     f"over it)")
    # going in from below, body first: the body's way through the opening, nothing of the head in it
    way = Box(bw, bh, P.ROCKER_DEPTH + t + 60).moved(Pos(x, y, z + t + P.ROCKER_DEPTH - (P.ROCKER_DEPTH + t + 60) / 2))
    inway = vol(way & body_h)
    notes.append(f"the rocker goes in from below, body first, through its {bw + fw:.1f} x {bh + fh:.1f} opening "
                 f"({fw / 2:.2f} and {fh / 2:.2f} a side, {inway:.3f} mm3 of the head in its way); its clips spring "
                 f"out over the {t:g} panel, the clip room {P.ROCKER_CLIP_ROOM:g} past the opening up into the head")
    if inway > 0.001 or vol(rb & body_h) > 0.001 or vol(bz & body_h) > 0.001:
        fails.append(f"the rocker does not go into its pod from below ({inway:.3f} mm3 in its way)")
    # its gaps to everything in the head; the printer over its tabs
    strip = head_strip_local()
    leads = head_leads_local()
    drivers = [d_ for d_, _ in screwdriver_paths()]
    plug = rocker_plug()
    sleeve = (sleeve_solid() & head_inner()) - socket_side_cut(HEAD_Z0, P.STEM_SPIGOT_L, P.STEM_RELEASE[1])
    guide = hairpin_guide()[0] & head_inner()
    things = [("the printer", printer_solid(pr) - pr["plugs"]), ("its plugs", pr["plugs"]),
              ("the printer's leads", leads), ("the strip", strip), ("its pocket", head_channel() & head_inner()),
              ("the printer screws' screwdriver paths", drivers[0] + drivers[1]),
              ("the socket's sleeve and buttress", sleeve), ("the hairpin's guide", guide),
              ("the lid's ribs", snap_ribs()), ("the lid's arms", lid_arms()), ("its plug", plug)]
    g = [(gap(rb, p_), what) for what, p_ in things]
    top = z + t + P.ROCKER_DEPTH
    under = cz - P.PRN_BODY_WH[1] / 2
    notes.append(f"the rocker's body, its tabs' top {top - HEAD_Z0:.1f} over the floor's outside, {under - top:.1f} "
                 f"under the printer ({under - HEAD_Z0:.1f} over the floor's outside); least gaps: "
                 + ", ".join(f"{what} {v:.1f}" for v, what in sorted(g)[:6]))
    for v, what in g:
        if v < P.ROCKER_CLEAR - 1e-6:
            fails.append(f"the rocker's body comes {v:.2f} from {what} (need {P.ROCKER_CLEAR})")
    gs = [(gap(pod, st), "the pod"), (gap(bz, st), "the bezel")]
    notes.append("the rocker's pod and bezel to the stem: " + ", ".join(f"{what} {v:.1f}" for v, what in gs))
    for v, what in gs:
        if v < 1.0:
            fails.append(f"the rocker: {what} comes {v:.2f} from the stem (need 1.0)")
    # its leads: in nothing but its plug; LEAD_GAP from the printer's leads and the strip
    rl, L = rocker_leads_local()
    wl = [(gap(rl, p_), what) for what, p_ in things if what != "its plug"] + \
         [(gap(rl, body_h), "the head body"), (gap(rl, lid_h), "the lid"), (gap(rl, st), "the stem"),
          (gap(rl, rb), "the rocker's body (where they are soldered on)")]
    up, on = rocker_lead_lengths()
    hx_, hy_, hz_ = rocker_handover()
    hw_ = (TILT * Pos(hx_, hy_, hz_)).position
    px, py, pz = P.ROCKER_PLUG
    notes.append(f"the rocker's leads ({bundle_d(2):.2f} round): J2's two from the top spigot's face (head frame "
                 f"({hx_:.2f}, {hy_:.2f}, {hz_:.1f}), world ({hw_.X:.1f}, {hw_.Y:.1f}, {hw_.Z:.1f})) up to "
                 f"{P.ROCKER_LEAD_UP:g} over the floor behind the printer, left to x {px:g}, down and forward under "
                 f"the printer to the plug, {up:.0f} long; the rocker's two short wires from the plug to its tabs "
                 f"{on:.0f}; {L:.0f} in all, every bend {P.WIRE_BEND_MIN}; least gaps: "
                 + ", ".join(f"{what} {v:.1f}" for v, what in sorted(wl)[:6]))
    for v, what in wl:
        need = LEAD_GAP if what in ("the printer's leads", "the strip") else 0.0
        if v < need - 1e-6 and "rocker's body" not in what:
            fails.append(f"the rocker's leads come {v:.2f} from {what} (need {need:g})")
    # its plug, under the printer: in nothing but the leads, plugged in with the printer out
    rg = [(gap(plug, p_), what) for what, p_ in things if what != "its plug"] + \
         [(gap(plug, body_h), "the head body"), (gap(plug, rb), "the rocker")]
    port = (cy + d / 2) - (py + P.XH_PLUG_L)
    notes.append(f"the rocker's XH-2 plug, mated ({P.XH2_HOUSING[0]:g} x {P.XH2_HOUSING[1]:g} x {P.XH_PLUG_L:g}), "
                 f"lies along y under the printer at x {px:g}, y {py:g} to {py + P.XH_PLUG_L:g}, {pz:g} over the "
                 f"floor, its front end {port:.0f} in from the head's front face: plugged in through the "
                 f"printer's port before the printer goes in; least gaps: "
                 + ", ".join(f"{what} {v:.1f}" for v, what in sorted(rg)[:5]))
    for v, what in rg:
        if v < 0.3:
            fails.append(f"the rocker's plug comes {v:.2f} from {what} (need 0.3)")
    # a finger on the paddle, from below
    fg = rocker_finger()
    lift = P.FOOT[1] - P.FOOT_RECESS
    world = [("the head body", body_h.moved(TILT)), ("the stem", st.moved(TILT)), ("the base", base()[0]),
             ("the switch plate", plate()[0])] + [(f"cap {k + 1}", c_) for k, c_ in enumerate(caps())]
    fgs = sorted((gap(fg, s_), what) for what, s_ in world)
    pw_ = (TILT * Pos(x, y, z - P.ROCKER_BEZEL_T)).position
    below = [s_ for what, s_ in world[2:]]
    col = Box(1.0, 1.0, pw_.Z).moved(Pos(pw_.X, pw_.Y, pw_.Z / 2))
    tops = [(col & s_).bounding_box().max.Z for s_ in below if vol(col & s_) > 0.001]
    clear = pw_.Z - max(tops) if tops else pw_.Z
    notes.append(f"a {P.HAND_FINGER[0]:g} finger reaches the paddle from below, square to it, 60 long: least gaps "
                 + ", ".join(f"{what} {v:.1f}" for v, what in fgs[:3]) + f"; the paddle is {pw_.Z + lift:.0f} above "
                 f"the table, {clear:.0f} clear straight down to the keys and the base")
    if fgs[0][0] < 0:
        fails.append(f"a finger cannot reach the rocker's paddle from below: it meets {fgs[0][1]}")
    # the LED band
    n, blocked = rocker_light()
    notes.append(f"the LED band: of {n} rays from the strip's LEDs (within {P.LED_BEAM:g} degrees of the wall they "
                 f"face), {blocked} meet the rocker; it is {gap(rb + bz, strip):.1f} from the strip (up to {P.ROCKER_SHADE_MAX:.2%} accepted)")
    if blocked > P.ROCKER_SHADE_MAX * n:
        fails.append(f"the rocker shades the LED band: {blocked} of {n} rays, more than ROCKER_SHADE_MAX "
                     f"{P.ROCKER_SHADE_MAX:.2%}")
    return fails, notes


def hand_reach(r, reach, step=5.0):
    """Can a straight finger (or stick) r round, in through the back opening
    with the lid off (stage 17c, scb-2aw), reach the mouth of the strip's J
    pocket all round: its tip's round on the wall and on the skin's top
    (LED_SKIN out), where it presses the strip's edge in? It looks for a line
    from a grid on the opening to there whose round r stays in the body's
    inside (its back closing at 45 degrees), clear of the lid's ribs, the
    socket's sleeve and buttress, the printer, its plugs and
    brackets, and the strip's riser and hairpin, at most reach in from the
    back face. Done as distances, not solids. Returns ([(x, z up) not
    reached], worst reach, points)."""
    (cx, cy, cz), (w, d, h) = head_box()
    t = P.HEAD_WALL
    R = P.HEAD_R
    hx, hz, y_out = head_seam()
    yc = led_y()
    ri = R - t
    A, B_, C = w / 2 - t, d / 2 - t, h / 2 - t
    _, _, top = led_lip()
    y_t = top - r                                     # the tip's centre, its round on the skin's top
    # obstacles as boxes (x0, x1, y0, y1, z0, z1): the lid's ribs first, behind the LED rib's
    # gusset short of the skin, in front of it up to the wall
    y_p, y_top, A_, B, a_out, y_g = lid_snap_sizes()
    rw = P.LID_RIB[0]
    S = C - P.LED_SKIN[0] - P.LED_SKIN[1] - P.LID_RIB[2]
    y_j = yc + P.LED_STRIP_W / 2 + P.LED_CHANNEL_FIT / 2 + P.LED_RIB[0] + P.LED_RIB[1] + 0.5
    boxes = []
    for sx, sz, xh, xr, xt in lid_snap_at():
        boxes.append((xh - rw / 2, xh + rw / 2, y_p, y_j, cz + sz * A_, cz + sz * S))
        boxes.append((xh - rw / 2, xh + rw / 2, y_j, cy + d / 2, cz + sz * B, cz + sz * (C + 1)))
    r_sl = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    boxes.append((-r_sl, r_sl, -r_sl, r_sl + P.STEM_SPIGOT_L + P.SLEEVE_OVER, HEAD_Z0, HEAD_Z0 + P.STEM_SPIGOT_L + P.SLEEVE_OVER))
    bw, bh = P.PRN_BODY_WH
    front = cy + d / 2
    y_back = front - P.PRN_BODY_L
    boxes.append((-bw / 2, bw / 2, y_back, front, cz - bh / 2, cz + bh / 2))
    for px, pz, pw, ph in (P.PRN_POWER, P.PRN_SERIAL):
        boxes.append((px - pw / 2, px + pw / 2, y_back - P.PRN_PLUG_OUT, y_back, cz + pz - ph / 2, cz + pz + ph / 2))
    b_t = P.PRN_BRACKET[0]
    boxes += [(sg * bw / 2, sg * (bw / 2 + b_t), y_back, front, cz - 16, cz + 16) for sg in (1, -1)]
    x_leg = 2 * P.LED_HAIRPIN_R
    hp_top = led_z_twist() + P.LED_TWIST_L + P.LED_HAIRPIN_R + P.LED_STRIP_T / 2
    boxes.append((-P.LED_STRIP_W / 2 - 0.1, x_leg + P.LED_STRIP_T / 2 + 0.1, yc - P.LED_STRIP_W / 2 - 0.1,
                  yc + P.LED_STRIP_W / 2 + 0.1, HEAD_Z0, hp_top))
    gbb = hairpin_guide()[0].bounding_box()                       # the hairpin's guide (stage 20)
    boxes.append((gbb.min.X, gbb.max.X, gbb.min.Y, gbb.max.Y, gbb.min.Z, gbb.max.Z))
    boxes = [(min(b[0], b[1]), max(b[0], b[1]), b[2], b[3], min(b[4], b[5]), max(b[4], b[5])) for b in boxes]

    def inner_sdf(x, y, z):
        """The inside's, open at the back (band() does the back's closing)."""
        qx, qy, qz = abs(x - cx) - (A - ri), max(y - cy, 0.0) - (B_ - ri), abs(z - cz) - (C - ri)
        o = math.sqrt(max(qx, 0) ** 2 + max(qy, 0) ** 2 + max(qz, 0) ** 2)
        return o + min(max(qx, qy, qz), 0.0) - ri

    y_c = y_out + t                                   # where the closing starts

    def band(u, half):
        """Signed clearance in one of the back's two directions (u = |x| or
        |z| from the middle): to the opening's straight side up to y_c, then
        the 45 degree closing out to the full inside; less than 0 outside."""
        pts_ = [(half, y_out - 10.0), (half, y_c), (half + R - t, y_c + R - t)]
        dmin = 1e9
        for (ua, ya), (ub, yb) in zip(pts_, pts_[1:]):
            du, dy_ = ub - ua, yb - ya
            k_ = max(0.0, min(1.0, ((u - ua) * du + (y - ya) * dy_) / (du * du + dy_ * dy_)))
            dmin = min(dmin, math.hypot(u - ua - k_ * du, y - ya - k_ * dy_))
        inside = u < half + max(0.0, min(y - y_c, R - t))
        return dmin if inside else -dmin

    def clear(x, y_, z):
        nonlocal y
        y = y_
        if y < y_out + R + r:
            if band(abs(x - cx), hx) < r - 1e-6 or band(abs(z - cz), hz) < r - 1e-6:
                return False
        if y > y_out + t and inner_sdf(x, y, z) > -r + 1e-6:
            return False
        for b in boxes:
            x0, x1, y0, y1, z0, z1 = b
            dx, dy, dz = max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1), max(z0 - z, 0, z - z1)
            if dx * dx + dy * dy + dz * dz < r * r:
                return False
        return True
    y = 0.0

    # the points pressed: the pocket's mouth round the loop, the straights every step and the
    # rounds every 10 degrees, but the floor's gap round the socket; the tip's centre r in from
    # the wall, square to it
    a0, c0 = A - ri, C - ri
    g0, g1 = led_floor_gap()
    x1 = x_leg + P.LED_FLOOR_BEND_R + 0.5
    pts = [((sx * A, cz + z_), (-sx, 0)) for sx in (-1, 1) for z_ in frange(-c0, c0, step)]
    pts += [((x_, cz + C), (0, -1)) for x_ in frange(-a0, a0, step)]
    # on the floor, pressed at least 1.5 from the strip's end by the socket (the end's last 1.5 is
    # held by the strip itself; the sleeve stands 0.5 past it)
    pts += [((min(x_, g0 - 1.5), cz - C), (0, 1)) for x_ in frange(-a0, a0, step) if x_ <= g0 or x_ >= x1]
    for sx in (-1, 1):
        for sz in (-1, 1):
            for i in range(1, 9):
                a = math.radians(10 * i)
                pts.append(((sx * (a0 + ri * math.cos(a)), cz + sz * (c0 + ri * math.sin(a))),
                            (-sx * math.cos(a), -sz * math.sin(a))))
    ex = list(frange(-(hx - r), hx - r, 4.0))
    ez = list(frange(cz - (hz - r), cz + (hz - r), 4.0))
    y_e = y_out - 1.0
    missed, worst = [], 0.0
    for (px_, pz_), (nx, nz) in pts:
        tx, tz = px_ + nx * r, pz_ + nz * r
        best = None
        for x0 in sorted(ex, key=lambda v: abs(v - tx)):
            for z0 in sorted(ez, key=lambda v: abs(v - tz)):
                L = math.dist((x0, y_e, z0), (tx, y_t, tz))
                n = max(int(L / 1.0), 2)
                if all(clear(x0 + (tx - x0) * i / n, y_e + (y_t - y_e) * i / n, z0 + (tz - z0) * i / n)
                       for i in range(n + 1)):
                    best = L * (y_t - y_out) / (y_t - y_e)
                    break
            if best is not None:
                break
        if best is None or best > reach:
            missed.append((round(px_, 1), round(pz_ - HEAD_Z0, 1)))
        else:
            worst = max(worst, best)
    return missed, worst, len(pts)


def frange(a, b, step):
    """From a to b (both in) about every step."""
    n = max(int(math.ceil((b - a) / step)), 1)
    return [a + (b - a) * i / n for i in range(n + 1)]


def head_checks():
    """The head's checks (stage 13; stage 17, scb-c8g: the printer's real
    mount; stage 17c, scb-2aw: the body printed front down, the back a
    snap-on lid, the brackets put on and the strip pressed in from behind).
    Each was seen to fail once. Returns (fails, notes)."""
    fails, notes = [], []
    body, lid_h = head_local()
    pieces = (("the head body", body), ("the head lid", lid_h))
    pr = printer_parts()
    strip = head_strip_local()
    leads = head_leads_local()
    (cx, cy, cz), (w, d, h) = head_box()
    front = cy + d / 2
    hx, hz, y_out = head_seam()
    # the printer's body goes through its port: the port over the body, and
    # nothing of the head in the body's way from the front to fully in
    pw, ph, pz = head_port()
    bw, bh = P.PRN_BODY_WH
    fw, fh = (pw - bw) / 2, (ph - bh) / 2
    notes.append(f"the printer's port {pw:.1f} x {ph:.1f} over its body {bw} x {bh}: {fw:.2f} and {fh:.2f} a side "
                 f"(the maker's cutout {P.PRN_OPENING[0]} x {P.PRN_OPENING[1]} would be {(P.PRN_OPENING[0] - bw) / 2:.2f})")
    if min(fw, fh) < 0.15 - 1e-6 or max(fw, fh) > 0.3 + 1e-6:
        fails.append(f"the printer: its port is {fw:.2f}, {fh:.2f} a side over its body (need 0.15 to 0.3)")
    path = Box(bw, P.PRN_BODY_L + 60, bh).moved(Pos(0, front - P.PRN_BODY_L + (P.PRN_BODY_L + 60) / 2, cz))
    for what, part in pieces:
        v = vol(path & part)
        if v > 0.01:
            fails.append(f"the printer: its body meets {what} on the way in, {v:.2f} mm3")
    # fully in: nothing of the printer in the head; the screws and brackets in nothing of it
    for k in PRINTER_KEYS:
        for what, part in pieces:
            v = vol(pr[k] & part)
            if v > 0.01:
                fails.append(f"the printer: its {k} overlap {what} by {v:.2f} mm3 when fully in")
    for k in ("screws", "brackets"):
        v = vol(pr[k] & pr["body"])
        if v > 0.01:
            fails.append(f"the printer: its {k} overlap its own body by {v:.2f} mm3 (the groove)")
    # the brackets press the front wall's back face: touching, and the panel in their range
    _, y_f = screw_axes()
    panel = front - y_f
    touch = vol(pr["brackets"].moved(Pos(0, 0.05, 0)) & body) / 0.05
    lo, hi = P.PRN_PANEL_RANGE
    notes.append(f"the brackets press the front wall's back face over {touch:.0f} mm2; the panel {panel:.1f} thick "
                 f"(they take {lo:g} to {hi:g}, an estimate)")
    if touch < 20.0 or not lo <= panel <= hi:
        fails.append(f"the brackets: they press {touch:.0f} mm2 of the wall, or its {panel:.1f} is outside "
                     f"PRN_PANEL_RANGE {lo:g} to {hi:g}")
    # put on from behind: each bracket slides along its groove from behind the printer's back
    # to its place, its screw with it, and nothing of the head is in the way (stage 17c: no cradles)
    off = y_f - (front - P.PRN_BODY_L) + 1.0          # back far enough that its front is off the groove
    worst = 0.0
    for b in frange(0.0, off, 2.0):
        q = printer_parts(bracket_back=b)
        for what, part in pieces[:1]:
            worst = max(worst, vol((q["brackets"] + q["screws"]) & part))
    notes.append(f"each bracket goes on from behind, the lid off: slid {off:.1f} along its groove from behind the "
                 f"printer to the wall, its screw with it, {worst:.3f} mm3 of the head in its way; through the "
                 f"{2 * hx:.1f} x {2 * hz:.1f} opening it goes in turned (it is {P.PRN_BRACKET[0]:g} x "
                 f"{P.PRN_BRACKET[1]:g} x {P.PRN_BRACKET[3]:g})")
    if worst > 0.01:
        fails.append(f"the brackets: put on from behind, they meet the head ({worst:.2f} mm3)")
    # its paper door opens to PRN_DOOR_OPEN, hinged on its top edge or its bottom
    dw, dh, dt = P.PRN_DOOR
    for edge, zh in (("top", cz + dh / 2), ("bottom", cz - dh / 2)):
        sgn = -1 if edge == "bottom" else 1      # outwards (+y) about the hinge
        worst = 0.0
        for a in range(0, int(P.PRN_DOOR_OPEN) + 1, 10):
            door = pr["door"].moved(Pos(0, -(front + P.PRN_BEZEL_T), -zh)).moved(Rot(sgn * a, 0, 0)).moved(
                Pos(0, front + P.PRN_BEZEL_T, zh))
            for what, part in pieces:
                worst = max(worst, vol(door & part))
        if worst > 0.01:
            fails.append(f"the printer: its door, hinged at its {edge}, meets the head opening ({worst:.2f} mm3)")
    notes.append(f"the printer's door opens {P.PRN_DOOR_OPEN:g} degrees clear of the head, hinged top or bottom")
    # the printer's screwdriver: a SCREWDRIVER_CHECK shaft on each screw's axis from behind,
    # through the open back (the lid off), down the printer's notch to the screw's head, in nothing
    others = [pieces[0], ("the printer", pr["body"] + pr["bezel"]), ("the brackets", pr["brackets"]),
              ("the plugs", pr["plugs"]), ("the LED strip", strip), ("the leads", leads)]
    y_h = front - P.PRN_BODY_L + P.PRN_SCREW_HEAD_Y
    for k, (drv, way) in enumerate(screwdriver_paths()):
        side = "left" if k == 0 else "right"
        for what, part in others:
            v = vol(drv & part)
            if v > 0.01:
                fails.append(f"the {side} printer screw: a {P.SCREWDRIVER_CHECK:g} screwdriver meets {what} on the "
                             f"way to it ({v:.2f} mm3)")
            if what in ("the head body", "the printer"):
                v = vol(way & part)
                if v > 0.01:
                    fails.append(f"the {side} printer screw: its head ({P.PRN_SCREW[1]:g} round) cannot pass {what} "
                                 f"on its way in from behind ({v:.2f} mm3)")
    sd, sl = P.SCREWDRIVER
    need = y_h - y_out
    xs = screw_axes()[0][1][0]
    notes.append(f"each printer screw (A4L: at x {xs:.1f}, mid height; the QR204's place, scb-j95): its head "
                 f"{need:.1f} in from the back face, reached through the open back, the driver's "
                 f"{P.SCREWDRIVER_CHECK:g} shaft {hx - xs - P.SCREWDRIVER_CHECK / 2:.2f} inside the opening's side "
                 f"and the screw's {P.PRN_SCREW[1]:g} head {hx - xs - P.PRN_SCREW[1] / 2:.2f}. Driver: a PH1, "
                 f"shaft {sd:g} across, at least {math.ceil(need + 10):g} long (SCREWDRIVER {sl:g})")
    if sl < need + 10:
        fails.append(f"SCREWDRIVER's shaft {sl:g} is under the {need:.1f} to the screw and 10 to hold")
    # the lid: in its opening FIT round, flush, on the ribs' ends; with its hooks bent in it
    # comes straight off backwards (and goes on) clear of the body, and nothing is fixed to it
    # (stage 22, scb-s0v: the rocker, its leads and its plug are under the printer)
    hooks = lid_hooks()
    plain = lid_h - hooks - lid_crush_ribs()
    flush = lid_h.bounding_box().min.Y - y_out
    sits = vol(plain.moved(Pos(0, 0.05, 0)) & body) / 0.05
    rb, bz = head_rocker()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    back = None                                    # the room each arm bends into, behind it
    for sx, sz, xh, xr, xt in lid_snap_at():
        o0 = a_out - P.HOOK_T - (P.HOOK_PROUD - P.HOOK_FIT + 0.1)
        bk = Box(abs(xt - xr), y_top - y_p - P.SNAP_SLIT, a_out - P.HOOK_T - o0).moved(
            Pos((xr + xt) / 2, (y_top + y_p + P.SNAP_SLIT) / 2, cz + sz * (o0 + a_out - P.HOOK_T) / 2))
        back = bk if back is None else back + bk
    worst, worst_b = 0.0, 0.0
    for dy in (0.0, 0.5, 2, 5, 10, 13, 20, 40):
        if dy:
            worst = max(worst, vol(plain.moved(Pos(0, -dy, 0)) & body))
        worst_b = max(worst_b, vol(back.moved(Pos(0, -dy, 0)) & body))
    # (stage 25b: the rocker's leads and plug lie behind the printer, level with the arms' tips, so
    # the lid's way is swept: nothing of them in it, from home to 40 back)
    in_way = rb + bz + rocker_leads_local()[0] + rocker_plug() + head_leads_local()
    ahead = max(vol(lid_h.moved(Pos(0, -dy, 0)) & in_way) for dy in (0.0, 0.5, 2, 5, 10, 13, 20, 30, 40))
    notes.append(f"the lid: {2 * (hx - P.FIT):.1f} x {2 * (hz - P.FIT):.1f} in the {2 * hx:.1f} x {2 * hz:.1f} "
                 f"opening, its face {flush:+.2f} from the back face's, on the four ribs' ends over {sits:.0f} mm2; "
                 f"its hooks bent in, it comes straight off backwards with {worst:.3f} mm3 of the body in its way, "
                 f"free: nothing is fixed to it, and the rocker, its leads, its plug and the printer's leads "
                 f"have {ahead:.3f} mm3 in the lid's way, home to 40 back; "
                 f"each arm's room to bend in ({P.HOOK_PROUD - P.HOOK_FIT + 0.1:.1f}) has {worst_b:.3f} mm3 "
                 f"of the body in it all the way in")
    if abs(flush) > 0.01 or sits < 4 * 10 or worst > 0.01 or ahead > 0.001 or worst_b > 0.01:
        fails.append(f"the lid: its face {flush:+.2f} off the back face's, on the ribs over {sits:.0f} mm2, or "
                     f"going on and off it meets the body ({worst:.2f}), the rocker, its leads or its plug are "
                     f"in its way ({ahead:.3f} mm3), or an arm has no room to bend ({worst_b:.2f})")
    # the hooks: home, each presses its lip by the preload; pulled back unbent, each is held
    held = vol(hooks & body)
    pulled = vol(hooks.moved(Pos(0, -0.5, 0)) & body)
    crush = vol(lid_crush_ribs() & body)
    s_, k_, p_, pull, push, home = lid_snap_forces()
    notes.append(f"the lid's four snaps, the one hook (stage 21: HOOK_ARM {P.HOOK_ARM:g}, HOOK_T {P.HOOK_T:g}, "
                 f"HOOK_PROUD {P.HOOK_PROUD:g}, HOOK_W {P.HOOK_W:g}): home, the hooks press the ribs' lips "
                 f"{held:.3f} mm3 (the {P.HOOK_PRELOAD:g} preload, {4 * home:.1f} N pulling the lid onto the ribs' "
                 f"ends); pulled back 0.5 unbent, {pulled:.2f} mm3: held. Each arm bends "
                 f"{P.HOOK_PROUD - P.HOOK_FIT:.1f} past its lip, {100 * s_:.2f}% strain with the lip 0.1 tight (limit "
                 f"{100 * P.SNAP_STRAIN_MAX:.1f}%); it takes about {p_:.0f} N at its hook's near end ({k_:.0f} N/mm, "
                 f"its 45 degree underside and SNAP_E {P.SNAP_E / 1000:g} GPa [estimate]), so about {pull:.0f} N a "
                 f"hook to pull off (45 degree back faces, friction {P.SNAP_MU:g} [estimate]): {2 * pull:.0f} N for "
                 f"the bottom pair at the pry notch, {4 * pull:.0f} N pulled straight; {push:.0f} N a hook to push "
                 f"on ({P.HOOK_LEAD:g} degree lead-in), {4 * push:.0f} N in all; the crush ribs bite {crush:.3f} mm3")
    # the preload's bite: about 4 hooks x HOOK_W x HOOK_PROUD x the preload, the faces parallel
    bite = 4 * P.HOOK_W * P.HOOK_PROUD * P.HOOK_PRELOAD
    if not 0.5 * bite < held < 1.5 * bite or pulled < held + 0.1 or s_ > P.SNAP_STRAIN_MAX or crush < 0.001:
        fails.append(f"the lid's snaps: home they press {held:.3f} mm3, pulled back {pulled:.3f}, strain "
                     f"{100 * s_:.2f}%, or the crush ribs bite {crush:.3f} mm3")
    # the pry notch reaches past the lid's inside
    pn = pry_notch()
    reach = pn.bounding_box().max.Y - y_p
    notes.append(f"the pry notch: {P.LID_PRY[0]:g} wide and {P.LID_PRY[1]:g} deep under the lid's bottom edge, "
                 f"{reach:.1f} past its inside, for a coin or a fingernail")
    if reach < 1.0 or vol(pn & plain) > 0.001:
        fails.append(f"the pry notch: {reach:.1f} past the lid's inside, or in the lid")
    # the ribs and the arms clear of everything in the head
    q = printer_parts(bracket_back=off)
    ribs = snap_ribs()
    arms = lid_arms()
    drv = screwdriver_paths()
    things = [("the printer", printer_solid(pr) - pr["plugs"]), ("its plugs", pr["plugs"]), ("its leads", leads),
              ("the strip", strip), ("the brackets put on", q["brackets"] + q["screws"]),
              ("the printer screws' screwdriver paths", drv[0][0] + drv[1][0]),
              ("the rocker", rb), ("the rocker's leads", rocker_leads_local()[0]),
              ("the rocker's plug", rocker_plug())]
    for nm, sol, need in (("the ribs", ribs, 0.4), ("the lid's arms", arms, 0.3)):
        # (the volume of sol & p_ already catches a part inside the other; scb-vg28)
        gb = [(sol.distance_to(p_) if vol(sol & p_) < 0.01 else -1.0, what) for what, p_ in things]
        notes.append(f"{nm}, least gaps: " + ", ".join(f"{what} {v:.1f}" for v, what in gb))
        for v, what in gb:
            if v < need:
                fails.append(f"{nm} come {v:.2f} from {what} (need {need})")
    # the strip: one piece from the stem's riser round the head, in its
    # pocket with LED_CHANNEL_FIT, and in nothing else
    riser = led_stem_strip().moved(TILT.inverse())
    n = len((riser + strip).solids())
    end = Box(P.LED_STRIP_W - 0.02, P.LED_STRIP_T - 0.02, 0.2).moved(Pos(0, led_stem_y(), led_bend_z() - 0.1))
    miss = end.volume - vol(end & strip)
    notes.append(f"the LED strip: the stem's and the head's are {n} piece(s); the head's starts on the hand-over "
                 f"(y {led_y():.2f}), {miss:.3f} mm3 of its end off it")
    if n != 1 or miss > 0.001:
        fails.append(f"the LED strip: the stem's strip and the head's are {n} pieces, or the head's misses the "
                     f"hand-over ({miss:.3f} mm3)")
    for what, part in pieces:
        v = vol(strip & part)
        if v > 0.01:
            fails.append(f"the LED strip overlaps {what} by {v:.2f} mm3")
    f2 = P.LED_CHANNEL_FIT / 2
    free = max(vol(strip.moved(Pos(0, s_ * (f2 - 0.02), 0)) & body) for s_ in (-1, 1))
    held = min(vol(strip.moved(Pos(0, s_ * (f2 + 0.05), 0)) & body) for s_ in (-1, 1))
    lift = vol(strip.moved(Pos(0, 0, 0.6)) & body)
    ti, ty, top = led_lip()
    notes.append(f"the LED strip in the head's J pocket: moves {f2:.2f} each way across it "
                 f"(at {f2 - 0.02:.2f}: {free:.2f} mm3 in the rib or the hook, at {f2 + 0.05:.2f}: {held:.2f}); "
                 f"lifted 0.6 off the floor it meets the skin ({lift:.1f} mm3); the hook {P.LED_SKIN[0] - ti:.1f} over "
                 f"its back, its lead-in from y {top:.2f}, {P.LED_STRIP_W / 2 + ty - led_y() + (P.LED_STRIP_T + 0.05 - ti):.2f} "
                 f"over the strip's edge seated")
    if free > 0.01 or held < 0.01 or lift < 0.01:
        fails.append(f"the LED strip: the pocket does not hold it with LED_CHANNEL_FIT ({free:.2f}, {held:.2f}, {lift:.2f})")
    g0, _ = led_floor_gap()
    notes.append(f"the LED loop: round the head's inside from the hairpin to {-g0:.1f} left of the stem's axis, "
                 f"0.5 short of the socket's sleeve")
    # the hairpin's leg in its guide (stage 20, scb-dp1): clear of it by the
    # fit, held by it across and forward, the guide clear of everything else
    guide, k, y_s = hairpin_guide()
    guide &= head_inner()
    g_strip = clearance(strip, guide)
    held_x = min(vol(strip.moved(Pos(s_ * (f2 + 0.05), 0, 0)) & guide) for s_ in (-1, 1))
    held_y = vol(strip.moved(Pos(0, f2 + 0.05, 0)) & guide)
    # (the volume of guide & p_ already catches a part inside the other; scb-vg28)
    gb = [(-1.0 if vol(guide & p_) > 0.01 else guide.distance_to(p_), what) for what, p_ in (
        ("the printer", printer_solid(pr) - pr["plugs"]), ("its plugs", pr["plugs"]), ("its leads", leads),
        ("the rocker", rb + bz), ("the rocker's leads", rocker_leads_local()[0]),
        ("the rocker's plug", rocker_plug()), ("the head lid", lid_h))]
    bb = guide.bounding_box()
    notes.append(f"the hairpin's guide (scb-dp1): a slot {P.LED_STRIP_T + f2 * 2:.1f} wide on the floor, x "
                 f"{bb.min.X:.1f} to {bb.max.X:.1f}, its fins up to z {bb.max.Z:.1f} (the leg runs from "
                 f"{HEAD_Z0 + P.HEAD_WALL + 0.05 + P.LED_STRIP_T / 2 + P.LED_FLOOR_BEND_R:.1f} to {led_z_twist() + P.LED_TWIST_L:.1f}), "
                 f"its end at y {y_s:.2f}, its top 45 degrees (y + z = {k:.2f}); the strip {g_strip:.2f} from it, "
                 f"moved {f2 + 0.05:.2f} across {held_x:.2f} mm3 in it, forward {held_y:.2f}; least gaps: "
                 + ", ".join(f"{what} {v:.1f}" for v, what in gb))
    if g_strip < f2 - 0.01 or held_x < 0.01 or held_y < 0.01:
        fails.append(f"the hairpin's guide does not hold the leg with LED_CHANNEL_FIT: {g_strip:.2f} from it, "
                     f"{held_x:.2f} and {held_y:.2f} mm3 moved")
    for v, what in gb:
        if v < P.LED_GUIDE_CLEAR - 0.01:
            fails.append(f"the hairpin's guide comes {v:.2f} from {what} (need {P.LED_GUIDE_CLEAR})")
    # the leads: from the bore to the plugs, in nothing
    drivers = [d_ for d_, _ in screwdriver_paths()]
    for what, part in pieces + (("the LED strip", strip), ("the printer", printer_solid(pr) - pr["plugs"]),
                                ("the stem", stem()[0].moved(TILT.inverse())),
                                ("a screwdriver's path", drivers[0] + drivers[1])):
        v = vol(leads & part)
        if v > 0.01:
            fails.append(f"the printer's leads overlap {what} by {v:.2f} mm3")
    notes.append(f"the printer's leads: data ({bundle_d(5):.2f} round) and power ({bundle_d(2):.2f}), to the A4L "
                 f"manual's sockets (data x {P.PRN_SERIAL[0]:g}, {P.PRN_SERIAL[1]:g} up; power x {P.PRN_POWER[0]:g}, "
                 f"{P.PRN_POWER[1]:g} up), bends {P.WIRE_BEND_MIN} inside the head, {P.LEAD_SLACK:g} spare past "
                 f"the plugs to plug in outside the port; the strip's bends: twist {P.LED_TWIST_L:g}, hairpin "
                 f"{P.LED_HAIRPIN_R - P.LED_STRIP_T / 2:.1f}, floor {P.LED_FLOOR_BEND_R - P.LED_STRIP_T / 2:.1f}, rounds "
                 f"{P.HEAD_R - P.HEAD_WALL - P.LED_STRIP_T - 0.05:.1f} inside (least {P.LED_BEND_MIN})")
    # nothing of the head in the stem, its spigot or the bore
    bore = bore_path(P.CABLE_BORE / 2).moved(TILT.inverse())
    for what, part in pieces:
        v = vol(bore & part)
        if v > 0.01:
            fails.append(f"{what} is in the stem's bore, {v:.2f} mm3")
    # the socket as it prints on its side: the top hook's ledge whole, the roofs where they are
    r_b = P.SPIGOT_R + P.FIT
    top_ = HEAD_Z0 + P.STEM_SPIGOT_L
    b2 = P.STEM_RELEASE[1]
    r1 = r_b + P.SNAP_HOOK + 0.19                  # stage 21: 0.3 under the cone floor
    lp = [(r_b + 0.01, groove_floor(top_, r_b + 0.01, b2)), (r1, groove_floor(top_, r1, b2))]
    lp = lp + [(x, z - 0.3) for x, z in reversed(lp)]
    ledge = revolve(make_face(Polyline(*[(x, 0, z) for x, z in lp], close=True)), Axis.Z, 360)
    held_ = vol(ledge & body) / vol(ledge - socket_cut(HEAD_Z0, P.STEM_SPIGOT_L, b2))   # as the mouth-down socket's (the key's slot out)
    notes.append(f"the head's socket prints on its side, -y up: its bore and groove roofed flat at their radius with "
                 f"35 degree ears, the bore round for the 1.0 under the groove, where the hooks' ledge is "
                 f"{100 * held_:.0f}% whole (the top hook sits 13 degrees off the top)")
    if held_ < 0.999:
        fails.append(f"the head's socket: the hooks' ledge under the groove is {100 * held_:.1f}% there")
    # the hand from behind, the lid off: the strip pressed into its pocket all round
    r, reach = P.HAND_FINGER[0] / 2, P.HAND_FINGER[1]
    missed, worst, n_pts = hand_reach(r, reach)
    stick, sworst, _ = hand_reach(P.HAND_STICK[0] / 2, P.HAND_STICK[1]) if missed else ([], 0.0, 0)
    left = [m_ for m_ in missed if m_ in stick]
    tool, tworst, _ = hand_reach(P.HAND_TOOL[0] / 2, P.HAND_TOOL[1]) if left else ([], 0.0, 0)
    left2 = [m_ for m_ in left if m_ in tool]
    notes.append(f"a {2 * r:g} finger in through the open back reaches the strip's pocket at {n_pts - len(missed)} of "
                 f"{n_pts} points, the furthest {worst:.0f} in from the back face; a {P.HAND_STICK[0]:g} stick (a "
                 f"pencil's end) reaches {len(missed) - len(left)} of the other {len(missed)}, {sworst:.0f} in; a "
                 f"{P.HAND_TOOL[0]:g} flat tool (a spudger, a fingernail) {len(left) - len(left2)} of the last "
                 f"{len(left)} (beside the lid's ribs), {tworst:.0f} in" + (f", but not {left2}" if left2 else ""))
    if left2:
        fails.append(f"the strip cannot be pressed into its pocket from behind at {left2} (x, z up)")
    # the power rocker under the head's floor (stage 22, scb-s0v)
    f_, n_ = rocker_checks(body, lid_h)
    jf, jn = join_checks()
    return fails + f_ + jf, notes + n_ + jn


def join_checks():
    """The join at the back (stage 25b, scb-4zi, job 5): with the stem centred
    its top, where it meets the head's floor, stands wholly on the floor's
    flat (not on the bottom round, HEAD_R from each edge), so no gap shows
    between them. The stem's outline just under the floor's outside, in the
    head frame, against the flat. Returns (fails, notes)."""
    (cx, cy, cz), (w, d, h) = head_box()
    st = stem()[0].moved(TILT.inverse())
    slab = st & Box(300, 300, 0.2).moved(Pos(0, 0, HEAD_Z0 - 0.5))
    bb = slab.bounding_box()
    fx, fy = w / 2 - P.HEAD_R, d / 2 - P.HEAD_R
    least = min(fx - bb.max.X, fx + bb.min.X, cy + fy - bb.max.Y, bb.min.Y - (cy - fy))
    note = (f"the join: the stem's top outline just under the floor runs x {bb.min.X:.1f} to {bb.max.X:.1f}, y "
            f"{bb.min.Y:.1f} to {bb.max.Y:.1f}; the floor's flat x +-{fx:.1f}, y {cy - fy:.1f} to {cy + fy:.1f}: "
            f"{least:.1f} to spare at the least")
    fails = [f"the join: the stem's top outline comes {-least:.2f} past the floor's flat (no gap may show at the back)"] \
        if least < 0 else []
    return fails, [note]


def led_bend_fail():
    """The strip's tightest bend in the head (the hairpin's, the floor's), or
    None when both are at least LED_BEND_MIN inside. checks() runs it before
    anything builds the strip (scb-1kd: with LED_HAIRPIN_R 3 the hairpin's
    geometry raised in build123d before its check could say why)."""
    least = min(P.LED_HAIRPIN_R, P.LED_FLOOR_BEND_R) - P.LED_STRIP_T / 2
    if least < P.LED_BEND_MIN:
        return f"the LED strip bends {least:.1f} inside, under LED_BEND_MIN {P.LED_BEND_MIN} (LED_HAIRPIN_R " \
               f"{P.LED_HAIRPIN_R}, LED_FLOOR_BEND_R {P.LED_FLOOR_BEND_R}): nothing else is checked until it is"
    return None


_CHECK_TIMES = {"last": 0.0, "rows": []}


def tick(label):
    """Charge the seconds since the last tick (or the start of checks()) to label (scb-rywx).
    Shapes are cached on first use, so the first check to need one pays for building it."""
    now = time.time()
    _CHECK_TIMES["rows"].append((now - _CHECK_TIMES["last"], label))
    print(f"   check time: {now - _CHECK_TIMES['last']:7.1f} s  {label}", flush=True)
    _CHECK_TIMES["last"] = time.time()


def timed(label, fn):
    """fn(), its seconds charged to label."""
    t0 = time.time()
    r = fn()
    now = time.time()
    _CHECK_TIMES["rows"].append((now - t0, label))
    print(f"   check time: {now - t0:7.1f} s  {label}", flush=True)
    _CHECK_TIMES["last"] = now
    return r


def checks(fast=False):
    """Every one fails the build. Returns (fails, notes). Prints each check's seconds and, at
    the end, the ten slowest (scb-rywx)."""
    _CHECK_TIMES["rows"].clear()
    _CHECK_TIMES["last"] = t0 = time.time()
    r = _checks(fast)
    rows = sorted(_CHECK_TIMES["rows"], reverse=True)
    print(f"   checks phase: {time.time() - t0:.1f} s; the ten slowest:")
    for s_, label in rows[:10]:
        print(f"     {s_:7.1f} s  {label}")
    return r


def _checks(fast=False):
    fails, notes = [], []
    if led_bend_fail():
        return [led_bend_fail()], notes
    # stack-up
    sw_bottom = PLATE_TOP - P.MX_BELOW - P.MX_PINS - P.MX_SOLDER
    notes += [f"rim (hard stop) z {RIM_Z:.2f}; cap underside at rest z {CAP_U:.2f}",
              f"switch plate z {PLATE_BOT:.2f} to {PLATE_TOP:.2f}; MX housing to z {PLATE_TOP - P.MX_BELOW:.2f}, "
              f"pins and solder to z {sw_bottom:.2f}",
              f"board z {BOARD_Z:.2f} to {BOARD_TOP:.2f} (the real RevA, {len(PCB['parts'])} parts); tallest part "
              f"(J12) top z {pcb_box('J12')[5]:.2f}",
              f"cap: outer edge z {CAP_U + P.CAP_SKIRT:.2f}, inner top z {POLE_TOP:.2f}; pocket {POCKET_D:.2f} deep",
              f"travel to the rim {P.REST_GAP:.2f}; actuation {P.MX_ACTUATION[0]} +- {P.MX_ACTUATION[1]}",
              f"Baby Kangaroo: top face z {PLATE_TOP + P.BK_FACE_Z:.2f}, collar top {PLATE_TOP + P.BK_COLLAR_Z:.2f} "
              f"({P.CAP_SEAT - P.BK_COLLAR_Z:.2f} under the cap's underside at rest), stem tip "
              f"{PLATE_TOP + P.BK_TIP_Z:.2f} ({P.CAP_SEAT + P.STEM_DEPTH - P.BK_TIP_Z:.2f} short of the socket's floor)"]
    if P.CAP_SEAT < P.BK_COLLAR_Z:
        fails.append(f"switch: the cap's underside {P.CAP_SEAT:.2f} is below the collar top {P.BK_COLLAR_Z:.2f}")
    r_i, r_t = lip_rs()
    z0, ab0, (sa, sb), tau, z_top = taper_fit()
    wl, wd = lip_wall_least()
    cav = min(plate_cavity())
    notes.append(f"lip: inside r {r_i:.2f} (the plate's cavity {cav:.2f}), straight up; outside the flank's taper "
                 f"carried on from the rim (slope {sa:.3f}, {sb:.3f} a mm along x, y, easing over {tau:.2f}) to "
                 f"{taper_ab(z_top)[0]:.2f} x {taper_ab(z_top)[1]:.2f} at z {z_top:.2f}; thinnest wall {wl:.2f} at "
                 f"{wd} degrees; caps out to r {P.BTN_R_OUT:.2f}, {P.LIP_GAP:.2f} inside it")
    if wl < P.LIP_WALL_MIN - 0.01:
        fails.append(f"lip: its wall is {wl:.2f} at {wd} degrees (need {P.LIP_WALL_MIN})")
    if abs(r_i - cav) > 0.02:
        fails.append(f"lip: its inside r {r_i:.2f} is not the plate's cavity {cav:.2f}")
    if P.REST_GAP < sum(P.MX_ACTUATION) + 0.3:
        fails.append(f"rim stops the cap at {P.REST_GAP} before a late switch actuates ({sum(P.MX_ACTUATION)} + 0.3)")
    top, ref = max((s.bounding_box().max.Z, r) for r, _, s in pcb_parts())
    if top > PLATE_BOT - 0.5:
        fails.append(f"board: {ref}'s top {top:.2f} within 0.5 of the plate's underside {PLATE_BOT:.2f}")
    tick("stack-up, lip, board height (inline; the first use of each cached shape is charged here)")
    # the board's pins clear the lid by PIN_CLEAR, under every connector (stage
    # 6: the board is 1.15 lower, and the old check knew no pins' places)
    ld = lid()[0]
    notes.append(f"board pins to the lid: {BOARD_Z - P.PCB_UNDER_MAX - (P.LID_FLOOR - P.LID_RELIEF):.2f} "
                 f"over the relief, {LID_FLOOR_PLAIN_GAP():.2f} where the floor is not let down")
    for n, f in P.PCB_PIN_FIELDS.items():
        col = pin_field(f, 0.0, BOARD_Z - P.PCB_UNDER_MAX - P.PIN_CLEAR, P.PIN_CLEAR + P.PCB_UNDER_MAX)
        if vol(col & ld) > 0.001:
            fails.append(f"pins: {n}'s pins come within {P.PIN_CLEAR} of the lid ({vol(col & ld):.2f} mm3)")
    # the board's fixing (stage 21, scb-aeh): pegs and hooks, no screws
    tick("board pins to the lid (inline)")
    f_, n_ = timed("board_hold_checks", board_hold_checks)
    fails += f_
    notes += n_
    # the cap is thick enough over each socket and the pocket
    o = P.STAB_OFFSET_2U
    for x in (0, o):
        r = math.hypot(x, P.SW_R) + P.STEM_BOSS_D / 2
        roof = P.CAP_SKIRT + dome_h(r) - P.STEM_DEPTH
        if roof < P.CAP_ROOF:
            fails.append(f"cap roof over the socket at r {r:.1f} is {roof:.2f}, need {P.CAP_ROOF}")
    # the pocket stays inside the cap: CAP_INNER_WALL to the inner edge, and
    # clear of the split edges (the nearest point of each rectangle, in the frame)
    for u0, u1, v0, v1 in pocket_rects():
        r_in = math.hypot(0.0 if u0 <= 0 <= u1 else min(abs(u0), abs(u1)), v0)
        if r_in - P.BTN_R_IN < P.CAP_INNER_WALL - 1e-6:
            fails.append(f"pocket comes {r_in - P.BTN_R_IN:.2f} from the cap's inner edge, need {P.CAP_INNER_WALL}")
        for u, v in ((u0, v0), (u1, v0), (u0, v1), (u1, v1)):
            a = math.radians(P.SW_ANGLE + P.KEY_TURN - P.SPLIT_TURN) + math.atan2(-u, v)
            r = math.hypot(u, v)
            for edge in (r * math.sin(a), r * math.cos(a)):     # distance to the cap's two splits
                if edge - P.BTN_SPLIT_GAP / 2 < 2.0:
                    fails.append(f"pocket corner ({u:.1f}, {v:.1f}) comes {edge - P.BTN_SPLIT_GAP / 2:.2f} from a split edge")
    notes.append("pocket closed: " + ", ".join(f"{math.hypot(0.0 if u0 <= 0 <= u1 else min(abs(u0), abs(u1)), v0) - P.BTN_R_IN:.2f}"
                                             for u0, u1, v0, v1 in pocket_rects()) + " from the inner edge")
    # the roof over each pocket: up its outer corners' hips, from the mouth
    # to the flat top, where the dome is lowest
    roof, r_po = 99.0, 0.0
    for u, v, a, b, a1, b1, d in pockets():
        for i in range(21):
            f = i / 20
            w = d * f
            r = math.hypot(abs(u) + a + (a1 - a) * f, v + b + (b1 - b) * f)
            if P.CAP_SKIRT + dome_h(r) - w < roof:
                roof, r_po = P.CAP_SKIRT + dome_h(r) - w, r
    notes.append(f"thinnest cap roof: over a pocket's outer corner (r {r_po:.1f}) {roof:.2f}")
    if roof < P.CAP_ROOF:
        fails.append(f"cap roof over a pocket's outer corner is {roof:.2f}, need {P.CAP_ROOF}")
    rs = ring_summary()
    notes.append(f"LED ring (scb-4f1): the channel runs from {rs['right']:.1f} degrees round the front to "
                 f"{rs['left']:.1f} (polar), {rs['lit_deg']:.1f} of 360 degrees ({100 * rs['lit_deg'] / 360:.0f}%), "
                 f"{rs['length']:.0f} long along the LEDs' face of {rs['full']:.0f} all round: {rs['n']} LEDs at "
                 f"{P.LED_PITCH:g}; the gap at the ports is {rs['gap_deg']:.1f} degrees, x {port_gap_x()[0]:.2f} to "
                 f"{port_gap_x()[1]:.2f}, the room of {rs['gap_leds']:.1f} LEDs")
    for what, ok, note in bore_passes():
        notes.append(note)
        if not ok:
            fails.append(f"the openings into the base (the plate's spigot hole) and the head (its sleeve), both the "
                         f"bore's {P.CABLE_BORE} round, do not pass {what}")
    opts, bore, wall = rocker_bore_options()
    notes.append("the rocker's leads the other ways (scb-d5u): " + "; ".join(
        f"{w}: {left:.2f} left against {need:.2f}" + (" (passes)" if left >= need else " (does not pass)")
        for w, left, need in opts) + f". The housing would pass a bore of {bore:.2f}, leaving the neck "
        f"{wall:.2f} of wall (NECK_WALL {P.NECK_WALL:g}); at rest the bore holds "
        f"{5 + 2 + P.ROCKER_LEADS} leads ({bundle_d(5 + 2 + P.ROCKER_LEADS):.2f} round) beside the strip's housing")
    # the plate past every key cutout (stage 5: the first test print broke at a
    # stabiliser opening's far corner, 0.13 from the plate's edge)
    for k, (least, mx) in enumerate(plate_margins()):
        notes.append(f"plate past key {k + 1}'s cutouts: {least:.2f} at the least (a stabiliser's far corner), "
                     f"{mx:.2f} past the MX hole")
        if least < P.PLATE_MARGIN_MIN - 1e-6:
            fails.append(f"plate margin: key {k + 1}'s cutouts come {least:.2f} from the plate's edge "
                         f"(need {P.PLATE_MARGIN_MIN})")
    pa, pb = plate_outline()
    w, wz, wd = plate_wall_least()
    notes.append(f"plate {2 * pa:.2f} x {2 * pb:.2f}; the base's inside above it {2 * (pa + P.PLATE_EDGE_FIT):.2f} x "
                 f"{2 * (pb + P.PLATE_EDGE_FIT):.2f}, straight up to the rim; thinnest wall there {w:.2f} "
                 f"(z {wz}, {wd} degrees)")
    if w < P.PLATE_WALL - 0.01:
        fails.append(f"the base wall beside the plate is {w:.2f} at z {wz}, {wd} degrees (need {P.PLATE_WALL})")
    s = snap_strain()
    notes.append(f"the stem's snap strain going in {100 * s:.2f}% at its hook's near end, "
                 f"{stem_hook_span()[0]:.1f} from the root (limit {100 * P.SNAP_STRAIN_MAX:.1f}%)")
    if s > P.SNAP_STRAIN_MAX:
        fails.append(f"snap strain {s:.4f} over {P.SNAP_STRAIN_MAX}")
    if P.SNAP_BACK < P.SNAP_HOOK + 0.1:
        fails.append(f"a snap arm bends {P.SNAP_HOOK + 0.1:.1f} going in, into a gap {P.SNAP_BACK} behind it")
    # the one hook (stage 21, scb-fa4): what is left of its overlap after the part's float,
    # 0.1 of print error and the preload, and the room behind its arm
    over = P.HOOK_PROUD - P.HOOK_FIT
    held = over - P.HOOK_PRELOAD - P.HOOK_FLOAT - 0.1
    notes.append(f"the one hook (HOOK_*): {P.HOOK_PROUD:g} proud, {P.HOOK_W:g} wide at a {P.HOOK_ARM:g} arm's tip, "
                 f"{P.HOOK_LEAD:g} degree lead-in, {P.HOOK_BACK:g} degree back face; it overlaps its catch {over:.1f} "
                 f"with the arm straight, {over - P.HOOK_PRELOAD:.1f} home, {held:.2f} after {P.HOOK_FLOAT:g} of float "
                 f"and 0.1 of print error (need {P.HOOK_HELD:g}); {P.HOOK_ROOM:g} behind its arm, which bends "
                 f"{over + 0.1:.1f} going in")
    if held < P.HOOK_HELD - 1e-9 or P.HOOK_ROOM < over + 0.1 + 0.5 - 1e-9:
        fails.append(f"the one hook: {held:.2f} of overlap left after the float, print error and preload (need "
                     f"{P.HOOK_HELD}), or {P.HOOK_ROOM} behind its arm for {over + 0.1:.1f} of bend and 0.5 open")
    tick("cap roof, pocket, plate cutouts, hook (inline)")
    # each spigot seats in its socket: nothing of one inside the other
    # (stage 2's hooks sat 0.7 below their groove; seen to fail before the fix)
    st = stem()[0]
    hp = head()
    for other, what in ((hp[0], "the head body"), (hp[1], "the head lid"), (plate()[0], "the switch plate")):
        v = vol(st & other)
        if v > 0.01:
            fails.append(f"the stem and {what} overlap {v:.2f} mm3: a spigot cannot seat")
    tick("stem overlaps (inline)")
    hf, hn = timed("head_checks", head_checks)
    fails += hf
    notes += hn
    # the stem is solid under its tilted top all round the spigot's foot, so
    # the spigot and the head's floor sit on it (scb-j1e: the front of the
    # top was the head flare loft's flat end, up to 0.9 under the plane)
    v = stem_top_gap(st)
    notes.append(f"the stem under its tilted top, round the spigot: {v:.3f} mm3 missing")
    if v > 0.01:
        fails.append(f"the stem's tilted top is not flat round the spigot: {v:.2f} mm3 missing under it")
    # the foot's wall over its socket (scb-ah0: the flare is squeezed down
    # onto it), and the caps at rest clear the real stem, not just the pole
    w = foot_wall()
    notes.append(f"the stem's foot: pole to z {POLE_TOP:.2f}, flare {P.STEM_FLARE_H:g} to the neck at z "
                 f"{POLE_TOP + P.STEM_FLARE_H:.2f}; socket {P.STEM_SPIGOT_L:.1f} deep, its roof to z "
                 f"{PLATE_TOP + P.STEM_SPIGOT_L + 0.5 + P.SPIGOT_R + P.FIT - P.CABLE_BORE / 2:.2f}; least wall {w:.2f}")
    if w < P.SLEEVE_WALL - 1e-6:
        fails.append(f"the stem's foot is {w:.2f} thick over its socket (need {P.SLEEVE_WALL})")
    cs0 = min(clearance(cap(k), st) for k in range(4))
    notes.append(f"caps at rest to the stem: {cs0:.2f} at the least")
    if cs0 < P.CAP_CLEAR - 1e-6:
        fails.append(f"a cap at rest comes {cs0:.2f} from the stem (need {P.CAP_CLEAR})")
    # the bore is open end to end, in the print file's mesh and the viewer's
    # (scb-j1e: seen to fail on the stage 11 stem, a half moon and a triangle)
    for pf, what in ((True, "print file"), (False, "viewer")):
        n, blocked = bore_blocked(st, pf)
        notes.append(f"the stem's bore, {what}'s mesh: {n - len(blocked)} of {n} rays pass "
                     f"(r {P.CABLE_BORE / 2 - 0.3:.1f}, bent {P.HEAD_TILT / 2:g} degrees at each side of the mitre)")
        for p0, hit in blocked[:3]:
            fails.append(f"the stem's bore is closed in the {what}'s mesh: a ray from {p0} meets a triangle at {hit}")
    tick("stem top, foot wall, caps to stem, bore rays (inline)")
    # stage 15: the corbels and the plate's snaps against the
    # LED strip's path (scb-fob, scb-8ag), and the strip end to end (scb-1xy)
    b, ld, pl = base()[0], lid()[0], plate()[0]
    for name_, fn_ in (("corbel_checks", lambda: corbel_checks(b, ld)),
                       ("led_checks", lambda: led_checks(st, b, pl, ld)),
                       ("ring_checks", lambda: ring_checks(b)), ("ballast_checks", lambda: ballast_checks(b, ld)),
                       ("base_snap_checks", lambda: base_snap_checks(b, ld)),
                       ("plate_hook_checks", lambda: plate_hook_checks(b, pl)),
                       ("stem_joint_checks", lambda: stem_joint_checks(b, ld, pl, st)),
                       ("lead_checks", lambda: lead_checks(b, pl, st, ld) if LEAD_ROUTES else ([], [])),
                       ("arrow_checks", lambda: arrow_checks(fast))):
        f_, n_ = timed(name_, fn_)
        fails += f_
        notes += n_
    if fast:
        return fails, notes
    f_, n_ = timed("switch_turn_checks", lambda: switch_turn_checks(b, pl, ld))
    fails += f_
    notes += n_
    f_, n_ = timed("plate_back_checks", lambda: plate_back_checks(b, pl))
    fails += f_
    notes += n_
    f_, n_ = timed("stab_checks", stab_checks)
    fails += f_
    notes += n_
    # each cap clears its neighbours, the pole and the lip all through its
    # travel, and never runs into the base (the plate's stop rib stops it at REST_GAP)
    cs = [cap(k) for k in range(4)]
    pole = Cylinder(P.POLE_R, POLE_TOP - PLATE_TOP).moved(Pos(0, 0, (POLE_TOP + PLATE_TOP) / 2))
    lip_ = base()[0] & Box(200, 200, 20).moved(Pos(0, 0, RIM_Z + 10.01))  # the lip above the rim
    b = base()[0]
    least = {}
    b_top = b & Box(200, 200, 16).moved(Pos(0, 0, RIM_Z))                # the base near the caps
    for t in (0.0, 0.75, 1.5, 2.25, P.REST_GAP - 0.01):
        moved = cs[0].moved(Pos(0, 0, -t))
        for other, what in ((cs[1], "cap 2"), (cs[3], "cap 4"), (pole, "the pole"), (lip_, "the lip")):
            d = clearance(moved, other)
            least[what] = min(least.get(what, 99.0), d)
            if d < P.CAP_CLEAR - 1e-6:
                fails.append(f"cap 1 pressed {t:.1f} comes {d:.2f} from {what} (need {P.CAP_CLEAR})")
        if vol(moved & b_top) > 0.001:
            fails.append(f"cap 1 pressed {t:.1f} runs into the base shell ({vol(moved & b_top):.2f} mm3)")
        hous = switch_dummies(press=t, stems=False)
        for hpart in hous[:2]:
            if vol(moved & hpart) > 0.001:
                fails.append(f"cap 1 pressed {t:.1f} hits {hpart.label}")
            d = clearance(moved, hpart)
            least[hpart.label.split(" (")[0] + " housing"] = min(least.get(hpart.label.split(" (")[0] + " housing", 99.0), d)
        # the collar and cross go down with the cap: nothing of the cap inside
        # them, with the collar's 7.9 either way (stage 9: not recorded which)
        for turn in (0.0, 90.0):
            mv = bk_moving(t, turn).moved(Pos(0, P.SW_R, PLATE_TOP)).moved(cap_frame(0))
            if vol(moved & mv) > 0.001:
                fails.append(f"cap 1 pressed {t:.1f} runs into switch 1's collar or cross (collar turned {turn:g})")
    # the stop rib (stage 11): the cap lands on it at REST_GAP, not before,
    # with a real bearing, and it keeps CAP_CLEAR from every housing on the plate
    ribs = stop_ribs()
    v_before = vol(cs[0].moved(Pos(0, 0, -(P.REST_GAP - 0.01))) & ribs)
    land = cs[0].moved(Pos(0, 0, -(P.REST_GAP + 0.2))) & ribs
    bearing = vol(land) / 0.2
    notes.append(f"stop rib: cap 1 lands on it at {P.REST_GAP:g} with {bearing:.0f} mm2 of bearing "
                 f"(touching {v_before:.3f} mm3 before)")
    if v_before > 0.001:
        fails.append(f"stop rib: cap 1 hits it before full travel ({v_before:.2f} mm3)")
    if bearing < 30:
        fails.append(f"stop rib: cap 1 lands on only {bearing:.0f} mm2 of it (need 30)")
    for d_ in switch_dummies(stems=False):
        g = clearance(ribs, d_)
        least["the stop rib to " + d_.label.split(" (")[0]] = g
        if g < P.CAP_CLEAR - 1e-6:
            fails.append(f"stop rib: it comes {g:.2f} from {d_.label} (need {P.CAP_CLEAR})")
    tick("cap 1 travel clearances, stop rib (inline)")
    for fn in (cap_gap_gate, cap_flat_ceilings, socket_checks):
        f_, n_ = timed(fn.__name__, fn)
        fails += f_
        notes += n_
    notes.append("least gap over the travel (0 to 3, 5 steps): " +", ".join(f"{w} {d:.2f}" for w, d in least.items()))
    tick("least-gap notes")
    # nothing below the plate hits the base, the board or the plate's neighbours
    # (scb-1k8: against the real RevA, every part where it is; each pair only
    # where their boxes meet, so 139 parts stay quick)
    pcb = ref_pcb()
    for d_ in switch_dummies(stems=False):
        if vol(d_ & b) > 0.01:
            fails.append(f"{d_.label} hits the base shell ({vol(d_ & b):.1f} mm3)")
        for p_ in pcb:
            if near(d_, p_) and vol(d_ & p_) > 0.01:
                fails.append(f"{d_.label} hits {p_.label} ({vol(d_ & p_):.1f} mm3)")
    for p_ in pcb:
        if near(p_, b) and vol(p_ & b) > 0.01:
            fails.append(f"{p_.label} hits the base shell ({vol(p_ & b):.2f} mm3)")
    pl = plate()[0]
    for p_ in pcb:
        if near(p_, pl) and vol(p_ & pl) > 0.01:
            fails.append(f"{p_.label} hits the switch plate")
    ld_ = lid()[0]
    v = vol((ld_ - base_lid_hooks()) & b)          # stage 19: the hooks press the catches by design (base_snap_checks)
    notes.append(f"the lid inside the base, its hooks aside: {v:.3f} mm3 of one in the other")
    if v > 0.01:
        fails.append(f"the lid and the base overlap {v:.2f} mm3 (its lip, arms or the base's catches)")
    tick("parts below the plate against base, board and plate")
    # the board goes in from below on the lid (scb-1k8): each part swept up
    # from 30 under its place meets nothing of the base, J12's nose included
    # (it sits in the wall, which leans in over it)
    lb = base_lid_arms()                           # stage 19: the snaps' arms, where the magnets' bosses were
    for r_, body_, s in pcb_parts():
        # the part and its footprint drawn 30 down (a turned part keeps its own
        # outline; an electrolytic's base covers its can)
        sweep = s + extrude(s.faces().sort_by(Axis.Z)[0], 30, dir=(0, 0, -1))
        if near(sweep, b) and vol(sweep & b) > 0.01:
            fails.append(f"board: {r_} cannot go in from below, it meets the base ({vol(sweep & b):.2f} mm3)")
        if near(s, lb, 1.0) and clearance(s, lb) < 1.0:
            fails.append(f"board: {r_} comes {clearance(s, lb):.2f} from a snap arm of the lid (need 1.0)")
    gb = min(clearance(ref_pcb()[0], lb), 99)
    notes.append(f"the lid's snap arms to the board: {gb:.2f}")
    if gb < 1.0:
        fails.append(f"a snap arm of the lid comes {gb:.2f} from the board (need 1.0)")
    for name, (xc, w, z0, z_sh, z_t) in port_openings().items():
        notes.append(f"{name} opening: {w:.1f} wide at x {xc:.2f}, z {z0:.2f} to {z_sh:.2f}, its 45 degree roof "
                     f"to a {P.PORT_TOP_FLAT:g} flat at z {z_t:.2f}")
    tick("board sweeps from below, snap arms, port notes")
    f_, n_ = timed("tip_check", tip_check)
    fails += f_
    notes += n_
    # the plate drops in square from above the lip to its seat (stage 5
    # found it 90.3 along y through a rim opening of 89.0). Stage 21: less its
    # notches outside the snap arms, where the lintels pass through it (its
    # hooks bend past them: plate_hook_checks)
    c_top = lip_top(lip_rs()[0])
    drop = extrude(Plane.XY.offset(PLATE_BOT + 0.01) * oval(*plate_outline()), c_top + 2 - PLATE_BOT)
    a_out = plate_hook_sizes()[1]
    for ang in CORBEL_ANGLES:
        ends = [root for a_, sd, mid, tip, root, post in plate_hook_at() if a_ == ang]
        drop -= arc_band(min(ends), max(ends), a_out, 60.0, PLATE_BOT, c_top + 3)
    v = vol(drop & b)
    notes.append(f"the plate's outline, less its notches outside the snap arms, swept from its seat up past the "
                 f"lip meets the base: {v:.2f} mm3")
    if v > 0.01:
        fails.append(f"the plate cannot drop in square: its outline swept up from its seat meets the base ({v:.1f} mm3)")
    tick("the plate drops in square, notches aside")
    # (stage 18: the rocker's clash check against the board, the keys and the
    # plate is RETIRED with the rocker's place on the base, scb-d5u)
    return fails, notes


def base_snap_checks(b, ld):
    """Stage 19 (scb-yx3): the base's lid's snaps, checked as 17c's head
    lid's. Home, each hook presses its catch by the preload; pulled down 0.5
    unbent, each is held. Its hooks aside, the lid goes straight up into the
    base clear of it, and each arm's room to bend in (HOOK_PROUD - HOOK_FIT
    + 0.1 behind it) is clear of the lid and of the base all the way in. The
    key: turned any half degree from its place, some catch lands on the lid's
    lip (by the gaps' angles, and by the solids one degree each way). The
    slots keep 1.0 from the feet's recesses and the arms LEAD_GAP from the
    leads; strain and forces as 17c's; the pry notch. Returns (fails, notes)."""
    fails = []
    hooks = base_lid_hooks()
    ring = Cylinder(70, 20).moved(Pos(0, 0, 8)) - Cylinder(40, 30).moved(Pos(0, 0, 8))   # the rim, where the snaps are
    b_low = b & ring & Box(200, 200, 8.0).moved(Pos(0, 0, P.LID_FLOOR + 4.0))
    plain = (ld - hooks) & ring
    held = vol(hooks & b_low)
    pulled = vol(hooks.moved(Pos(0, 0, -0.5)) & b_low)
    n = len(P.BASE_SNAP_ANGLES)
    bite = n * P.HOOK_W * P.HOOK_PROUD * P.HOOK_PRELOAD             # 17c's measure, the faces parallel
    dzs = (0.0, 0.5, 1.0, 2.0, 3.5, 6.0)
    worst = max(vol(plain.moved(Pos(0, 0, -dz)) & b_low) for dz in dzs)
    bend = P.HOOK_PROUD - P.HOOK_FIT + 0.1
    room = None
    for ang, sd, ph, tip, root, post, end in base_snap_at():
        r_ = arc_band(root, tip, lambda t: arm_out(t) - P.HOOK_T - bend, lambda t: arm_out(t) - P.HOOK_T - 0.01,
                      0.0, P.BASE_SNAP_TOP)
        room = r_ if room is None else room + r_
    in_lid = vol(room & ld)
    in_base = max(vol(room.moved(Pos(0, 0, -dz)) & b_low) for dz in dzs)
    if not 0.5 * bite < held < 1.5 * bite or pulled < held + 0.1 or worst > 0.01 or in_lid > 0.001 or in_base > 0.001:
        fails.append(f"the base's lid's snaps: home the hooks press {held:.3f} mm3 (about {bite:.2f}), pulled down "
                     f"0.5 {pulled:.3f}; going on the lid meets the base {worst:.3f} mm3; each arm's room to bend has "
                     f"{in_lid:.3f} mm3 of the lid and {in_base:.3f} of the base in it")
    # the key: each catch fits its gap in the lip at its arm, FIT from the gap's tip end, and
    # lands on the lip at any other turn
    snaps = base_snap_at()
    gaps = [(min(root, end), max(root, end)) for ang, sd, ph, tip, root, post, end in snaps]
    cw = [(ph - P.BASE_CATCH[0] / 2 / catch_r(ph), ph + P.BASE_CATCH[0] / 2 / catch_r(ph)) for _, _, ph, *_ in snaps]

    def fits(d):
        return all(any((c0 - g0 - d) % (2 * math.pi) <= (g1 - g0) - (c1 - c0) + 1e-9 for g0, g1 in gaps)
                   for c0, c1 in cw)
    wrong = [k / 2 for k in range(1, 720) if fits(math.radians(k / 2))]
    if not fits(0.0):
        fails.append("the base's lid's key: a catch does not fit its gap in the lip")
    if wrong:
        fails.append(f"the base's lid's key: it also goes on turned {wrong[:5]} degrees")
    turned = min(vol(plain.moved(Rot(0, 0, d)) & b_low) for d in (-1.0, 1.0))
    if turned < 0.01:
        fails.append(f"the base's lid's key: turned a degree, its lip meets the catches by only {turned:.3f} mm3")
    # the slots to the feet's recesses, the arms to the leads
    slots, _ = base_snap_rooms()
    gf = min(clearance(slots, Cylinder(P.FOOT[0] / 2 + 0.2, P.FOOT_RECESS).moved(Pos(*foot_xy(a), P.FOOT_RECESS / 2)))
             for a in P.FOOT_ANGLES)
    if gf < 1.0:
        fails.append(f"the base's lid: a snap's slot comes {gf:.2f} from a foot's recess (need 1.0)")
    arms = base_lid_arms()
    gl = min([clearance(arms, s) for _, ref, s in lead_solids() if ref] + [99.0])
    if gl < LEAD_GAP:
        fails.append(f"the base's lid: a snap arm comes {gl:.2f} from a lead (need {LEAD_GAP})")
    # strain and forces (the arm HOOK_T x BASE_SNAP_TOP all along); the hold against the lid,
    # the board and the heaviest filler hanging from it
    s_, k_, p_, pull, push, home = hook_forces(lambda s: P.BASE_SNAP_TOP)
    if s_ > P.SNAP_STRAIN_MAX:
        fails.append(f"the base's lid's snaps: {100 * s_:.2f}% strain going on (limit {100 * P.SNAP_STRAIN_MAX:.1f}%)")
    m_lid = ld.volume * P.PLA_DENSITY * P.PRINT_SOLID / 1000.0
    m_fill = ballast_solids()[0].volume * max(P.BALLAST_FILLS.values()) / 1000.0
    hang = (m_lid + P.BOARD_MASS + m_fill) / 1000.0 * 9.81
    if n * pull < 5 * hang:
        fails.append(f"the base's lid's snaps: {n * pull:.0f} N to pull off, under 5 x the {hang:.1f} N hanging on them")
    # the pry notch: through the rim under the base's foot, past the wall's inside, with lid under it
    w, d, a = P.BASE_PRY
    pn = base_pry_notch()
    reach = wall_r(P.LID_FLOOR, math.radians(a)) - pn.moved(Rot(0, 0, -a)).bounding_box().min.X
    under = P.LID_FLOOR - d
    if vol(pn & ld) > 0.001 or under < 0.4 - 1e-6 or reach < 0.05:
        fails.append(f"the base's lid's pry notch: {vol(pn & ld):.3f} mm3 of lid left in it, {under:.2f} of lid "
                     f"under it, or it stops {-reach:.2f} short of the wall's inside")
    z_g, h0, z_lead = base_snap_heights()
    notes = [f"the base's lid (stage 19, scb-yx3): {n} snaps at {', '.join(f'{a_:g}' for a_ in P.BASE_SNAP_ANGLES)} "
             f"degrees, the one hook (stage 21: HOOK_ARM {P.HOOK_ARM:g}, HOOK_T {P.HOOK_T:g}, HOOK_PROUD "
             f"{P.HOOK_PROUD:g}, HOOK_W {P.HOOK_W:g}) in its lip, each standing on the bed to z {P.BASE_SNAP_TOP:g} "
             f"in its slot, its hook z {h0:.2f} to {z_lead:.2f} over a catch on the base's wall (its face to z "
             f"{z_g:.2f}, then 45 degrees); home the hooks press the catches {held:.3f} mm3 (the "
             f"{P.HOOK_PRELOAD:g} preload, {n * home:.1f} N pulling the lid up onto the base's foot: no rattle), "
             f"pulled down 0.5 unbent {pulled:.3f}: held. Going on, the lid meets the base {worst:.3f} mm3 and each "
             f"arm's room to bend in ({bend:.1f}) {in_base:.3f}. Each arm bends {P.HOOK_PROUD - P.HOOK_FIT:.1f}, "
             f"{100 * s_:.2f}% strain with the catch 0.1 tight (limit {100 * P.SNAP_STRAIN_MAX:.1f}%); "
             f"about {p_:.0f} N at its hook's near end ({k_:.0f} N/mm, SNAP_E {P.SNAP_E / 1000:g} GPa [estimate]), "
             f"so about "
             f"{pull:.0f} N a hook to pull off (45 degree faces, friction {P.SNAP_MU:g} [estimate]), {n * pull:.0f} N "
             f"pulled straight, against {hang:.1f} N of lid, board and {m_fill:.0f} g of the heaviest filler hanging "
             f"when it is lifted by the head ({n * pull / hang:.0f} times); {push:.0f} N a hook to push on (30 degree "
             f"lead-in), {n * push:.0f} N in all",
             f"the base's lid's key: the catches fit the lip's gaps in one turn only (checked every half degree; "
             f"turned 1 degree its lip meets them by {turned:.2f} mm3); the slots keep {gf:.2f} from the feet's "
             f"recesses, the arms {gl:.2f} from the leads; the pry notch {w:g} wide and {d:g} deep at {a:g} "
             f"degrees, {under:.2f} of lid under it"]
    return fails, notes


def plate_collar_checks(pl):
    """Joint F (scb-ln4). Continuous stock under both slits, but a clear
    way out through the collar above it, even at each lowest step."""
    r, h = P.SPIGOT_R, P.SNAP_FLOOR
    band = Cylinder(r + P.PLATE_COLLAR_LAND, h) - Cylinder(r, h + 1)
    missing = vol(band.moved(Pos(0, 0, PLATE_TOP + h / 2)) - pl)
    fails = []
    if missing > 0.01:
        fails.append(f"joint F: {missing:.2f} mm3 missing under the switch plate's collar")
    pitch = P.SNAP_ARC / math.ceil(P.SNAP_ARC / 0.4 - 1e-6)
    for angle in P.SNAP_ANGLES:
        first = angle - math.degrees((P.SNAP_ARC + P.SNAP_END - pitch) / (2 * r))
        span = P.PLATE_COLLAR_LAND + P.PLATE_COLLAR_H + P.PLATE_COLLAR_BLEND
        probe = Box(span, pitch / 2, P.SNAP_SLIT - 0.02).moved(
            Pos(r + span / 2, 0, PLATE_TOP + h + P.SNAP_SLIT / 2)).moved(Rot(0, 0, first))
        if vol(probe & pl) > 0.001:
            fails.append(f"joint F: the collar blocks the {angle:g} degree arm's first slit step")
    return fails


def stem_joint_checks(b, ld, pl, st):
    """Stage 21 (scb-z2i): each stem joint comes apart with a firm pull. Its
    two hooks' release faces (STEM_RELEASE) slide over their groove's cone
    floor with the arm bent its overlap (SNAP_HOOK - FIT), friction SNAP_MU;
    the pull must pass 5 times the weight below the joint with the unit
    lifted by its head: for joint 1 the base, its lid, the board, the plate,
    the caps, the keys and the heaviest ballast filler; for joint 2 the stem
    too. Pushing in, the hooks' 45 degree lead-ins. Returns (fails, notes)."""
    fails = plate_collar_checks(pl)
    g_mm3 = P.PLA_DENSITY * P.PRINT_SOLID / 1000.0
    m1 = (b.volume + ld.volume + pl.volume + sum(c_.volume for c_ in caps())) * g_mm3 + P.BOARD_MASS + \
        4 * P.KEY_MASS + ballast_solids()[0].volume * max(P.BALLAST_FILLS.values()) / 1000.0
    m2 = m1 + st.volume * g_mm3
    a0, a1 = stem_hook_span()
    k, f, _ = beam(a0, P.SNAP_T, lambda s_: P.SNAP_H + P.SNAP_ARC - s_, P.SNAP_HOOK - P.FIT)
    push = 2 * f * slide(45.0)
    out = []
    for j, (back, m) in enumerate(zip(P.STEM_RELEASE, (m1, m2)), 1):
        pull = 2 * f * slide(back)
        W = m / 1000.0 * 9.81
        out.append(f"joint {j}: {back:g} degree faces, {pull:.0f} N to pull apart, {pull / W:.1f} times the "
                   f"{m:.0f} g ({W:.1f} N) below it")
        if pull < 5 * W:
            fails.append(f"the stem's joint {j} pulls apart at {pull:.0f} N, under 5 times the {W:.1f} N below it")
    notes = [f"the stem's joints come apart (stage 21, scb-z2i): each arm {k:.0f} N/mm at its hook's near end, "
             f"{f:.1f} N bent its {P.SNAP_HOOK - P.FIT:.1f} overlap; " + "; ".join(out) + f"; {push:.0f} N to push "
             f"either together (45 degree lead-ins)"]
    return fails, notes


def plate_hook_checks(b, pl):
    """Stage 21 (scb-aeh): the plate's six snaps. Home, its hooks are clear of
    the base, HOOK_FIT under their lintels; lifted HOOK_FIT + 0.1, they meet
    them: held. Its hooks and back tongues aside (the back goes in tilted,
    plate_back_checks), the plate comes straight down its last 4.0 clear of
    the base. Each arm's room to bend in is clear of the plate and the base,
    the slots keep 2.0 of plate from every key cutout, and the caps pressed
    home and the switches keep CAP_CLEAR from the arms and the catches. The
    plate bears on each corbel's top. Strain, push and hold. Returns (fails,
    notes)."""
    fails = []
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    hooks = plate_hooks_only()
    plain = pl - hooks - plate_tongues()
    rest = vol(hooks & b)
    held = vol(hooks.moved(Pos(0, 0, P.HOOK_FIT + 0.1)) & b)
    want = len(plate_hook_at()) * P.HOOK_W * (a_out + P.HOOK_PROUD - r_c) * 0.1
    down = max(vol(plain.moved(Pos(0, 0, dz)) & b) for dz in (0.5, 1.0, 2.0, 3.0, 4.0))
    bend = P.HOOK_PROUD - P.HOOK_FIT + 0.1
    room = None
    for ang, sd, mid, tip, root, post in plate_hook_at():
        r_ = arc_band(root, tip, a_out - P.HOOK_T - bend, a_out - P.HOOK_T - 0.01, PLATE_BOT, P.PLATE_ARM_TOP)
        room = r_ if room is None else room + r_
    in_room = vol(room & pl) + vol(room & b)
    cuts = None
    for k in range(4):
        c_ = key_cutouts(k, 1.0, PLATE_TOP - 0.5)
        cuts = c_ if cuts is None else cuts + c_
    web = clearance(plate_arm_slots(), cuts)
    arms, cat = plate_arms(), plate_catches()
    capg = min(clearance(a_, c_) for a_ in (arms, cat) for c_ in caps(P.REST_GAP))
    swg = min(clearance(arms, d_) for d_ in switch_dummies(stems=False))
    bear = []
    for ang in CORBEL_ANGLES:
        x, y = corbel_xy(ang)
        w_ = Box(12, 12, 2).moved(Rot(0, 0, ang)).moved(Pos(x, y, PLATE_BOT))
        bear.append(vol(pl.moved(Pos(0, 0, -0.05)) & b & w_) / 0.05)
    if rest > 0.001 or held < 0.8 * want or down > 0.01 or in_room > 0.001 or web < 2.0 or \
            capg < P.CAP_CLEAR - 1e-3 or swg < P.CAP_CLEAR - 1e-3 or min(bear) < 10.0:
        fails.append(f"the plate's snaps: home its hooks are in the base {rest:.3f} mm3; lifted "
                     f"{P.HOOK_FIT + 0.1:.1f} they meet their lintels {held:.3f} (want {want:.2f}); hooks aside, "
                     f"coming down (its tongues aside) it meets the base {down:.3f}; an arm's room to bend {in_room:.3f}; the slots "
                     f"keep {web:.2f} of plate from a key cutout (need 2.0); the caps pressed home come {capg:.2f} "
                     f"from the arms or catches and the switches {swg:.2f} from the arms (need {P.CAP_CLEAR}); "
                     f"it bears on the corbels over " + ", ".join(f"{a_:.0f}" for a_ in bear) + " mm2 (need 10)")
    h = P.PLATE_ARM_TOP - PLATE_BOT
    s_, k_, f_, _, push, _ = hook_forces(lambda s: h, back=90.0)
    lever = P.HOOK_ARM - P.HOOK_W / 2
    hold = P.SNAP_STRAIN_MAX * P.SNAP_E * P.HOOK_T * h * h / (6 * lever)
    n = len(plate_hook_at())
    if s_ > P.SNAP_STRAIN_MAX:
        fails.append(f"the plate's snaps: {100 * s_:.2f}% strain going in (limit {100 * P.SNAP_STRAIN_MAX:.1f}%)")
    if 4 * hold < 5 * 20.0:
        fails.append(f"the plate's snaps: the four beside a key hold {4 * hold:.0f} N, under 5 x a 20 N cap pull")
    notes = [f"the plate's snaps (stage 21, scb-aeh): {n} of the one hook, two at each corbel ("
             + ", ".join(f"{a_:g}" for a_ in CORBEL_ANGLES) + f" degrees), tip to tip either side of the split, "
             f"on arms {h:.2f} tall standing on the bed; their tops square under lintels at z {z_c:g} on the base "
             f"wall (r {r_c:g} out), stood on the wall at the sides and on a 45 degree underside at the front, "
             f"clear of the strip's way in. Home the hooks are {rest:.3f} mm3 in the base, {P.HOOK_FIT:g} under "
             f"their lintels; lifted {P.HOOK_FIT + 0.1:.1f} they meet them {held:.3f}: held. Hooks aside, the "
             f"plate (its tongues aside) comes down its last 4.0 meeting the base {down:.3f}; each arm's room ({bend:.1f}) {in_room:.3f}; "
             f"{web:.2f} of plate from a slot to a key cutout; the caps pressed home {capg:.2f} from the arms and "
             f"catches, the switches {swg:.2f}; it bears on the corbels over " + ", ".join(f"{a_:.0f}" for a_ in bear)
             + f" mm2. Each arm bends {P.HOOK_PROUD - P.HOOK_FIT:.1f}, {100 * s_:.2f}% strain with the lintel 0.1 "
             f"tight; about {f_:.1f} N at its hook's near end ({k_:.1f} N/mm), so {push:.0f} N a hook to press the "
             f"plate home ({2 * push:.0f} N at a corbel, {n * push:.0f} N all six), and about {f_:.0f} N to push "
             f"an arm in to free it. Square tops: each holds until its arm, bent upwards from its root, reaches "
             f"{100 * P.SNAP_STRAIN_MAX:.1f}% strain: {hold:.0f} N a hook, {4 * hold:.0f} N for the four beside one "
             f"key (5 x a 20 N cap pull is 100), {n * hold:.0f} N all six"]
    return fails, notes


def plate_back_checks(b, pl):
    """scb-gz3: the plate's back tongues. At rest they are clear of the base;
    lifted FIT + 0.1, or dropped PLATE_TONGUE_DROP + 0.1, they meet their
    slots, so the back is held both ways; the plate tilts in about the slots'
    mouths, front up to TILT_IN degrees, clear of the base all the way; and at
    TILT_IN, pulled forward out of the slots, it goes down past the lip clear.
    Each slot keeps SLOT_WALL of the base wall outside it. Returns (fails, notes)."""
    TILT_IN, SLOT_WALL = 10, 1.0
    fails = []
    tg = plate_tongues()
    rest = vol(pl & b)
    pl = pl - plate_hooks_only()            # stage 21: the hooks ride their lintels (plate_hook_checks)
    up = vol(tg.moved(Pos(0, 0, P.FIT + 0.1)) & b)
    down = vol(tg.moved(Pos(0, 0, -(P.PLATE_TONGUE_DROP + 0.1))) & b)
    if rest > 0.01 or up < 0.01 or down < 0.01:
        fails.append(f"the plate's back tongues: {rest:.2f} mm3 in the base at rest, or not held lifted "
                     f"({up:.2f}) or dropped ({down:.2f})")
    worst = (0.0, 0)
    for d in list(range(1, TILT_IN, 2)) + [TILT_IN]:
        worst = max(worst, (vol(plate_tilt(pl, d) & b), d))
    if worst[0] > 0.01:
        fails.append(f"the plate cannot tilt in on its back tongues: at {worst[1]} degrees it meets the base "
                     f"({worst[0]:.2f} mm3)")
    w, reach, t = P.PLATE_TONGUE
    back = math.radians(270.0 + P.SPLIT_TURN)
    out = reach + P.FIT + 0.1
    lowered = plate_tilt(pl, TILT_IN).moved(Pos(-out * math.cos(back), -out * math.sin(back), 0))
    c_top = lip_top(lip_rs()[0])
    drop = max((vol(lowered.moved(Pos(0, 0, k)) & b), k) for k in range(0, int(c_top - PLATE_BOT) + 8))
    if drop[0] > 0.01:
        fails.append(f"the plate cannot go down tilted {TILT_IN} degrees: {drop[1]} above its place it meets "
                     f"the base ({drop[0]:.2f} mm3)")
    sl = plate_slots().bounding_box()
    least = min(outside_r(z, math.radians(a + da)) - (ell_r(plate_outline(), math.radians(a)) + reach + P.FIT)
                for a in tongue_angles() for da in (-6, 0, 6) for z in (sl.min.Z, sl.max.Z))
    if least < SLOT_WALL:
        fails.append(f"the plate's tongue slots leave {least:.2f} of base wall outside them (need {SLOT_WALL})")
    notes = [f"the plate's back (scb-gz3): tongues {w:g} x {reach:g} x {t:g} at "
             f"{', '.join(f'{a:g}' for a in tongue_angles())} degrees in slots in the base wall, held "
             f"{P.FIT:g} up and {P.PLATE_TONGUE_DROP:g} down; it tilts in to {TILT_IN} degrees clear "
             f"(worst {worst[0]:.2f} mm3) and goes down tilted clear ({drop[0]:.2f}); {least:.2f} of wall outside "
             f"the slots"]
    return fails, notes


LEAD_GAP = 0.2     # [decision] a lead's route from anything it is not soldered or plugged to


def plug_parts():
    """The mated plugs as named parts, for the viewer and the checks."""
    return [named(s_, f"Plug {ref} ({'PHR' if PLUGS[ref][0] == 'PH' else 'XHP'}-{PLUGS[ref][1]}, mated)", "comp")
            for ref, (s_, _) in mated_plugs().items()]


def lead_checks(b, pl, st, ld):
    """Stage 18 (scb-da8): every lead group's route in the base keeps
    LEAD_GAP from the base, plate, stem, lid, the board's parts, the plugs,
    the switches and the strips, but what it is plugged or soldered to (its
    own header and plug; a key's own switch, at its pins; the link's and
    J7's strip ends); no two groups meet; and the room each XH plug leaves
    under the plate for its leads to bend over. Returns (fails, notes)."""
    fails, notes = [], []
    lp = led_path()
    others = [(b, "the base"), (pl, "the switch plate"), (st, "the stem"), (ld, "the lid")] + \
        [(p_, p_.label) for p_ in ref_pcb()] + [(p_, p_.label) for p_ in plug_parts()] + \
        [(d_, d_.label) for d_ in switch_dummies(stems=False)] + [(lp[0], lp[0].label), (lp[1], lp[1].label)]
    sols = lead_solids()
    paths = base_lead_paths()
    least = []
    for (what, ref, sol), rname in zip(sols, paths):
        name = ref or "link"
        skip = []
        if ref:
            skip.append(f"{ref} ")
        if ref in KEY_PLUG:
            skip.append(f"Key switch {KEY_PLUG.index(ref) + 1} ")
        if name in ("link", "J7"):
            skip.append("LED strip base channel")
        if name == "link":
            skip.append("LED strip up the stem")
        gs = []
        for o, w in others:
            if any(k in w for k in skip):
                continue
            if not near(sol, o, LEAD_GAP + 0.5):
                continue
            g = clearance(sol, o)
            gs.append((g, w))
            if g < LEAD_GAP - 1e-3:
                fails.append(f"leads: {what} come {g:.2f} from {w} (need {LEAD_GAP})")
        gs.sort()
        least.append(f"{rname} {gs[0][0]:.2f} ({gs[0][1]})" if gs else f"{rname} -")
    for i in range(len(sols)):
        for j in range(i + 1, len(sols)):
            v = vol(sols[i][2] & sols[j][2])
            if v > 0.001:
                fails.append(f"leads: {sols[i][0]} and {sols[j][0]} meet ({v:.2f} mm3)")
    room = PLATE_BOT - BOARD_TOP - P.XH_MATED_H
    notes.append(f"plugs (scb-da8): mated XH plugs stand {P.XH_MATED_H:g} over the board (J8's PH {P.PH_MATED_H:g}), "
                 f"{room:.2f} under the plate: each plug's leads come straight up out of it and lie over "
                 f"under the plate, bent inside about {room - 2 * P.WIRE_OD:.2f} ({(room - 2 * P.WIRE_OD) / P.WIRE_OD:.1f} "
                 f"x a lead), then go down to where there is room")
    notes.append("leads' least gaps: " + "; ".join(least))
    lens = []
    for name, (ref, n, lines, ls) in paths.items():
        to = "the stem strip" if name == "link" else PLUGS[ref][2]
        lens.append(f"{name} to {to}: {n} x {max(ls):.0f}" + (" (to the bore's mouth)" if ref in ("J2", "J8", "J9") else ""))
    notes.append(f"leads' lengths in the base (cut each {LEAD_SERVICE:g} longer, so the lid comes down to unplug it): "
                 + "; ".join(lens))
    return fails, notes


def board_hold_checks():
    """Stage 21 (scb-aeh): the board on its pegs, held by the lid's four
    hooks. Each peg goes through its hole with room round it, and the board
    sits flat on the bosses. Home, the hooks press the board's top edge by
    the preload; lifted 0.5 unbent, each is held. Hooks aside, the board goes
    straight down onto the lid clear of it. Each arm's room to bend out is
    clear of the lid, and each hook keeps 0.5 from every part on the board.
    Strain and forces. Returns (fails, notes)."""
    fails = []
    ld = lid()[0]
    board = ref_pcb()[0]
    parts_ = [s for _, _, s in pcb_parts()]
    arms, _ = board_hooks()
    plain, _ = board_hooks(hooks=False)
    hooks = arms - plain
    pg, _ = pegs()
    holes = vol(pg & board)
    gap = P.PCB_HOLE_D / 2 - P.PEG_D / 2
    sits = vol(ld & board.moved(Pos(0, 0, -0.05)))
    held = vol(hooks & board)
    lifted = vol(hooks & board.moved(Pos(0, 0, 0.5)))
    n = len(P.BOARD_HOOKS)
    bite = n * P.HOOK_W * P.HOOK_PRELOAD ** 2 / 2        # the board's square corner in a 45 degree face
    worst = max(vol((ld - hooks) & board.moved(Pos(0, 0, dz))) for dz in (0.5, 1.0, 2.0, 3.0, 5.0))
    bend = P.HOOK_PROUD - P.HOOK_FIT + 0.1
    room = None
    for kind, a_in, (tip, root, post, end), ph, sd in board_hook_at():
        a_out = a_in + P.HOOK_T
        r_ = board_hook_band(kind, root, tip, a_out + 0.01, a_out + bend, 0.0, P.BOARD_HOOK_TOP)
        room = r_ if room is None else room + r_
    in_lid = vol(room & ld) + vol(room & base()[0])
    near_part = min([clearance(hooks, s) for s in parts_ if near(hooks, s, 1.0)] + [99.0])
    if holes > 0.001 or sits < 0.01 or not 0.3 * bite < held < 2.0 * bite or lifted < held + 0.1 or \
            worst > 0.01 or in_lid > 0.001 or near_part < 0.5:
        fails.append(f"the board's hold: its pegs in the board {holes:.3f} mm3, on the bosses {sits:.3f} (pushed "
                     f"0.05 down); the hooks press it {held:.3f} mm3 (about {bite:.2f}), lifted 0.5 {lifted:.3f}; "
                     f"going on it meets the lid {worst:.3f}; an arm's room to bend has {in_lid:.3f} of the lid or the base; "
                     f"a hook comes {near_part:.2f} from a part (need 0.5)")
    s_, k_, p_, pull, push, home = hook_forces(lambda s: P.BOARD_HOOK_TOP)
    if s_ > P.SNAP_STRAIN_MAX:
        fails.append(f"the board's hooks: {100 * s_:.2f}% strain going on (limit {100 * P.SNAP_STRAIN_MAX:.1f}%)")
    where = ", ".join(f"{at:g} degrees" if kind == "arc" else f"the flat at x {at:+g}" for kind, at, _ in P.BOARD_HOOKS)
    notes = [f"the board (stage 21, scb-aeh): on a peg in each hole, {P.PEG_D:g} in the {P.PCB_HOLE_D:g} hole "
             f"({gap:.3f} a side; Adam's 3.15 after Test prints 10's D and E, scb-4cr), {P.PEG_TIP:g} over the board; held down by "
             f"{n} of the one hook (HOOK_*) on arms {P.BOARD_HOOK_TOP:g} tall, at {where} (board frame): home they "
             f"press its top edge {held:.3f} mm3 ({n * home:.1f} N down onto the bosses: no rattle), lifted 0.5 "
             f"{lifted:.3f}: held; going on, the board meets the lid {worst:.3f}; each arm's room ({bend:.1f}) "
             f"{in_lid:.3f} of the lid or the base; the hooks keep {near_part:.2f} from the board's parts. Each arm bends "
             f"{P.HOOK_PROUD - P.HOOK_FIT:.1f}, {100 * s_:.2f}% strain with the board 0.1 wide; about {p_:.0f} N at "
             f"its hook's near end ({k_:.0f} N/mm), so {push:.0f} N a hook to push the board on ({n * push:.0f} N "
             f"all at once), {pull:.0f} N a hook to pull it off ({n * pull:.0f} N straight up): push each hook "
             f"out with a thumbnail and lift instead"]
    return fails, notes


def ballast_checks(b, ld):
    """Stage 18 (scb-apk): the lid's ballast filler. The fill meets nothing of
    the base, keeps BALLAST_BOARD_CLEAR under the board and LID_RELIEF_MARGIN
    from every pin in plan, ANTENNA_KEEPOUT from the antenna, BALLAST_FLOOR
    of the lid under it (over a foot's recess too), and BALLAST_WALL of wall
    round it. Returns (fails, notes)."""
    fails = []
    fill, raised = ballast_solids()
    v = vol(fill & b)
    if v > 0.001:
        fails.append(f"ballast: the filler in the lid's pockets meets the base ({v:.2f} mm3)")
    board = ref_pcb()[0]
    g = clearance(fill, board)
    if g < P.BALLAST_BOARD_CLEAR - 1e-3:
        fails.append(f"ballast: the filler comes {g:.2f} under the board (need {P.BALLAST_BOARD_CLEAR})")
    pins = min(clearance(fill, pin_field(f, 0.0, BOARD_Z - 10, 10)) for f in P.PCB_PIN_FIELDS.values())
    if pins < P.LID_RELIEF_MARGIN + P.BALLAST_WALL - 0.01:
        fails.append(f"ballast: the filler comes {pins:.2f} from a pin field (need "
                     f"{P.LID_RELIEF_MARGIN + P.BALLAST_WALL:g}: the relief's margin and a wall)")
    x0, y0, x1, y1 = antenna_box()
    ant = Box(x1 - x0, y1 - y0, 1.0).moved(Pos((x0 + x1) / 2, (y0 + y1) / 2, BOARD_TOP + 2.0))
    ga = clearance(fill, ant)
    if ga < P.ANTENNA_KEEPOUT - 0.01:
        fails.append(f"ballast: the filler comes {ga:.2f} from the ESP32's antenna (need {P.ANTENNA_KEEPOUT})")
    bb = fill.bounding_box()
    if bb.min.Z < P.BALLAST_FLOOR - 1e-3:
        fails.append(f"ballast: the pockets' floor is under {P.BALLAST_FLOOR} over the bed")
    for ang in P.FOOT_ANGLES:
        x, y = foot_xy(ang)
        rec = Cylinder(P.FOOT[0] / 2 + 0.2, P.FOOT_RECESS + P.BALLAST_FLOOR - 0.01).moved(
            Pos(x, y, (P.FOOT_RECESS + P.BALLAST_FLOOR) / 2))
        if vol(rec & fill) > 0.001:
            fails.append(f"ballast: a pocket is under {P.BALLAST_FLOOR} over the foot's recess at {ang:g} degrees")
    # walls: from the fill to any air in the lid's lip that is not fill, under
    # the rim, at least BALLAST_WALL
    void, wall = ballast_faces()
    a, b_ = ell_ab(ballast_top())
    lip = WALL + 2 * P.FIT + 2.0
    z0, z1 = P.LID_FLOOR + 0.2, ballast_top() - 0.2
    air = extrude(Plane.XY.offset(z0) * oval(a - lip, b_ - lip), z1 - z0) - ld - fill
    thin = clearance(fill, air)
    if thin < P.BALLAST_WALL - 0.05:
        fails.append(f"ballast: a pocket's wall is {thin:.2f} thick (need {P.BALLAST_WALL})")
    c = fill.center()
    grams = ", ".join(f"{fill.volume * d_ / 1000.0:.0f} g of {k} ({d_:g} g/cm3)" for k, d_ in P.BALLAST_FILLS.items())
    notes = [f"ballast (scb-apk, scb-qog): {len(fill.solids())} pockets in the lid, {fill.volume / 1000:.1f} cm3 of "
             f"filler (not chosen): {grams}; its middle at ({c.X:.1f}, {c.Y:.1f}); floor "
             f"{P.BALLAST_FLOOR:g} over the bed, rim and filler at z {ballast_top():.2f} ({g:.2f} under the board), "
             f"{pins:.2f} from the pins, {ga:.1f} from the ESP32's antenna; walls {thin:.2f} at the least"]
    return fails, notes


def tip_check():
    """scb-wza: does Scribe Evolution stand up when paper is torn off at the
    printer? Masses from the parts' own volumes (PLA_DENSITY x PRINT_SOLID)
    and the bought parts (PRINTER_MASS, BOARD_MASS, KEY_MASS), each at its
    centre; the feet's centres are the support. A level force F at the paper
    exit, h above the table, tips it when F h passes W times the distance
    from the centre of mass to the feet's outline in F's direction. Checked
    every 5 degrees round. Returns (fails, notes)."""
    from build123d import CenterOf
    g_mm3 = P.PLA_DENSITY * P.PRINT_SOLID / 1000.0
    items = []
    for s in [base()[0], lid()[0], plate()[0], stem()[0]] + head() + caps():
        c = s.center(CenterOf.MASS)
        items.append((s.volume * g_mm3, (c.X, c.Y, c.Z)))
    c = printer_solid().moved(TILT).center(CenterOf.MASS)
    items.append((P.PRINTER_MASS, (c.X, c.Y, c.Z)))
    items.append((P.BOARD_MASS, (0.0, P.PCB_OFFSET_Y, BOARD_Z + 2.0)))
    for k in range(4):
        p = (cap_frame(k) * Pos(0, P.SW_R, PLATE_TOP - 2.0)).position
        items.append((P.KEY_MASS, (p.X, p.Y, p.Z)))
    lift = P.FOOT[1] - P.FOOT_RECESS                    # the table is under the feet
    (hx, hy, hz), _ = head_box()
    ex = (TILT * Pos(0, hy + P.HEAD_BOX[1] / 2 + P.PRN_BEZEL_T, hz + P.PRN_BODY[1] / 2)).position   # the bezel's top front
    h = ex.Z + lift
    feet = [foot_xy(a) for a in P.FOOT_ANGLES]

    def edge(cx, cy, d):
        """From (cx, cy) to the feet's outline, towards d degrees."""
        ux, uy = math.cos(math.radians(d)), math.sin(math.radians(d))
        t = 1e9
        for (x0, y0), (x1, y1) in zip(feet, feet[1:] + feet[:1]):
            ex_, ey_ = x1 - x0, y1 - y0
            den = ux * ey_ - uy * ex_
            if abs(den) < 1e-12:
                continue
            s_ = ((x0 - cx) * ey_ - (y0 - cy) * ex_) / den
            q = ((x0 - cx) * uy - (y0 - cy) * ux) / den
            if s_ > 0 and 0 <= q <= 1:
                t = min(t, s_)
        return t

    def forces(its):
        """(grams, centre of mass, the worst level pull (N, towards, edge), a
        level pull straight forward, and one 45 degrees down and forward) at
        the paper exit. Down and forward: F tips it when F (h + a) / sqrt 2
        passes W e, a being how far the exit is in front of the front feet's
        tipping line (scb-wa6, stage 16's numbers)."""
        m = sum(w for w, _ in its)
        cx, cy, cz = (sum(w * p[i] for w, p in its) / m for i in range(3))
        W = m / 1000.0 * 9.81
        worst = min((W * edge(cx, cy, d) / h, d, edge(cx, cy, d)) for d in range(0, 360, 5))
        e = edge(cx, cy, 90)
        a = ex.Y - (cy + e)
        return m, (cx, cy, cz), worst, W * e / h, W * e * math.sqrt(2) / (h + a)

    fill = ballast_solids()[0]
    c = fill.center()

    def filler(k):
        return fill.volume * P.BALLAST_FILLS[k] / 1000.0, (c.X, c.Y, c.Z)
    lead = filler(P.BALLAST_FILL)                   # the filler counted (scb-qog, won't do: filler not planned)
    m0, _, worst0, fwd0, d450 = forces(items)
    m, (cx, cy, cz), worst, fwd, d45 = forces(items + [lead])
    each = []
    for k, dens in P.BALLAST_FILLS.items():         # stage 19: each filler, for the choice (scb-qog)
        g_, _, w_, f_, d_ = forces(items + [filler(k)])
        each.append(f"{k} ({dens:g} g/cm3) {filler(k)[0]:.0f} g: {w_[0]:.2f} N level towards {w_[1]}, {f_:.2f} "
                    f"straight forward, {d_:.2f} 45 degrees down and forward")
    W = m / 1000.0 * 9.81
    # what would stand the tear: weight on the axis, low down; feet further
    # out; or the head and printer back over the axis
    need_g = P.TEAR_FORCE * h / worst[2] / 9.81 * 1000.0 - m
    need_t = P.TEAR_FORCE * h / W
    mh = sum(w for w, p in items if p[2] > HEAD_Z0 - 5)          # the head, the printer and the stem's top
    back = min((W * edge(cx, cy - mh * P.HEAD_FWD / m, d) / h, d) for d in range(0, 360, 5))
    notes = [f"tip: {m:.0f} g in all ({sum(w for w, _ in items[:-5 - 1]):.0f} printed at {P.PRINT_SOLID:g} solid, "
             f"printer {P.PRINTER_MASS:g}, ballast {lead[0]:.0f} of {P.BALLAST_FILL}), centre of mass ({cx:.1f}, "
             f"{cy:.1f}) at {cz + lift:.0f} "
             f"above the table, the head {P.HEAD_FWD:g} in front of the axis; paper exit {h:.0f} up; on {len(feet)} "
             f"feet it tips at {worst[0]:.2f} N level at the exit towards {worst[1]} degrees, {fwd:.2f} N level "
             f"straight forward, {d45:.2f} N pulled 45 degrees down and forward (without ballast {worst0[0]:.2f} "
             f"towards {worst0[1]}, {fwd0:.2f} and {d450:.2f}; tear force of {P.TEAR_FORCE:g} N is only a yardstick: scb-65z, won't do, no requirement). To stand "
             f"{P.TEAR_FORCE:g} N level: {need_g:.0f} g more on the axis, or feet {need_t:.0f} from the centre of "
             f"mass (now {worst[2]:.0f}); the head back over the axis gives only {back[0]:.2f} N",
             "tip, by ballast filler (scb-qog, won't do: filler not planned), it tips at: " + "; ".join(each)]
    # the rocker's paddle under the head (stage 22, scb-s0v), pressed from below square to it: up,
    # and back by the head's lean. For each direction d every 5 degrees, the tipping line through
    # the feet's outline there: the press tips it about that line when its moment passes the
    # weight's, W e (until stage 22 it was on the back face, pressed forward)
    rx, ry, rz = rocker_at()
    pp = (TILT * Pos(rx, ry, rz - P.ROCKER_BEZEL_T)).position
    a = math.radians(P.HEAD_TILT)
    f = (0.0, -math.sin(a), math.cos(a))

    def press(its):
        m_ = sum(w for w, _ in its)
        qx, qy = (sum(w * p[i] for w, p in its) / m_ for i in range(2))
        W_ = m_ / 1000.0 * 9.81
        best = (1e9, None)
        for d_ in range(0, 360, 5):
            e = edge(qx, qy, d_)
            ux, uy = math.cos(math.radians(d_)), math.sin(math.radians(d_))
            rx_, ry_, rz_ = pp.X - (qx + e * ux), pp.Y - (qy + e * uy), pp.Z + lift
            mom = -uy * (ry_ * f[2] - rz_ * f[1]) + ux * (rz_ * f[0] - rx_ * f[2])
            if mom > 1e-9:
                best = min(best, (W_ * e / mom, d_))
        return best
    pr_, pr0 = press(items + [lead]), press(items)
    notes.append(f"tip: pressing the rocker's paddle from below, square to it (up, and back by the lean), "
                 f"{pp.Z + lift:.0f} above the table, tips it at {pr_[0]:.2f} N, rocking it towards {pr_[1]} degrees "
                 f"(without ballast {pr0[0]:.2f}): a thumb under the paddle, fingers over the head's front")
    # scb-65z, won't do (owner, 13 Dec 2026): hold the head while tearing with the other hand; no
    # tear-force requirement, so this is a note and gates nothing
    return [], notes


BOSS_GAP_MIN = 0.1     # a boss moves with the stem, guided by it, down into its housing's opening
CAP_GAP_MIN = 0.3      # everything else of a cap, from the switch's and stabilisers' fixed housings


def cap_gap_gate(steps=(0.0, 1.0, 2.0, P.REST_GAP)):
    """scb-pfo: every cap against its own switch's and stabilisers' fixed
    housings, at each press down to full (the rim's hard stop). Two floors,
    in the gate's own words: a socket's round boss, which goes straight down
    with the stem into the housing's opening, keeps BOSS_GAP_MIN; every
    other part of the cap keeps CAP_GAP_MIN. Returns (fails, notes)."""
    fails, least = [], {}
    tops = {round(p[0], 3): p[-1] for p in pockets()}
    o = P.STAB_OFFSET_2U
    boss = None
    for x in (0.0, -o, o):                          # exactly to each pocket's flat top
        d = tops[round(x, 3)]
        bz = Cylinder(P.STEM_BOSS_D / 2 + 0.005, d + 1).moved(Pos(x, P.SW_R, CAP_U + (d - 1) / 2))
        boss = bz if boss is None else boss + bz
    for k in range(4):
        ck = cap(k)
        parts = {"boss": ck & boss.moved(cap_frame(k)), "body": ck - boss.moved(cap_frame(k))}
        for t in steps:
            hous = switch_dummies(press=t, stems=False)[2 * k:2 * k + 2]
            for what, part in parts.items():
                pm = part.moved(Pos(0, 0, -t))
                for h in hous:
                    d = clearance(pm, h)
                    name = h.label.split(" (")[0]
                    least[(k, what, name)] = min(least.get((k, what, name), 99.0), d)
                    need = BOSS_GAP_MIN if what == "boss" else CAP_GAP_MIN
                    if d < need - 1e-4:
                        fails.append(f"cap gap: cap {k + 1} pressed {t:.1f}: its {what} comes {d:.2f} from "
                                     f"{name}'s fixed housing (need {need})")
    notes = [f"cap gap gate (a boss in its housing's opening needs {BOSS_GAP_MIN}, the rest of the cap "
             f"{CAP_GAP_MIN}, pressed 0 to {P.REST_GAP:g}), least: "
             + ", ".join(f"cap {k + 1} {w} to {h[4:]} {d:.2f}" for (k, w, h), d in sorted(least.items()))]
    return fails, notes


def switch_turns(b, pl, ld, way=0.0):
    """Each key's switch in its plate hole turned 0, 90, 180 and 270 degrees
    from way (scb-cfq): the hole is square, so the housing goes in any of
    the four, and its pins and their solder land in four places. What each
    meets: the base, the plate, the lid, the board's parts and mated plugs,
    the stabilisers, the other switches and every lead but the switch's own
    (they follow its pins). {key: {turn: [(what, mm3)]}}."""
    pcb = ref_pcb()
    plugs = [(f"{ref}'s plug", s_) for ref, (s_, _) in mated_plugs().items()]
    sd = switch_dummies(stems=False)
    leads = lead_solids()
    out = {}
    for k in range(4):
        things = [("the base", b), ("the plate", pl), ("the lid", ld)] + [(p_.label, p_) for p_ in pcb] + plugs + \
            [(d_.label, d_) for j, d_ in enumerate(sd) if j != 2 * k] + \
            [(w, s_) for w, ref, s_ in leads if ref != KEY_PLUG[k]]
        out[k] = {}
        for turn in (0, 90, 180, 270):
            sw = bk_switch(0.0, moving=False, turn=way + turn, solder=True).moved(Pos(0, P.SW_R, PLATE_TOP)).moved(cap_frame(k))
            out[k][turn] = [(what, vol(sw & o)) for what, o in things if near(sw, o) and vol(sw & o) > 0.01]
    return out


def switch_turn_checks(b, pl, ld, way=0.0):
    """The switches go in as modelled, their pins towards the base's rim, and
    the notes say which keys' switches would meet something turned (scb-cfq:
    stage 18 took the rocker out of the base, which key 4's pins met turned
    90). Returns (fails, notes)."""
    fails, notes = [], []
    ts = switch_turns(b, pl, ld, way)
    for k, by in ts.items():
        for what, v in by[0]:
            fails.append(f"key {k + 1}'s switch, as modelled, meets {what} ({v:.2f} mm3)")
    blocked = [f"key {k + 1}'s switch turned {t} meets " + " and ".join(f"{w.split(' (')[0]} ({v:.1f} mm3)" for w, v in hit)
               for k, by in ts.items() for t, hit in by.items() if t and hit]
    notes.append("the switches go in their plate holes with their two pins towards the base's rim, as modelled "
                 "(scb-cfq; the leads are cut for that); the hole is square, so a switch also goes in turned, and "
                 + ("; ".join(blocked) if blocked else "turned any way none meets anything") + "; turned any other "
                 "way, a switch meets nothing (its own leads aside, which follow its pins)")
    return fails, notes


def socket_walls():
    """The caps' sockets (scb-byb): a round boss STEM_BOSS_D across round
    its cross's two slots (STEM_CROSS, each bar widened by the fit).
    [(socket, least wall at a slot's outer corner, least at an arm's end,
    the boss its slots' corners would need for two lines (THIN), the widest
    boss its housing's opening takes, that opening)]. The switch's opening
    is its top face's, round the collar (BK_SLIDER's narrow side and
    BK_SLIDER_SLOT a side); a stabiliser's is MX_STEM_WINDOW, a guess
    (scb-dlj). The boss keeps BOSS_GAP_MIN to it all the way down."""
    sys.path.insert(0, str(HERE))
    from slicecheck import THIN
    R = P.STEM_BOSS_D / 2
    out = []
    for what, fit, opening in (("the switch's", P.STEM_FIT, P.BK_SLIDER[1] + 2 * P.BK_SLIDER_SLOT),
                               ("each stabiliser's", P.STAB_STEM_FIT, P.MX_STEM_WINDOW)):
        far = max(math.hypot((a + fit) / 2, (b + fit) / 2) for a, b in P.STEM_CROSS)
        end = min(R - (max(a, b) + fit) / 2 for a, b in P.STEM_CROSS)
        out.append((what, R - far, end, 2 * (far + THIN), opening - 2 * BOSS_GAP_MIN, opening))
    return out


def socket_checks():
    """The walls round each cap socket's slots (scb-byb), against
    SOCKET_WALL_MIN. Returns (fails, notes)."""
    fails, notes = [], []
    for what, corner, end, need, most, opening in socket_walls():
        notes.append(f"{what} socket in each cap (scb-byb): the boss {P.STEM_BOSS_D:g} across leaves "
                     f"{corner:.2f} at the slots' corners and {end:.2f} at the arms' ends (need "
                     f"{P.SOCKET_WALL_MIN:g}); two lines all round would take a boss {need:.2f} across, and "
                     f"its housing's opening ({opening:.2f}{', a guess: scb-dlj' if 'stabil' in what else ''}) "
                     f"takes {most:.2f} at most")
        if corner < P.SOCKET_WALL_MIN - 1e-6:
            fails.append(f"{what} socket: {corner:.2f} of wall at its slots' corners, need {P.SOCKET_WALL_MIN}")
    return fails, notes


def cap_laid():
    """Cap 1 as its print file lays it (the four are one shape) and its three
    sockets' axes (x, y) in that frame: the switch's, then the stabilisers'."""
    rot = Rot(0, 0, -(P.SW_ANGLE + P.KEY_TURN - 90))
    c = cap(0).moved(rot)
    bb = c.bounding_box()
    sh = Pos(-round(bb.center().X), -round(bb.center().Y), -bb.min.Z)
    o = P.STAB_OFFSET_2U
    axes = [(sh * rot * cap_frame(0) * Pos(x, P.SW_R, CAP_U)).position for x in (0.0, -o, o)]
    return c.moved(sh), [(v.X, v.Y) for v in axes]


def cap_thin_walls(stl, axes, found=None):
    """The thin-wall scan (slicecheck.thin_walls) of a cap's print file
    (scb-byb), or what it found if given. Two kinds of thin place are known
    and left to other checks:
    a socket's boss (within STEM_BOSS_D / 2 + 0.6 of its axis: socket_checks)
    and, in the first 0.8 over the bed, the web where the switch pocket's
    45 degree mouth meets a stabiliser pocket's 75 degree one (under one line
    there, so the slicer leaves it out, and the two mouths are one for those
    layers). Anything else thinner than THIN fails. Returns (fails, notes)."""
    sys.path.insert(0, str(HERE))
    from slicecheck import THIN, describe_thin, stl_triangles, thin_walls
    found = thin_walls(stl_triangles(stl)) if found is None else found
    boss = [f for f in found if min(math.hypot(f["x"] - x, f["y"] - y) for x, y in axes) <= P.STEM_BOSS_D / 2 + 0.6]
    web = [f for f in found if f not in boss and f["z1"] < 0.8]
    rest = [f for f in found if f not in boss and f not in web]
    notes = [f"{Path(stl).name}, walls under {THIN:g} (scb-byb): {len(boss)} round the sockets' bosses (the thinnest "
             f"{min((f['t'] for f in boss), default=0):.2f}), {len(web)} where the pockets' mouths meet in the first "
             f"0.8, {len(rest)} anywhere else"]
    return [f"{Path(stl).name}: {describe_thin(f)}" for f in rest], notes


def cap_flat_ceilings(limit=100.0):
    """Every flat downward face of every cap but its underside on the bed: no
    more than limit mm2 in one piece (the modelling guide; stage 10)."""
    fails, worst = [], 0.0
    for k in range(4):
        for f in cap(k).faces():
            if f.normal_at().Z < -0.999 and f.center().Z > CAP_U + 0.01:
                worst = max(worst, f.area)
                if f.area > limit:
                    fails.append(f"cap ceiling: cap {k + 1} has a flat ceiling of {f.area:.1f} mm2, "
                                 f"{f.center().Z - CAP_U:.2f} over its underside (limit {limit:g})")
    return fails, [f"largest flat ceiling in any cap: {worst:.1f} mm2 (limit {limit:g})"]


def strip_core():
    """The strip's own room in its path round the base: strip_path less 0.05
    a side, so the channel's walls, lofted apart from it, are not caught, and
    0.15 on the inside, where the channel's own loft (led_band, a loft of its
    two ends) comes up to 0.1 inside the line a section every 0.5 gives, as
    the wall curves in z. Stage 15 tried the channel ruled through a section
    every 0.5, which broke the rocker panel test's mesh, so it is as tested."""
    lo = P.LED_BAND_Z[0]
    zs = [lo + 0.05 + i * (PLATE_BOT - 0.1 - lo) / 20 for i in range(21)]
    w = WALL + P.LED_STRIP_T + P.LED_CHANNEL_FIT
    return (ell_loft(zs, WALL + 0.05, ruled=True) - ell_loft([lo - 1] + zs + [PLATE_BOT + 2], w - 0.15, ruled=True)) \
        - port_sector()


def corbel_checks(b, ld):
    """Stage 15 (scb-fob, scb-8ag): the strip's path round the base is clear
    of the base and the corbels; the board comes up past the corbels; the lid
    meets nothing of the base (stage 21: the plate's screws, their inserts
    and those checks went, scb-aeh). Returns (fails, notes)."""
    fails, notes = [], []
    core = strip_core()
    v = vol(b & core)
    notes.append(f"the strip's path round the base (its channel, on up to the plate): {v:.3f} mm3 of the base in it")
    if v > 0.01:
        fails.append(f"strip path: {v:.2f} mm3 of the base is in the LED strip's path or the way it drops in")
    v = vol(b & led_path()[0])
    if v > 0.001:
        fails.append(f"strip path: the strip in its channel meets the base ({v:.3f} mm3)")
    rs = [corbel_rs(a) for a in CORBEL_ANGLES]
    notes.append(f"corbels (stage 21: no inserts, the plate snaps in): {P.CORBEL_W:g} wide, each top "
                 f"{P.CORBEL_TOP:g} in from the strip's path, from r " + ", ".join(f"{r[0]:.2f}" for r in rs)
                 + "; their pillars from r " + ", ".join(f"{max(r[0], r[1]):.2f}" for r in rs))
    # the board comes in from below, on the lid: its outline and every part
    # swept up to their places clear the corbels by CORBEL_CLEAR
    cb = b & Box(200, 200, PLATE_BOT - P.LID_FLOOR).moved(Pos(0, 0, (PLATE_BOT + P.LID_FLOOR) / 2))
    board = Cylinder(P.PCB_R, BOARD_TOP + 5).moved(Pos(0, P.PCB_OFFSET_Y, (BOARD_TOP - 5) / 2)) - \
        Box(100, 50, 40).moved(Pos(0, P.PCB_OFFSET_Y + P.PCB_FLAT + 25, 0))
    for x0, y0, x1, y1, top in board_boxes():
        board += Box(x1 - x0, y1 - y0, top + 5).moved(Pos((x0 + x1) / 2, (y0 + y1) / 2, (top - 5) / 2))
    near_cb = [cb & Box(16, 16, 40).moved(Rot(0, 0, a)).moved(Pos(*corbel_xy(a), 10)) for a in CORBEL_ANGLES]
    g = min(clearance(board, n_) for n_ in near_cb)
    notes.append(f"the board and its parts, swept up from below to their places: {g:.2f} from the corbels")
    if g < P.CORBEL_CLEAR - 0.02:
        fails.append(f"corbels: the board or a part on it comes {g:.2f} from a corbel on its way in (need {P.CORBEL_CLEAR})")
    v = vol((ld - base_lid_hooks()) & b)          # stage 19: the hooks press the catches by design
    if v > 0.001:
        fails.append(f"the lid and the base overlap {v:.2f} mm3")
    return fails, notes


def led_checks(st, b, pl, ld):
    """Stage 15 (scb-1xy): the strip is continuous and held from the base to
    the stem's top, where the head picks it up. The base strip in its channel
    (corbel_checks), the link from its end clear of every part and touching
    both strips, the stem strip in its slot, held by the lips and side walls
    in every 10 mm of its length, and its end at the top spigot's face.
    Returns (fails, notes)."""
    fails, notes = [], []
    base_s, stem_s, link = led_path()[0], led_stem_strip(), led_link()
    pts = led_link_points()
    others = [(b, "the base"), (pl, "the switch plate"), (st, "the stem"), (ld, "the lid")] + \
        [(p_, p_.label) for p_ in ref_pcb()] + [(d_, d_.label) for d_ in switch_dummies(stems=False)] + \
        [(p_, p_.label) for p_ in plug_parts()]
    # (a note only: the vol(link & o) test below fails a link that runs into or lies inside any of them; scb-vg28)
    gaps = sorted((link.distance_to(o), w) for o, w in others)
    for o, w in others:
        if vol(link & o) > 0.001:
            fails.append(f"LED link: the wires' route runs into {w} ({vol(link & o):.2f} mm3)")
    # (stage 18: the rocker's leads, from J2, are checked with every other
    # lead in the base by lead_checks, scb-da8)
    # (distance to a point, tested for being on the strip's own route: not a clearance between solids; scb-vg28)
    a, z = base_s.distance_to(Vector(*pts[0])), stem_s.distance_to(Vector(*pts[-1]))
    if a > 0.05 or z > 0.05:
        fails.append(f"LED link: its ends are {a:.2f} from the base strip's end and {z:.2f} from the stem strip's foot")
    v = vol(stem_s & st)
    if v > 0.001:
        fails.append(f"stem strip: it does not fit its slot ({v:.3f} mm3 in the stem)")
    # the nine leads at rest in the bore (stage 18): clear of the stem, its
    # strip's housing and the strip, and of each other
    bl = bore_leads()
    halves = stem_halves()          # stage 25c: with the seam's ribs, groove, tongue and arms inside the bore

    def bore_gap(w):
        return min(clearance(w, st), clearance(w, stem_s), *[clearance(w, h_) for h_ in halves])
    for what, w in bl:
        g = bore_gap(w)
        if g < 0.05:
            fails.append(f"bore: {what} come {g:.2f} from the stem (its halves' ribs and arms) or its strip")
    gl = clearance(bl[0][1], bl[1][1])
    if gl < 0.05:
        fails.append(f"bore: the printer's leads and the rocker's come {gl:.2f} apart")
    notes.append(f"bore at rest: {5 + 2 + P.ROCKER_LEADS} leads up it beside the strip's housing, least gap "
                 f"{min(bore_gap(w) for _, w in bl):.2f} to the stem's halves or strip, "
                 f"{gl:.2f} between the printer's and the rocker's")
    hp, _, _ = led_handover()
    # (hp is a point: a point's distance to the strip, not a clearance between solids; scb-vg28)
    e = stem_s.distance_to(hp)
    top = vol(stem_s & Cylinder(P.CABLE_BORE / 2, 0.5).moved(Pos(0, 0, HEAD_Z0 + P.STEM_SPIGOT_L + 0.25)).moved(TILT))
    if e > 0.01 or top > 0.001:
        fails.append(f"stem strip: its end is {e:.2f} from the hand-over at the top spigot's face")
    # held: the strip pushed 1.0 towards the bore's middle, or 1.0 to either
    # side, runs into the housing in every 10 mm of it
    sw, sd, y_f, y_b, half = led_stem_section()
    z0 = led_stem_z0()
    t = P.LED_STRIP_T
    hs = led_housing()
    L = HEAD_Z0 + P.STEM_SPIGOT_L - z0
    n = math.ceil(L / 10)
    loose = []
    for dx, dy, what in ((0, -1.0, "inwards"), (1.0, 0, "sideways")):
        for i in range(n):
            za, zb = z0 + L * i / n, z0 + L * (i + 1) / n
            piece = mitred(Box(P.LED_STRIP_W, t, zb - za).moved(Pos(dx, y_f - 0.2 - t / 2 + dy, (za + zb) / 2)), z0)
            if vol(piece & hs) < 0.05:
                loose.append(f"{what} at {za - z0:.0f} to {zb - z0:.0f} up it")
    if loose:
        fails.append("stem strip: not held " + ", ".join(loose))
    hz = (TILT * Location((0, 0, HEAD_Z0 + P.STEM_SPIGOT_L))).position
    rs = ring_summary()
    notes.append(f"LED strip: base channel from {rs['right']:.0f} round the front to {rs['left']:.0f} degrees; link "
                 f"{P.LED_LINK} from its {P.LED_LINK_END} end, {tube_length(pts):.0f} long, least gaps "
                 + ", ".join(f"{w} {g:.2f}" for g, w in gaps[:4]) + f"; stem strip from z {z0:.2f} up its slot, "
                 f"{L:.1f} long ({int(L // 6.25)} LEDs), held in all {n} pieces of 10, LEDs out to the front "
                 f"through {P.CABLE_BORE / 2 + P.NECK_WALL - y_f:.2f} to {P.NECK_WALL:.2f} of the neck's wall; "
                 f"hand-over to the head at ({hp.X:.2f}, {hp.Y:.2f}, {hp.Z:.2f}), the top spigot's face "
                 f"(its middle at ({hz.X:.2f}, {hz.Y:.2f}, {hz.Z:.2f})), running on 10 degrees back of up, LEDs to the front")
    return fails, notes


def rays_through(part, rays, keep=None, tol=0.02, ang=0.2):
    """How much of part each ray passes through, from part's mesh at tol and
    ang: rays [(origin, unit direction, length)], each starting outside part;
    keep(triangles, n x 3 x 3) picks the triangles worth testing. Returns
    [(length inside, number of crossings)]. The mesh is made afresh
    (mesh_afresh): OCCT keeps the first mesh asked of a shape, and the base's
    lofted outside at 0.2 rad sits up to 0.8 inside the solid (stage 18, the
    LED cover)."""
    import numpy as np
    vs, ts = mesh_afresh(part, tol, ang).tessellate(tol, ang)
    V = np.array([(v.X, v.Y, v.Z) for v in vs])
    T = V[np.array(ts)]
    if keep is not None:
        T = T[keep(T)]
    a, e1, e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    out = []
    for p0, d, L in rays:
        p0, d = np.array(p0, float), np.array(d, float) * L
        pv = np.cross(d, e2)
        det = (e1 * pv).sum(1)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
        tv = p0 - a
        u = (tv * pv).sum(1) * inv
        qv = np.cross(tv, e1)
        v = (qv * d).sum(1) * inv
        t = (qv * e2).sum(1) * inv
        hit = np.sort(t[ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6) & (t < 1)]) * L
        hs = []
        for h in hit:                       # a ray through an edge meets both its triangles
            if not hs or h - hs[-1] > 1e-3:
                hs.append(h)
        inside = sum(hs[k + 1] - hs[k] for k in range(0, len(hs) - 1, 2))
        out.append((inside, len(hs)))
    return out


def ring_checks(b):
    """Stage 18 (scb-4f1): the ring round the base. Every LED shows through
    the plain cover (a ray out from its face, square to the wall, at its
    middle and 1.5 above and below, crosses LED_COVER of the base, to
    0.35, and nothing else); the strip keeps LED_PORT_MARGIN from each opening; its
    floor is whole under it, wherever the band is let in over a part; the
    board's edge clears the band. Returns (fails, notes)."""
    import numpy as np
    fails, notes = [], []
    leds = led_positions()
    rays, which = [], []
    w = WALL + 0.2
    for i, x, y, z, nx, ny in leds:
        xo, yo = x + w * nx, y + w * ny                     # the outside, square out from the LED
        phi = math.atan2(yo, xo)
        r0 = ell_r(ell_ab(z), phi)
        for dz in (-1.5, 0.0, 1.5):
            k = ell_r(ell_ab(z + dz), phi) / r0             # the wall leans in: the face with it
            rays.append(((xo * k - (w + 0.1) * nx, yo * k - (w + 0.1) * ny, z + dz), (nx, ny, 0.0), 8.0))
            which.append(i)
    lo, hi = P.LED_BAND_Z[0] - 2, P.LED_BAND_Z[0] + P.LED_STRIP_W + 2
    # a triangle is kept if it reaches into the band's heights (the lofted
    # wall's are long, their middles far above or below the strip)
    res = rays_through(b, rays, lambda T: (T[:, :, 2].min(1) < hi) & (T[:, :, 2].max(1) > lo), 0.02, 0.05)
    hidden = {}
    covers = []
    for i, (inside, n) in zip(which, res):
        covers.append(inside)
        if n != 2 or abs(inside - P.LED_COVER) > 0.35:     # the plain wall, and nothing else
            hidden.setdefault(i, []).append(f"{inside:.2f} in {n} crossings")
    for i, why in hidden.items():
        fails.append(f"LED ring: LED {i} does not show through the plain cover ({'; '.join(why)})")
    behind = []
    for ang in CORBEL_ANGLES:
        for i, x, y, z, nx, ny in leds:
            t = math.radians(ang)
            if abs(-x * math.sin(t) + y * math.cos(t)) < P.CORBEL_W / 2 and x * math.cos(t) + y * math.sin(t) > 0:
                behind.append(i)
    notes.append(f"LED ring: {len(leds)} LEDs, numbered from the USB-C end; each shows through "
                 f"{min(covers):.2f} to {max(covers):.2f} of cover ({len(hidden)} hidden by a port or anything else); "
                 f"a corbel's pillar stands behind (inside) LEDs {', '.join(map(str, sorted(set(behind))))}, which "
                 f"still show, the pillar being on the strip's back")
    strip = led_path()[0]
    d = clearance(strip, wall_cuts())
    notes.append(f"LED ring: the strip's ends are {d:.2f} from the openings (LED_PORT_MARGIN {P.LED_PORT_MARGIN:g})")
    if d < P.LED_PORT_MARGIN - 0.05:
        fails.append(f"LED ring: the strip comes {d:.2f} from a port's opening (need {P.LED_PORT_MARGIN})")
    lo = P.LED_BAND_Z[0]
    under = (strip & Box(200, 200, 1.0).moved(Pos(0, 0, lo + 0.5))).moved(Pos(0, 0, -1.05))
    miss = vol(under - b)
    if miss > 0.05:
        fails.append(f"LED ring: the channel's floor is missing under the strip ({miss:.2f} mm3 of 1.0 under it)")
    board = ref_pcb()[0]
    g = clearance(board, b)
    # b's bounding box holds the whole board, so near() against it keeps every part, and each exact distance to
    # the lofted base costs 0.3 to 6 s (scb-0m9s: 300 of the check's 325 s). A part's box that is further than
    # reach + slack from every one of the base's triangles' boxes (the mesh at 0.02 absolute, so no
    # triangle is 0.02 off the surface) is further than reach from the base: it is not printed or checked,
    # so it skips the exact distance. Every part near enough, or in doubt, still gets it.
    reach = P.BAND_PART_CLEAR + 0.1
    far = parts_far_from(b, [(r, s) for r, _, s in pcb_parts() if r not in ("J1", "J12")], reach)
    near_parts = sorted((clearance(s, b), r) for r, _, s in pcb_parts() if r not in ("J1", "J12") and r not in far)
    notes.append(f"LED ring: the board's edge to the base {g:.2f}; parts within {P.BAND_PART_CLEAR + 0.1:g} of it "
                 f"(the band let in over them): " + (", ".join(f"{r} {d_:.2f}" for d_, r in near_parts if
                                                             d_ < P.BAND_PART_CLEAR + 0.1) or "none"))
    if g < P.FIT - 1e-3:
        fails.append(f"LED ring: the board's edge comes {g:.2f} from the base (need {P.FIT})")
    for d_, r in near_parts:
        if d_ < P.BAND_PART_CLEAR - 0.02:
            fails.append(f"LED ring: {r} comes {d_:.2f} from the base (need {P.BAND_PART_CLEAR})")
    return fails, notes


def tube_length(pts):
    return sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))


def stab_checks(steps=(0.0, 1.0, 2.0, P.REST_GAP)):
    """Stage 15 (scb-vpz): each switch clears its own stabilisers' housings
    and wire, at rest and pressed; each cap clears the stabilisers' stems (MX
    crosses, scb-vpz: the 4 x 4 squares sat 46 mm3 in the sockets); and the
    wire's arms stay inside the plate's stabiliser opening all through the
    travel (the sofa's stab_wire_margin). Returns (fails, notes)."""
    fails, gaps = [], []
    for t in (0.0, P.REST_GAP):
        sd = switch_dummies(press=t, stems=True)
        for k in range(4):
            v = vol(sd[2 * k] & sd[2 * k + 1])
            gaps.append(sd[2 * k].distance_to(sd[2 * k + 1]))      # (a note; the vol() test above fails any overlap or nesting; scb-vg28)
            if v > 0.001:
                fails.append(f"stabiliser: key {k + 1}'s switch, pressed {t:g}, runs into its stabiliser ({v:.3f} mm3)")
    worst = 0.0
    for k in range(4):
        ck = cap(k)
        for t in steps:
            v = vol(ck.moved(Pos(0, 0, -t)) & stab_stems(t).moved(cap_frame(k)))
            worst = max(worst, v)
            if v > 0.001:
                fails.append(f"stabiliser: cap {k + 1} pressed {t:g} runs into a stabiliser's stem ({v:.3f} mm3)")
    py, pz, wr = P.STAB_WIRE
    lo, hi = -P.STAB_SLOT[1] - P.MX_HOLE_FIT / 2, P.STAB_N + P.MX_HOLE_FIT / 2
    m = 99.0
    for i in range(31):
        a, L = stab_wire_angle(P.REST_GAP * i / 30)
        for j in range(201):
            y, z = py + L * math.cos(a) * j / 200, pz + L * math.sin(a) * j / 200
            if -P.PLATE_CLIP_T - wr <= z <= wr:
                m = min(m, y - wr - lo, hi - y - wr)
    if m < 0.0:
        fails.append(f"stabiliser wire: an arm comes {m:.2f} outside the plate's opening as it turns")
    return fails, [f"stabilisers: switch to its stabilisers' housings and wire {min(gaps):.3f} at the least "
                   f"(the switch's back clip, BK_CLIP an estimate); caps to the stabilisers' stems {worst:.3f} mm3 "
                   f"over 0 to {P.REST_GAP:g}; the wire's arms {m:.2f} inside the plate's opening"]


SOFT_TAGS = ("guess", "estimate", "assumed", "scaled")   # the sources that are not yet known


def guesses():
    """params.py's soft numbers, so nobody forgets which they are (scb-vlv):
    {tag: [names]}, each top-level assignment whose own lines, or the indented
    comment lines under it, carry one of SOFT_TAGS ([guess, [estimate ...)."""
    import ast
    lines = (HERE / "params.py").read_text().splitlines()
    out = {t: [] for t in SOFT_TAGS}
    for node in ast.parse("\n".join(lines)).body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        end = node.end_lineno
        while end < len(lines) and re.match(r"\s+#", lines[end]):
            end += 1
        text = "\n".join(lines[node.lineno - 1:end])
        names = [n.id for t in (node.targets if isinstance(node, ast.Assign) else [node.target])
                 for n in ast.walk(t) if isinstance(n, ast.Name)]
        for t in SOFT_TAGS:
            if re.search(r"\[" + t + r"\b", text):
                out[t] += names
    return out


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


# ---------------------------------------------------------------- test print
def test_print():
    """The button test (stage 3): key 1's window of the real switch plate, with
    its MX hole, both stabiliser cutouts and the wire's slot, and one real cap.
    Fit one Baby Kangaroo and one 2U Gateron stabiliser.

    The plate piece prints TOP FACE DOWN, so the bed gives the face the switch
    and stabilisers sit on, and the 1.5 clip thickness is exact. A skirt grows
    up from its edge (down, in use) so it stands on the table with the
    switch's pins and the stabiliser housings clear, and holds the 1.5 plate
    flat. The cap prints on its flat underside, dome up, as the real ones.
    Returns [(name, laid solid)], each with its lowest point on z 0. Stage 23:
    TEST_MATED, TEST_LABELS and TEST_LAID are filled afresh, and this piece
    is cut from the plate without its arrows, so it stays as printed."""
    TEST_MATED.clear()
    TEST_LABELS.clear()
    TEST_LAID.clear()
    pl = plate(with_arrows=False)[0]
    u = 2 * (P.STAB_OFFSET_2U + P.TEST_MARGIN_U)
    v0, v1 = P.SW_R - P.TEST_MARGIN_V[0], P.SW_R + P.TEST_MARGIN_V[1]
    win = Box(u, v1 - v0, P.PLATE_CLIP_T + 0.02).moved(Pos(0, (v0 + v1) / 2, (PLATE_TOP + PLATE_BOT) / 2))
    q = (pl & win.moved(cap_frame(0))).moved(cap_frame(0).inverse())      # back in the key's frame
    # the skirt, under the plate in use: along the inner edge, both ends and
    # (stage 6) the outer edge, which follows the plate's real edge now that
    # the plate is 4.0 past the MX hole there (stages 3 to 5: 1.4, no room).
    # Kept inside the plate's outline, so in the print every wall stands on
    # the plate.
    sk_h = P.MX_BELOW + P.MX_PINS + P.TEST_FOOT_CLEAR - P.PLATE_CLIP_T
    t = P.TEST_SKIRT_T
    walls = Box(u, t, sk_h).moved(Pos(0, v0 + t / 2, 0))
    for sgn in (-1, 1):
        walls += Box(t, v1 - v0, sk_h).moved(Pos(sgn * (u - t) / 2, (v0 + v1) / 2, 0))
    foot = extrude(Plane.XY.offset(-sk_h) * oval(*plate_outline()), 2 * sk_h)
    walls = walls.moved(Pos(0, 0, PLATE_BOT - sk_h / 2)) & foot.moved(Pos(0, 0, PLATE_BOT)).moved(cap_frame(0).inverse())
    pa, pb = plate_outline()
    ring = extrude(Plane.XY.offset(PLATE_BOT - sk_h) * oval(pa, pb), sk_h) - \
        extrude(Plane.XY.offset(PLATE_BOT - sk_h - 1) * oval(pa - t, pb - t), sk_h + 2)
    walls += ring.moved(cap_frame(0).inverse()) & Box(u, v1 - v0, 3 * sk_h).moved(Pos(0, (v0 + v1) / 2, PLATE_BOT))
    q += walls
    # check: the switch and stabiliser (key 1, in this frame) clear the piece
    for d in switch_dummies(stems=False)[:2]:
        hit = vol(q & d.moved(cap_frame(0).inverse()))
        if hit > 0.01:
            sys.exit(f"test print: {d.label} hits the plate piece ({hit:.1f} mm3)")
    # lay it: top face down
    q = q.moved(Pos(0, -(v0 + v1) / 2, -PLATE_TOP)).moved(Rot(180, 0, 0))
    c = cap(0).moved(Rot(0, 0, -(P.SW_ANGLE + P.KEY_TURN - 90))).moved(Pos(0, 0, -CAP_U))
    out = []
    for name, part in (("test_switch_plate", q), ("test_cap", c)):
        bb = part.bounding_box()
        part = part.moved(Pos(-round(bb.center().X), -round(bb.center().Y), -bb.min.Z))
        out.append((name, part))
    # (stage 18: the rocker panel test, printed and passed on Test prints 3, left
    # with the rocker's pad. Stage 22: the head's pod has the same opening and
    # panel, printed the same way up, so it has no test piece of its own)
    return out + [("test_led_channel", test_led_channel())] + socket_ladder() + joint_coupons() \
        + head_lid_test() + base_lid_test() + plate_test() + board_test() + peg_ladder() + seam_test()


def seam_test():
    """Test prints 11 (stage 25c, scb-4zi): the stem's seam. A length of both
    halves, z 60 to 106 up the neck, as they print: upright on the cut, the
    seam face vertical. H1 (the front half, on its side at the front) and H2
    (the back half) carry the ribs, the groove and tongue, two snap arms
    each side (roots at 66 and 90) and the strip's housing; H1 pushes onto
    H2 along y until all four click. Returns [(name, laid solid)]."""
    z0, z1 = 60.0, 106.0
    win = Box(80, 80, z1 - z0).moved(Pos(0, 0, (z0 + z1) / 2))
    front, back = (h & win for h in stem_halves())
    rn = P.STEM_D / 2
    zl = (z0 + z1) / 2
    out = []
    for piece, sol, text, th in (("test_seam_front", front, "H1", 45.0), ("test_seam_back", back, "H2", -45.0)):
        t = math.radians(th)
        n = (math.cos(t), math.sin(t), 0.0)
        sol = test_label(piece, sol, text, 3.5, (rn * n[0], rn * n[1], zl), (-n[1], n[0], 0.0), n, deep=0.6, inside=0.7)
        out.append(sol)
    front, back = out
    TEST_MATED["H"] = [("test_seam_front", "the stem's front half", front, (0, 30, 0)),
                       ("test_seam_back", "the stem's back half", back, (0, 0, 0))]
    return [("test_seam_front", lay("test_seam_front", front)), ("test_seam_back", lay("test_seam_back", back))]


def socket_ladder():
    """The socket fit ladder (9 Dec, after Test prints 3): for each fit in
    TEST_SOCKET_FITS, a square block with cap 1's switch socket cut up into
    it from the underside, STEM_DEPTH deep, as the cap has it. It prints the
    way the cap does, underside down, so the socket's mouth is the first
    layer. The fit is cut 0.4 into its top face ("25" is 0.25), so it reads
    from above. Returns [(name, laid solid)]."""
    from build123d import FontStyle, Text
    w, roof = P.TEST_SOCKET_BLOCK
    h = P.STEM_DEPTH + roof
    out = []
    for fit in P.TEST_SOCKET_FITS:
        b = Box(w, w, h).moved(Pos(0, 0, h / 2))
        for bx, by in P.STEM_CROSS:                  # as cap(): each bar plus the fit
            b -= Box(bx + fit, by + fit, P.STEM_DEPTH + 0.01).moved(Pos(0, 0, P.STEM_DEPTH / 2 - 0.01))
        label = f"{round(fit * 100):d}"
        txt = extrude(Text(label, font_size=7.0, font_style=FontStyle.BOLD), 0.4)
        b -= txt.moved(Pos(0, -0.2, h - 0.4))      # centred: 0.8 of roof stays over the socket
        out.append((f"test_socket_{label}", laid(b)))
    return out


def joint_coupons():
    """Test prints 6 (scb-sjo): the stem's two snap joints, each as two short
    pieces cut from the real parts, as little plastic as tests the click.
    Joint F (joint 1 until stage 23), stem to base: the switch plate's spigot
    on a disc of the plate (it prints as the plate does, flat, the spigot
    up), and the stem's foot cut to a ring round its socket, SLEEVE_WALL past
    its groove and over its roof (it prints as the stem does, upright, the
    socket's mouth on the bed). Joint G (joint 2), stem to head: the stem's
    top from under its tilted face (upright, as the stem), and the head's
    sleeve on a square of its floor, on its side as the head body prints
    (stage 17c; until then the socket's mouth was on the bed, and that piece
    passed Test prints 6). Stage 23 (scb-wmy): each piece is labelled, F1
    and F2, G1 and G2, side by side when home: F1 on the disc, now wide
    enough to show beside the foot's ring, reading in towards it, and F2
    on from it up the ring's side (its top, on the flare, is 4.7 wide);
    G1 up the stem's flank, which goes 10 further down for it, G2 up the
    sleeve's flat, both over the key. The plate's spigot, the stem's top
    and the sleeve carry their joint's arrows, as the real parts do; the
    foot's is on the pole, outside the ring. Returns [(name, laid
    solid)]."""
    L = P.STEM_SPIGOT_L
    roof_top = L + 0.5 + P.SPIGOT_R + P.FIT - P.CABLE_BORE / 2       # above the socket's mouth
    z_top = PLATE_TOP + roof_top + P.SLEEVE_WALL
    r_ring = P.SPIGOT_R + P.FIT + P.SNAP_HOOK + 0.2 + P.SLEEVE_WALL + 0.2
    r_disc = r_ring + 6.4                                           # stage 23: was SPIGOT_R + 5.2
    a1 = biggest(plate(with_arrows=False)[0] & Cylinder(r_disc, L + 10).moved(Pos(0, 0, PLATE_TOP + (L + 10) / 2 - 3)))
    a1 = cut_arrows(a1, "plate", joints="F")
    a1 = test_label("test_joint1_plate", a1, "F1", 4.5, (-(r_ring + r_disc + 0.5) / 2, 0, PLATE_TOP), (1, 0, 0),
                    (0, 0, 1))
    a2 = stem(led=False)[0] & Cylinder(r_ring, z_top - PLATE_TOP + 1).moved(Pos(0, 0, (z_top + PLATE_TOP - 1) / 2))
    a2 = test_label("test_joint1_foot", a2, "F2", 6.0, (-r_ring, 0, PLATE_TOP + 7.5), (0, 0, 1), (-1, 0, 0),
                    deep=0.6, inside=0.8)                  # round (r 15): 0.45 deep at its edges
    z_b1 = HEAD_Z0 - 15.0                                           # stage 23: was 4.6 under HEAD_Z0
    b1 = stem(led=False)[0] & Box(80, 80, 60).moved(Pos(0, 0, z_b1 + 30))
    zg = z_b1 + 5.0                                                 # G1's middle, up the flare at +x
    rg, slope = flare_r(zg), (flare_r(zg + 0.5) - flare_r(zg - 0.5))
    nrm = Vector(1.0, 0.0, -slope).normalized()
    b1 = test_label("test_joint2_stem", b1, "G1", 3.5, (rg, 0, zg), Vector(slope, 0.0, 1.0).normalized(), nrm,
                    deep=0.6, inside=0.75)
    sl_top = HEAD_Z0 + L + 2
    r_sl = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    # stage 17c (scb-2aw): the head body prints front down, so its sleeve prints on its side; the
    # piece is the sleeve, its buttress and a square of the floor, laid as the body, standing on
    # the buttress's cut (the window stops short of the strip's pocket on the floor)
    win = Box(2 * (r_sl + 0.4), 2 * (r_sl + 1), sl_top + 1 - (HEAD_Z0 - 1)).moved(Pos(0, 0, (sl_top + HEAD_Z0) / 2))
    b2 = head_local(guide=False, rim=False)[0] & win     # its inner fin would come 0.9 into the window
    # G2 on the sleeve's flat at +x (sleeve_solid), beside G's arrow, reading up the sleeve
    b2 = test_label("test_joint2_head", b2.moved(TILT), "G2", 4.5,
                    (TILT * Pos(r_sl, 8.75, HEAD_Z0 + P.HEAD_WALL + 6.3)).position, tilted((0, 0, 1)),
                    tilted((1, 0, 0)))
    up = tilted((0, 0, 30))
    TEST_MATED["F"] = [("test_joint1_plate", "the plate's spigot", a1, (0, 0, -30)),
                       ("test_joint1_foot", "the stem's foot", a2, (0, 0, 0))]
    TEST_MATED["G"] = [("test_joint2_stem", "the stem's top", b1, (-up.X, -up.Y, -up.Z)),
                       ("test_joint2_head", "the head's sleeve", b2, (0, 0, 0))]
    return [("test_joint1_plate", lay("test_joint1_plate", a1)), ("test_joint1_foot", lay("test_joint1_foot", a2)),
            ("test_joint2_stem", lay("test_joint2_stem", b1)),
            ("test_joint2_head", lay("test_joint2_head", b2, TILT.inverse(), Rot(-90, 0, 0)))]


def tilted(v):
    """A direction in the head's frame, in the world's (TILT turns it)."""
    return (TILT * Pos(*v)).position - (TILT * Pos(0, 0, 0)).position


def flare_r(z):
    """The stem's outside radius at height z on the head's flare (UC_HEAD_FLARE),
    from its sections, ignoring their lean back (under 2.2)."""
    pts = [(head_flare_z(zu), r) for zu, r, _ in P.UC_HEAD_FLARE]
    for (z0, r0), (z1, r1) in zip(pts, pts[1:]):
        if z0 <= z <= z1:
            return r0 + (r1 - r0) * (z - z0) / (z1 - z0)
    sys.exit(f"flare_r: z {z:.2f} is off the head's flare ({pts[0][0]:.2f} to {pts[-1][0]:.2f})")


def mark(text, size, x, y, z, turn=0.0, deep=0.4):
    """A mark to cut into a test piece's top face at z (stage 21): text, size
    tall, bold, centred on (x, y), turned turn degrees, deep into it."""
    from build123d import FontStyle, Text
    txt = extrude(Text(text, font_size=size, font_style=FontStyle.BOLD), deep)
    return txt.moved(Rot(0, 0, turn)).moved(Pos(x, y, z - deep))


# Each test pair as it goes together, in the model's frame, filled by the test pieces' builders
# (stage 21; stage 23 adds each piece's print file, None for a bought part, the real board):
# {joint: [(piece, what, solid, the way it pulls off), ...]}. The how-tos draw them (test_howtos)
TEST_MATED = {}
# Each test piece's label (stage 23, scb-wmy; Adam, 10 Dec 2026: "if part A and another part go
# together... they should be called A1 and A2... if three parts go together, C1, C2, C3"): a
# letter for the joint, a number for the piece, the two side by side and lined up when the joint
# is home. {piece: [(label, its middle, its up, its face's normal), ...]}, model frame, by test_label()
TEST_LABELS = {}
# Each test piece's way from the model's frame to its print file's, filled by lay() (stage 23)
TEST_LAID = {}
# Test pieces from before the rule, with why each has no label; a reprint labels it first
TEST_UNLABELLED = {
    "test_switch_plate": "Test prints 3's switch plate piece, passed (9 Dec); on no plate, kept as printed",
    "test_led_channel": "Test prints 3's LED channel, passed (9 Dec); on no plate, kept as printed",
    "test_cap": "Test prints 5's cap, passed (9 Dec, scb-bni.1); kept as printed",
    **{f"test_socket_{round(f * 100)}": "Test prints 4's socket fit ladder, which set 0.25 (9 Dec); on no "
       "plate, kept as printed, its fit its mark" for f in P.TEST_SOCKET_FITS},
}


def test_label(piece, solid, text, size, origin, x_dir, normal, deep=0.4, inside=0.98):
    """solid with piece's label cut in (stage 23, scb-wmy): text, size tall,
    bold, deep into the face whose outward normal is normal, centred on
    origin and reading along x_dir, model frame. At least inside of it must
    be in the solid (less on a round face). Kept in TEST_LABELS."""
    n, x = Vector(*normal).normalized(), Vector(*x_dir).normalized()
    o = Vector(*origin)
    mk = mark_on(text, size, (o.X, o.Y, o.Z), (x.X, x.Y, x.Z), (n.X, n.Y, n.Z), deep)
    if vol(mk & solid) < inside * vol(mk):
        sys.exit(f"test label: {piece}'s {text} is only {vol(mk & solid):.1f} of {vol(mk):.1f} mm3 in it")
    o2 = o + n * 0.5                                # the 0.45 over it, off the face: nothing may stand there
    over = mark_on(text, size, (o2.X, o2.Y, o2.Z), (x.X, x.Y, x.Z), (n.X, n.Y, n.Z), 0.45)
    if vol(over & solid) > (1.0 - inside + 0.02) * vol(over):
        sys.exit(f"test label: {piece}'s {text} is covered: {vol(over & solid):.1f} of the {vol(over):.1f} mm3 "
                 "over it is solid")
    TEST_LABELS.setdefault(piece, []).append((text, o, n.cross(x), n))
    return solid - mk


def lay(piece, solid, *turns):
    """solid laid as piece prints: turned by each of turns in order, then
    laid() (its lowest point on z 0, centred on whole millimetres). The way
    from the model's frame goes in TEST_LAID (stage 23)."""
    q, way = solid, Location()
    for t in turns:
        q, way = q.moved(t), t * way
    bb = q.bounding_box()
    t = Pos(-round(bb.center().X), -round(bb.center().Y), -bb.min.Z)
    TEST_LAID[piece] = t * way
    return q.moved(t)


def test_label_checks(pieces):
    """Stage 23 (scb-wmy): every test piece written has one label, but those
    in TEST_UNLABELLED; no two share one; each is a joint's letter and the
    piece's number, the numbers 1 up; a joint's printed pieces are its
    TEST_MATED's, and two that go together have their labels side by side
    when home (within 30) and the same way up (within 40 degrees); each
    TEST_PRINTS label starts with its piece's. [failure, ...]"""
    fails = []
    seen = {}
    for n in [n for n, _ in pieces if n not in TEST_HELD]:
        labs = TEST_LABELS.get(n, [])
        if n in TEST_UNLABELLED:
            if labs:
                fails.append(f"test labels: {n} is in TEST_UNLABELLED but has {labs[0][0]}")
            continue
        if len(labs) != 1:
            fails.append(f"test labels: {n} has {len(labs)} labels ({', '.join(t for t, *_ in labs) or 'none'}), "
                         "not one")
            continue
        t = labs[0][0]
        if not re.fullmatch(r"[A-Z][1-9]", t):
            fails.append(f"test labels: {n}'s {t!r} is not a joint's letter and the piece's number")
        if t in seen:
            fails.append(f"test labels: {n} and {seen[t]} are both {t}")
        seen[t] = n
    for j in sorted({t[0] for t in seen}):
        nums = sorted(int(t[1:]) for t in seen if t[0] == j)
        if nums != list(range(1, len(nums) + 1)):
            fails.append(f"test labels: joint {j}'s pieces are numbered {nums}, not 1 up")
    for j, ps in TEST_MATED.items():
        printed = [q for q, _, _, _ in ps if q is not None]
        for q in printed:
            if TEST_LABELS.get(q) and TEST_LABELS[q][0][0][0] != j:
                fails.append(f"test labels: {q} goes with joint {j} but is labelled {TEST_LABELS[q][0][0]}")
        for a, b in zip(printed, printed[1:]):
            if not TEST_LABELS.get(a) or not TEST_LABELS.get(b):
                continue
            (ta, ca, ua, _), (tb, cb, ub, _) = TEST_LABELS[a][0], TEST_LABELS[b][0]
            if (ca - cb).length > 30.0:
                fails.append(f"test labels: {ta} and {tb} are {(ca - cb).length:.0f} apart home, not side by side")
            if ua.normalized().dot(ub.normalized()) < math.cos(math.radians(40.0)):
                fails.append(f"test labels: {ta} and {tb} are not the same way up home")
    for e in TEST_PRINTS:
        n = e["name"]
        if TEST_LABELS.get(n) and not e["label"].startswith(TEST_LABELS[n][0][0] + ":"):
            fails.append(f"test labels: {n}'s TEST_PRINTS label {e['label']!r} does not start "
                         f"{TEST_LABELS[n][0][0]}:")
    return fails


def write_test_pairs(folder):
    """Each test pair mated and pulled apart, for the instructions' pictures
    (stage 21): a group "<pair> mated" and "<pair> apart" each, the first
    piece orange and the second white. plynth shot --isolate draws one."""
    folder.mkdir(parents=True, exist_ok=True)
    groups = []
    x = 0.0
    for key, pieces in TEST_MATED.items():
        bb = Compound(children=[q for _, _, q, _ in pieces]).bounding_box()
        dx = x - bb.min.X
        for state, k in (("mated", 0.0), ("apart", 1.0)):
            kids = []
            for i, (piece, what, q, (px, py, pz)) in enumerate(pieces):
                lab = TEST_LABELS[piece][0][0] if TEST_LABELS.get(piece) else key
                kids.append(named(q.moved(Pos(dx + k * px, k * py + (0 if k == 0 else bb.size.Y + 60),
                                              k * pz)), f"{lab}: {what} ({state})", "test" if i == 0 else "white"))
            groups.append(Compound(children=kids, label=f"{key} {state}"))
        x += bb.size.X + 40
    export_gltf(Compound(children=groups, label="Test pairs"), str(folder / "assembly.glb"), binary=True)
    (folder / "viewer.json").write_text(json.dumps({"title": "Scribe Evolution test pairs", "floor_z": 0,
                                                    "storage_prefix": "scribe-test-pairs"}))


# Where each joint's how-to pictures look from: a direction towards the camera, model frame,
# chosen so both labels show in both pictures (stage 23, scb-1ov; test_howtos fails the build
# if one is hidden). A joint not here is seen from over its labels' faces (howto_view)
HOWTO_VIEW = {
    "A": (-0.55, 1.0, 0.35),        # from inside the head: A1 on the lid's inside, A2 on the rib's inner face
    "B": (0.45, -0.45, 0.77),       # down across the ring to B1 and B2 at its back left
    "C": (0.0, -0.34, 0.94),        # almost straight down, from the front: C2 hides in the others
    "D": (-0.95, -0.25, 0.17),      # low from the left, the one side D1 shows from, home and apart
    "E": (0.95, -0.25, 0.17),       # low from the right: E4 on the ladder shows home and apart
    "F": (-0.6, -0.45, 0.75),       # from the left, over F1 on the disc and F2 on the foot's ring
    "G": (1.0, 0.45, 0.3),          # from the key's side, where G1 and G2 are
    "H": (1.0, 0.0, 0.35),          # from the right: H1 on the front half's side, H2 on the back half's
}


def howto_view(joint):
    """HOWTO_VIEW's direction for joint; for one not there, from over its
    labels' faces and a little from the front left (stage 23)."""
    import numpy as np
    if joint in HOWTO_VIEW:
        return np.array(HOWTO_VIEW[joint], float)
    n = np.zeros(3)
    for q, *_ in TEST_MATED[joint]:
        if TEST_LABELS.get(q):
            v = TEST_LABELS[q][0][3]
            n += (v.X, v.Y, v.Z)
    return n / max(np.linalg.norm(n), 1e-9) + np.array([-0.3, -0.45, 0.5])


def loc_np(loc):
    """A Location as numpy (R, t): a point p goes to R @ p + t."""
    import numpy as np
    o = (loc * Pos(0, 0, 0)).position
    R = np.column_stack([[d.X, d.Y, d.Z] for d in ((loc * Pos(*e)).position - o
                                                   for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1)))])
    return R, np.array([o.X, o.Y, o.Z])


def plate_meshes(path):
    """{print file's name: (vertices, faces)} for each part of a plate's
    3MF as plynth plates wrote it (stage 23): its mesh in its own frame
    there, centred on x and y, its z kept. A part the 3MF moves within its
    object fails the build: nothing here guesses how."""
    import zipfile
    import xml.etree.ElementTree as ET
    import numpy as np
    m3 = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
    with zipfile.ZipFile(path) as z:
        model = ET.fromstring(z.read("3D/3dmodel.model"))
        cfg = ET.fromstring(z.read("Metadata/model_settings.config"))
    mesh = {}
    for ob in model.iter(m3 + "object"):
        me = ob.find(m3 + "mesh")
        if me is not None:
            mesh[ob.get("id")] = (
                np.array([[float(x.get(k)) for k in "xyz"] for x in me.iter(m3 + "vertex")]),
                np.array([[int(x.get(k)) for k in ("v1", "v2", "v3")] for x in me.iter(m3 + "triangle")]))
    out = {}
    for part in cfg.iter("part"):
        meta = {m.get("key"): m.get("value") for m in part.findall("metadata")}
        name = Path(meta["name"]).stem
        if [float(x) for x in meta["matrix"].split()] != [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]:
            sys.exit(f"how-tos: {path.name} moves {name} within its object ({meta['matrix']}), which "
                     "plate_meshes does not undo")
        if part.get("id") not in mesh:
            sys.exit(f"how-tos: {path.name}'s {name} has no mesh")
        out[name] = mesh[part.get("id")]
    return out


def test_howtos(folder, pieces):
    """A how-to sheet for each test plate (stage 23, scb-1ov; Adam, 10 Dec
    2026: "your diagram of head lid doesn't represent the part"), drawn
    from the plate's own meshes: plynth plates writes each plate's 3MF, as
    it is sent to the printer, and each joint whose pieces are on it is
    drawn from those meshes, moved from the bed back to where each sits in
    the model (TEST_LAID), pulled apart along its push and home, each
    piece tagged with its printed label where it is cut. A real part that
    goes with a joint, the RevA board, is drawn from its model and named
    as not printed. The build fails if a drawn piece is not the one
    printed (its box off its laid solid's or its place in the model by
    0.05, or its volume by 1%), if a joint is on no test plate, or if a
    label is hidden in either picture. pieces: write_test_print's.
    Returns ([{"file", "title"}, ...], fails, notes)."""
    import numpy as np
    import howto
    fails, notes, sheets = [], [], []
    r = subprocess.run(["plynth", "plates", str(folder), "--json", "--no-slice"], capture_output=True, text=True)
    if r.returncode:
        return [], [f"how-tos: plynth plates {folder} failed: {(r.stderr or r.stdout).strip()[-400:]}"], []
    plates = [p for p in json.loads(r.stdout)["plates"] if p.get("test")]
    laid = dict(pieces)
    drawn = {}                                   # piece: (plate, vertices in the model's frame, faces)
    for p in plates:
        for q, (v, f) in plate_meshes(folder / p["file"]).items():
            if q not in laid or q not in TEST_LAID:
                continue
            bb = laid[q].bounding_box()
            v = v + (bb.center().X, bb.center().Y, 0.0)
            lo, hi = np.array([bb.min.X, bb.min.Y, bb.min.Z]), np.array([bb.max.X, bb.max.Y, bb.max.Z])
            off = max(np.abs(v.min(0) - lo).max(), np.abs(v.max(0) - hi).max())
            t = v[f]
            mv = abs(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum()) / 6.0
            if off > 0.05 or abs(mv / vol(laid[q]) - 1.0) > 0.01:
                fails.append(f"how-tos: {p['name']}'s {q} is not its print file: its box is {off:.2f} off, its "
                             f"volume {mv:.0f} against {vol(laid[q]):.0f} mm3")
                continue
            R, tt = loc_np(TEST_LAID[q].inverse())
            drawn[q] = (p, v @ R.T + tt, f)
    for j, ps in TEST_MATED.items():
        for q, what, s, _ in ps:
            if q is None:
                continue
            if q not in drawn:
                fails.append(f"how-tos: joint {j}'s {q} is on no test plate, so it cannot be drawn")
                continue
            v = drawn[q][1]
            bb = s.bounding_box()
            off = max(np.abs(v.min(0) - (bb.min.X, bb.min.Y, bb.min.Z)).max(),
                      np.abs(v.max(0) - (bb.max.X, bb.max.Y, bb.max.Z)).max())
            if off > 0.05:
                fails.append(f"how-tos: {q} drawn from its plate is {off:.2f} off where it sits in the model")
    if fails:
        return [], fails, notes
    for old in folder.glob("howto_*.png"):
        old.unlink()
    for p in plates:
        rows = []
        for j, ps in TEST_MATED.items():
            if not any(q is not None and drawn[q][0] is p for q, *_ in ps):
                continue
            meshes, tags, legend, push = [], [], [], None
            for k, (q, what, s, pull) in enumerate(ps):
                pull = np.array(pull, float)
                if q is None:
                    vt, ft = s.tessellate(0.1, 0.3)
                    v, f, rgb = np.array([[a.X, a.Y, a.Z] for a in vt]), np.array(ft), howto.REAL_RGB
                    legend.append(("RevA", rgb, f"{what}, not printed"))
                else:
                    _, v, f = drawn[q]
                    lab, at, _, _ = TEST_LABELS[q][0]
                    rgb = howto.PIECE_RGB[1 + (int(lab[1:]) - 1) % 3]   # E4, E5: a ladder runs past 3
                    tags.append((lab, rgb, np.array([at.X, at.Y, at.Z]), pull, len(meshes)))
                    legend.append((lab, rgb, f"{what}: {q}" + ("" if drawn[q][0] is p else
                                                                f", on {drawn[q][0]['name']}")))
                if np.linalg.norm(pull) > 0:
                    c = (v.min(0) + v.max(0)) / 2
                    push = (c + pull * 0.85, c + pull * 0.2)
                meshes.append((v, f, rgb, pull))
            view = howto_view(j)
            fit = np.vstack([np.vstack([v, v + pl]) for v, _, _, pl in meshes])
            pics = {}
            for key, k in (("apart", 1.0), ("home", 0.0)):
                img, vw, pid = howto.render([(v + k * pl, f, rgb) for v, f, rgb, pl in meshes], view, 620, 470,
                                            fit=fit)
                items = [(lab, rgb, at + k * pl) for lab, rgb, at, pl, _ in tags]
                for lab, rgb, at, pl, i in tags:
                    if not howto.seen(pid, vw, at + k * pl, i):
                        fails.append(f"how-tos: {lab} is hidden in joint {j}'s {key} picture; turn HOWTO_VIEW['{j}']")
                pics[key] = (img, vw, items) + ((push,) if key == "apart" else ())
            steps = " ".join(e["note"] for q, *_ in ps for e in TEST_PRINTS if e["name"] == q)
            rows.append({"title": f"Joint {j}", "steps": steps, "legend": legend, **pics})
            notes.append(f"how-to: joint {j} drawn on {p['name']} from {', '.join(q for q, *_ in ps if q)}")
        if not rows:
            notes.append(f"how-to: {p['name']} has no joint to draw ({', '.join(x['name'] for x in p['parts'])})")
            continue
        out = folder / f"howto_{p['id']}.png"
        howto.sheet(f"How-to: {p['name']}", f"Drawn from {p['file']}, the meshes sent to the printer. "
                    "The arrow is the push.", rows, out)
        sheets.append({"file": out.name, "title": f"How-to: {p['name']}"})
    return sheets, fails, notes


def mark_on(text, size, origin, x_dir, normal, deep=0.4):
    """A mark cut deep into a face whose outward normal is normal, centred
    on origin, its text running along x_dir (stage 21)."""
    from build123d import FontStyle, Text
    pl = Plane(origin=origin, x_dir=x_dir, z_dir=normal)
    txt = pl * Text(text, font_size=size, font_style=FontStyle.BOLD)
    return extrude(txt, amount=deep, dir=tuple(-c for c in normal))


def biggest(shape):
    """The largest solid of shape (a window cut from a part can leave crumbs)."""
    return max(shape.solids(), key=lambda q: q.volume)


def base_lid_test():
    """Test prints 10, B (stage 21, scb-fa4): the base's lid's snaps whole, as
    the guide asks after Test prints 9's lone hooks slid apart. The lid's rim
    all round: its floor whole TEST_RIM in from the outside, TEST_WEB thick
    inside that (the lid's whole floor keeps it round), the lip, the four arms
    in their slots and the pry notch; underside down as the lid prints. And
    the base's foot all round, up to the LED band's shelf at its full
    thickness, which stiffens the ring as it does the base: its wall, its
    four catches and the corbels' feet, the back's openings closed so the
    ring is whole; bottom down as the base prints. B is cut into each at 135
    degrees, the rim's on its floor inside the lip, the band's on its top:
    set the two marks together and the arms meet their catches.
    Returns [(name, laid solid)]."""
    outer, lip = lid_floor_and_lip()
    a, b_ = ell_ab(P.LID_FLOOR)
    r = P.TEST_RIM
    rim = outer - extrude(Plane.XY.offset(P.TEST_WEB) * Ellipse(a - r, b_ - r), 5.0) + lip
    slots, rooms = base_snap_rooms()
    rim = rim - slots - rooms + base_lid_arms() - base_pry_notch()
    z_top = P.LED_BAND_Z[0] - 1.2                     # the channel floor's underside: the shelf in full
    band = base()[0] & Box(200, 200, z_top - P.LID_FLOOR).moved(Pos(0, 0, (z_top + P.LID_FLOOR) / 2))
    zs = [P.LID_FLOOR + i * (z_top - P.LID_FLOOR) / 4 for i in range(5)]
    band += (ell_loft(zs, 0.0) - ell_loft([P.LID_FLOOR - 1] + zs[1:-1] + [z_top + 1], WALL)) & \
        port_sector(P.LID_FLOOR, z_top)
    band = biggest(band)
    t = math.radians(135.0)
    along = (math.cos(t - math.pi / 2), math.sin(t - math.pi / 2), 0.0)   # each reads round, its top out
    w_in = WALL + P.FIT + 2.0                          # the lip's inner face, in from the outside
    r_m = ell_r((a - (w_in + r) / 2, b_ - (w_in + r) / 2), t)
    rim = test_label("test_base_lid_rim", rim, "B1", 5.5, (r_m * math.cos(t), r_m * math.sin(t), P.LID_FLOOR),
                     along, (0, 0, 1))
    a9, b9 = ell_ab(z_top)
    r_b = ell_r((a9 - LED_W_THICK / 2, b9 - LED_W_THICK / 2), t)
    band = test_label("test_base_lid_band", band, "B2", 7.0, (r_b * math.cos(t), r_b * math.sin(t), z_top),
                      along, (0, 0, 1))
    TEST_MATED["B"] = [("test_base_lid_rim", "the lid's rim", rim, (0, 0, -25)),
                       ("test_base_lid_band", "the base's foot", band, (0, 0, 0))]
    return [("test_base_lid_rim", lay("test_base_lid_rim", rim)), ("test_base_lid_band", lay("test_base_lid_band", band))]


def plate_test():
    """Test prints 10, C (stage 21, scb-aeh): the switch plate's snaps whole.
    The real plate, bottom down as it prints, its six arms standing on the
    bed; and a band of the base round all three corbels' catches and the
    back's tongue slots, from 3.0 under the plate's underside to 0.6 over
    the lintels, bottom down as the base prints, the back's openings closed
    so the ring is whole. Stage 23 (scb-wmy): C1 is cut into the plate's
    top on the front split, past C's arrow, and C2 into the top of a tab on
    the band's outside there, standing on the bed (the band's own top is
    1.7 wide), so the two sit side by side home. Returns [(name, laid
    solid)]."""
    pl = plate()[0]
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    z0, z1 = PLATE_BOT - 3.0, z_c + P.PLATE_LINTEL + 0.6
    band = base()[0] & Box(200, 200, z1 - z0).moved(Pos(0, 0, (z0 + z1) / 2))
    zs = [z0 + i * (PLATE_BOT - z0) / 3 for i in range(4)]
    band += ((ell_loft(zs, 0.0) - ell_loft([z0 - 1] + zs[1:-1] + [PLATE_BOT + 1], WALL)) &
             port_sector(z0, PLATE_BOT)) - plate_slots()
    t = math.radians(90.0 + P.SPLIT_TURN)              # the front split, C's arrow's
    u, along = (math.cos(t), math.sin(t)), (math.sin(t), -math.cos(t), 0.0)   # each reads round, its top out
    r0, r1 = min(outside_r(z0, t), outside_r(z1, t)) - 0.6, outside_r(z1, t) + 9.0
    tab = Box(r1 - r0, 14.0, z1 - z0).moved(Pos((r0 + r1) / 2, 0, (z0 + z1) / 2)).moved(Rot(0, 0, math.degrees(t)))
    band = biggest(band + (tab - ell_loft([z0 - 1, (z0 + z1) / 2, z1 + 1], WALL)))
    pl = test_label("test_plate", pl, "C1", 7.0, (34.0 * u[0], 34.0 * u[1], PLATE_TOP), along, (0, 0, 1))
    rm = (outside_r(z1, t) + r1) / 2
    band = test_label("test_plate_band", band, "C2", 6.0, (rm * u[0], rm * u[1], z1), along, (0, 0, 1))
    TEST_MATED["C"] = [("test_plate", "the switch plate", pl, (0, 0, 30)),
                       ("test_plate_band", "the base's band", band, (0, 0, 0))]
    return [("test_plate", lay("test_plate", pl)), ("test_plate_band", lay("test_plate_band", band))]


def board_test():
    """Test prints 10, D (stage 21, scb-aeh): the board on the lid. The lid's
    floor under the board and TEST_BOARD_MARGIN past its edge, with the four
    bosses and their pegs (PEG_D), the four hooks in their slots and the
    pins' reliefs; no ballast pockets or feet's recesses; underside down as
    the lid prints. The real RevA board goes on it. D is cut into the
    floor's top under the board. Returns [(name, laid solid)]."""
    m = P.TEST_BOARD_MARGIN
    cx, cy = pcb_xy(0, 0)
    keep = Cylinder(P.PCB_R + m, 40).moved(Pos(cx, cy, 15)) - \
        Box(200, 100, 50).moved(Pos(cx, cy + P.PCB_FLAT + m + 50, 15))
    w = WALL + P.FIT + 2.0                                      # inside the lid's lip
    (a0, b0), (a1, b1) = ell_ab(P.LID_FLOOR), ell_ab(4.5)
    keep &= extrude(Plane.XY.offset(-1) * Ellipse(min(a0, a1) - w - 0.2, min(b0, b1) - w - 0.2), 40)
    jig = biggest(lid(whole=False)[0] & keep)
    jig = test_label("test_board_jig", jig, "D1", 12.0, (*test_board_mark_xy(), P.LID_FLOOR), (1, 0, 0), (0, 0, 1))
    TEST_MATED["D"] = [(None, "the real RevA board", ref_pcb()[0], (0, 0, 30)),
                       ("test_board_jig", "the lid's floor", jig, (0, 0, 0))]
    return [("test_board_jig", lay("test_board_jig", jig))]


def test_board_mark_xy():
    """Where D goes on the jig's floor (stage 21): under the board, 12 in
    front of its middle, clear of the pins' reliefs and the bosses."""
    return pcb_xy(0.0, -12.0)


def peg_ladder():
    """Test prints 10, E (stage 21, scb-aeh): the board's peg fit, one bar a
    size in PEG_LADDER. Each bar is the lid's floor from H1 to H2, their two
    bosses and a peg on each (64.1 apart, as the board's holes), the pins'
    reliefs let into it; it prints as the lid, underside down. Each size,
    "3.05", is cut into the bar's top between H1's boss and J10's relief.
    Returns [(name, laid solid)]."""
    (x1, y1), (x2, y2) = pcb_xy(*P.PCB_HOLES["H1"]), pcb_xy(*P.PCB_HOLES["H2"])
    L, ang = math.hypot(x2 - x1, y2 - y1), math.degrees(math.atan2(y2 - y1, x2 - x1))
    w = P.BOSS_D + 3.0                               # the bosses' feet
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    out = []
    for d in P.PEG_LADDER:
        bar = Box(L + w, w, P.LID_FLOOR).moved(Rot(0, 0, ang)).moved(Pos(mx, my, P.LID_FLOOR / 2))
        bosses = None
        for x, y in ((x1, y1), (x2, y2)):
            bar += boss(x, y)
            b = Cylinder(P.BOSS_D / 2, 10).moved(Pos(x, y, 5))
            bosses = b if bosses is None else bosses + b
        for f in P.PCB_PIN_FIELDS.values():
            bar -= pin_field(f, P.LID_RELIEF_MARGIN, P.LID_FLOOR - P.LID_RELIEF, P.LID_RELIEF + 1.6) - bosses
        for x, y in ((x1, y1), (x2, y2)):
            pg, g = peg(x, y, d)
            bar = bar - g + pg
        u = math.radians(ang)                        # J10's pins' relief is the bar's middle
        mk = mark(f"{d:.2f}", 6.0, mx - 19.0 * math.cos(u), my - 19.0 * math.sin(u), P.LID_FLOOR, ang)
        if vol(mk & bar) < 0.98 * vol(mk):
            sys.exit(f"peg ladder: its {d:.2f} is only {vol(mk & bar):.1f} of {vol(mk):.1f} mm3 in the bar")
        bar -= mk
        name = f"test_pegs_{round(d * 100)}"         # stage 23 (scb-wmy): E1 to E5, past J10's relief
        bar = test_label(name, bar, f"E{len(out) + 1}", 6.0, (mx + 19.0 * math.cos(u), my + 19.0 * math.sin(u),
                                                              P.LID_FLOOR), (math.cos(u), math.sin(u), 0), (0, 0, 1))
        if round(d * 100) == round(P.PEG_D * 100):
            TEST_MATED["E"] = [(None, "the real RevA board", ref_pcb()[0], (0, 0, 30)), (name, f"the {d:.2f} bar", bar,
                                                                                        (0, 0, 0))]
        out.append((name, lay(name, bar)))
    if "E" not in TEST_MATED:
        sys.exit(f"peg ladder: PEG_D {P.PEG_D} is none of its bars {P.PEG_LADDER}")
    return out


def head_lid_test():
    """Test prints 10, A (stage 21, scb-fa4): the head's lid's snaps whole.
    The lid, its arms and its crush ribs, TEST_LID_THIN taken off its inside
    face away from the arms' posts; no rocker opening (the rocker moves to
    the head's underside, scb-s0v); outer face down as it prints. And the
    body's back round the opening, cut 1.0 in front of the arms' tops: the
    back's rounds, the walls, the four ribs and their lips, the pry notch;
    the socket's sleeve left out over the floor; front down (its cut face on
    the bed) as the body prints. Each hook's rib is held by the back it
    joins, as in the body. Stage 23 (scb-wmy): A1 is cut into the lid's
    inside, bottom right seen from behind, and A2 into the bottom right
    rib's inner face, so A1 stands over A2 home (until then an A on each,
    the frame's on its right side's outside). Returns [(name, laid solid)]."""
    (cx, cy, cz), (w, d, h) = head_box()
    hx, hz, y_out = head_seam()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    y_cut = y_top + 1.0
    frame = head_local(guide=False)[0] & Box(w + 2, y_cut - y_out + 1, h + 2).moved(
        Pos(cx, (y_cut + y_out - 1) / 2, cz))
    r_sl = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    frame -= Box(2 * (r_sl + 1.5), 200, P.STEM_SPIGOT_L + 4).moved(
        Pos(0, 0, HEAD_Z0 + P.HEAD_WALL + 0.01 + (P.STEM_SPIGOT_L + 4) / 2))  # the sleeve, over the floor
    frame = biggest(frame)
    t, F = P.HEAD_WALL, P.FIT
    lid_ = Box(2 * hx - 2 * F, t, 2 * hz - 2 * F).moved(Pos(cx, y_out + t / 2, cz)) + lid_crush_ribs()
    thin = P.TEST_LID_THIN
    lid_ -= Box(2 * (hx - 5.0), thin + 1, 2 * 21.0).moved(Pos(cx, y_p - thin + (thin + 1) / 2, cz))
    lid_ += lid_arms()
    # A1 on the lid's thinned inside, A2 on the bottom right rib's inner face (from behind: x
    # +; A's arrow on the real parts is on the left), each reading from the front, its top up
    x_r = P.LID_SNAP_X - P.LID_RIB[0] / 2
    lid_ = test_label("test_head_lid", lid_, "A1", 12.0, (x_r - 2.0, y_p - thin, cz - a_out + P.HOOK_T + 13.0),
                      (-1, 0, 0), (0, 1, 0))
    frame = test_label("test_head_lid_frame", frame, "A2", 6.0, (x_r, y_g - 4.0, cz - A - 0.9 - 3.0),
                       (0, -1, 0), (-1, 0, 0))
    TEST_MATED["A"] = [("test_head_lid", "the lid", lid_, (0, -40, 0)),
                       ("test_head_lid_frame", "the body's back", frame, (0, 0, 0))]
    # laid as each prints: Rot(90) takes (x, y, z) to (x, -z, y), the lid's outer face down;
    # Rot(-90) takes them to (x, z, -y), the body's front down
    return [("test_head_lid", lay("test_head_lid", lid_, Rot(90, 0, 0))),
            ("test_head_lid_frame", lay("test_head_lid_frame", frame, Rot(-90, 0, 0)))]


def test_led_channel():
    """The LED channel test (stage 6): an arc of the real base, TEST_LED_ARC
    along the wall at the strip, from 1 below the band's 45 degree shelf to 2
    above the strip's top. It prints as the base does, bottom down, so its
    shelf and the U channel's lip are the base's own overhangs. Push the 5.0 x
    2.6 strip in from above or from an end, and light it: the cover is the
    base's 3.0 of white PLA."""
    b = base()[0]
    z_strip = P.LED_BAND_Z[0] + P.LED_STRIP_W / 2
    lo = P.LED_BAND_Z[0]
    z0 = lo - 1.2 - (LED_W_THICK - WALL) - 1.0
    z1 = lo + P.LED_STRIP_W + 2.0
    mid = 45.0 + P.SPLIT_TURN                      # between two corbels, which turn with the splits
    c = math.radians(mid)
    r = ell_r(ell_ab(z_strip), c) - WALL - 0.2
    h = P.TEST_LED_ARC / 2 / r
    R = 80
    wedge = extrude(Plane.XY.offset(z0) * make_face(Polyline(
        (0, 0), (R * math.cos(c - h), R * math.sin(c - h)), (R * math.cos(c), R * math.sin(c)),
        (R * math.cos(c + h), R * math.sin(c + h)), close=True)), z1 - z0)
    piece = b & wedge
    strip = led_path()[0] & wedge
    if vol(piece & strip) > 0.001:
        sys.exit(f"LED channel test: the strip does not fit the channel ({vol(piece & strip):.2f} mm3)")
    return laid(piece.moved(Rot(0, 0, -mid)))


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
    as the parts are (write_prints), the 3MF the STL's mesh, each checked
    true to its solid at a quarter, half and three quarters of its height,
    and slicechecked (scb-m84: until stage 21 they were meshed as build123d
    asks, so Test prints 9's files stayed as printed). Returns the pieces,
    the slicecheck's output and the failures."""
    import trimesh
    files, fails, true = [], [], []
    checks = SliceChecks()
    tol, ang = P.PRINT_MESH
    pieces = test_print()
    fails += test_label_checks(pieces)              # stage 23 (scb-wmy)
    print("   test pieces' labels (scb-wmy): " + ", ".join(
        f"{TEST_LABELS[n][0][0]} {n}" for n, _ in pieces if TEST_LABELS.get(n)))
    folder.mkdir(parents=True, exist_ok=True)
    for name, part in pieces:
        if name in TEST_HELD:
            print(f"HELD: {name} is not written as a print file: {TEST_HELD[name]}")
            continue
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


def mesh_afresh(shape, tol, ang):
    """Mesh shape's B-rep afresh, at a linear deflection of tol mm (absolute)
    and an angular one of ang rad, and return it (scb-7hy). Two things made
    the print files coarser than asked: build123d's export_stl, Mesher and
    tessellate ask OCCT for a RELATIVE deflection (tol times each face's
    size), and OCCT keeps any mesh a shape already has that is fine enough by
    that measure, whatever its angle. So the old mesh is dropped here and
    the new one made absolute; export_stl and tessellate then keep it.
    Mesher meshes a copy, so it never sees this mesh (write_prints)."""
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    BRepTools.Clean_s(shape.wrapped)
    BRepMesh_IncrementalMesh(shape.wrapped, tol, False, ang, True)
    return shape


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
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCP.GCPnts import GCPnts_UniformAbscissa
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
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


def laid(part):
    """A part as modelled, its lowest point on z 0 and centred on whole millimetres."""
    bb = part.bounding_box()
    return part.moved(Pos(-round(bb.center().X), -round(bb.center().Y), -bb.min.Z))


def laid_shift(part):
    """How far laid() moves part up: model z = laid z - this."""
    return -part.bounding_box().min.Z


def print_parts():
    """The parts' print files, each laid as it prints: the base bottom down (the
    lid's side, its collar and rim up); the stem upright on its pole's foot,
    the socket opening on the bed and the tilted top with its spigot up; the
    head body front down (stage 17c), its lid outer face down."""
    body, lid_ = head_local()
    # the switch plate bottom down, its spigot and stop ribs up; each cap on its
    # flat underside, dome up, as test_cap (scb-iu4: neither had a print file).
    # The four caps are one shape turned 90 degrees apart, so each file is the same.
    c = cap_laid()[0]
    return [("base", laid(base()[0])), ("stem_h1", laid(stem_halves()[0])), ("stem_h2", laid(stem_halves()[1])), ("lid", laid(lid()[0])),
            ("head_body", laid(body.moved(Rot(-90, 0, 0)))), ("head_lid", laid(lid_.moved(Rot(90, 0, 0)))),
            ("switch_plate", laid(plate()[0]))] + [(f"cap_{k + 1}", c) for k in range(4)]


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
    return {n for n, _ in pieces if n not in TEST_HELD}


def write_prints(folder=OUT):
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
    from slicecheck import THIN, THIN_AREA, THIN_LAYERS, describe_thin
    files, fails, true = [], [], []
    checks = SliceChecks()
    tol, ang = P.PRINT_MESH
    scans = {}
    for name, part in print_parts():
        stl = folder / f"{name}.stl"
        mesh_afresh(part, tol, ang)
        export_stl(part, str(stl), tolerance=tol, angular_tolerance=ang)
        trimesh.load(str(stl)).export(str(folder / f"{name}.3mf"))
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
    counts = []
    for name, pr in scans.items():
        pr = pr.result()
        out = pr.stdout
        if pr.returncode:
            fails.append(f"thin walls: the scan of {name}.stl stopped ({pr.returncode})")
            continue
        found = json.loads(out)
        if name == "cap_1":
            f_, n_ = cap_thin_walls(folder / f"{name}.stl", cap_laid()[1], found)
            fails += f_
            print("  ", n_[0])
            continue
        counts.append(f"{name} {len(found)}")
        fails += [f"thin walls: {name}.stl, {describe_thin(f)}" for f in found]
    print(f"   thin walls (scb-21j, every part's print file but cap 1's, above): places under {THIN:g} "
          f"over {THIN_AREA:g} mm2 a layer for {THIN_LAYERS} layers or more: " + ", ".join(counts))
    print(f"   print files true to their solids (scb-7hy, worst of 3 sections each, the base's also at model z 13; "
          f"need {P.PRINT_TRUE:g}): "
          + ", ".join(true))
    return [f.stem for f in files], sc, fails


# Checks that fail today and wait for the owner (stage 5): each is printed as
# OPEN with its reason instead of stopping the build. Take a key out once he
# has chosen, so the check gates again.
OPEN = {
}

# Checks taken out with what they checked: printed on every build so nobody
# looks for them (stage 18).
RETIRED = {
    "rocker clash": "scb-d5u: the rocker left the base (it fits nowhere there against the real RevA); its "
                    "pad, opening, clash check and panel test went with it. Its numbers stay in params.py for "
                    "the head (scb-c8g); its leads go up the bore (bore_passes)",
    "lid magnets": "scb-yx3 (stage 19): the base's lid snaps on; its six magnets, their bosses, sockets, "
                   "pockets, polarity marks, the base's print pause, their checks (the key by bosses, the "
                   "pause's layer) and Test prints 7 went with them. base_snap_checks keys the lid now",
}

# Test pieces taken out with what they tested (Test prints 7, the magnet joints,
# in stage 19) need no list: prune_prints deletes every print file the build
# no longer writes (scb-bli).


# (scb-0md, 9 Dec 2026: base.stl was here from stage 4 for its two back-wall
# openings' flat tops; their 45 degree roofs print, and it is gated again)
NOT_GATED = {
}


PART_PRINTS = [
    {"name": "base", "label": "Base shell", "file": "base.3mf", "filament": {"material": "PLA", "colour": "white"},
     "note": "Bottom down, the collar up; no supports and no pause (stage 19: the magnets went). The lid snaps "
             "up into it over the four catches at its foot, and the switch plate down onto the three at its "
             "corbels"},
    {"name": "stem_h1", "label": "Stem, front half (H1)", "file": "stem_h1.3mf",
     "filament": {"material": "PLA", "colour": "white"},
     "note": "Upright on its foot, the seam face vertical, a brim; the tilted top and its spigot up. Lay the "
             "LED strip in its housing on the half's inside wall"},
    {"name": "stem_h2", "label": "Stem, back half (H2)", "file": "stem_h2.3mf",
     "filament": {"material": "PLA", "colour": "white"},
     "note": "Upright on its foot, the seam face vertical, a brim; the tilted top and its spigot up. Lay the "
             "leads in it, click H1 on over the four snap arms, then push the stem into the base and the head "
             "on top"},
    {"name": "lid", "label": "Lid", "file": "lid.3mf", "filament": {"material": "PLA", "colour": "white"},
     "note": "Underside down, the board's bosses and pegs up, its eight snap arms standing on the bed in their "
             "slots; no supports. Six bumper feet in its recesses. Press the board down onto the pegs until its "
             "four hooks click over its edge (push each out with a thumbnail to lift it off). It goes on one way "
             "round only and snaps up into the base; a coin in the notch at the back levers it off. Ballast (scb-qog, won't do: the filler is not planned; steel "
             "balls set in epoxy, or tungsten putty pressed in): fill the pockets level with their rims, which "
             "stop 1.0 under the board"},
    {"name": "head_body", "label": "Head body", "file": "head_body.3mf", "filament": {"material": "PLA", "colour": "white"},
     "note": "Front down, the printer's port on the bed and the open back up; no supports. The rocker clips "
             "into the pod under its floor from below; the lid snaps into its back"},
    {"name": "head_lid", "label": "Head lid", "file": "head_lid.3mf", "filament": {"material": "PLA", "colour": "white"},
     "note": "Outer face down, its four snap arms up; no supports. It snaps into the head body's back; a "
             "coin in the notch under its bottom edge levers it out"},
    {"name": "switch_plate", "label": "Switch plate", "file": "switch_plate.3mf",
     "filament": {"material": "PLA", "colour": "white"},
     "note": "Bottom down, the spigot and the stop ribs up, its six snap arms standing on the bed in their "
             "slots; no supports. Four switches and eight stabilisers clip in from above. It tilts into the "
             "base back first, its two tongues into their slots, and clicks onto the three corbels' catches "
             "when pressed down at each. To take it out, caps off: push each arm in with a fingernail, the "
             "front catch's first, lifting that side, then tilt it up and draw it forward"},
] + [{"name": f"cap_{k}", "label": f"Key cap {k}", "file": f"cap_{k}.3mf", "filament": {"material": "PLA", "colour": "white"},
      "note": "Underside down, dome up (the four caps are the same shape)"} for k in range(1, 5)]


# Test pieces modelled but not printable yet: no print file, no plate, not in
# the slicecheck. Take the key out once the owner has decided.
TEST_HELD = {
}


def waiting_checks(failed, full):
    """OPEN, NOT_GATED and TEST_HELD each wait on something, named by its
    bead (scb-vlv: the tip's reason went on citing scb-wa6 after it closed).
    Each bead they cite must still be open, read with bd from BEADS_DIR, and
    in a full build each OPEN key's check must still fail, or it comes out of
    OPEN. failed: the keys of the checks that failed. [failure, ...]"""
    import os
    cites = {}
    for where, d in (("OPEN", OPEN), ("NOT_GATED", NOT_GATED), ("TEST_HELD", TEST_HELD)):
        for k, why in d.items():
            for b in re.findall(r"\bscb-[a-z0-9]+(?:\.[0-9]+)*", str(why)):
                cites.setdefault(b, []).append(f"{where} {k!r}")
    out = []
    if cites:
        if not os.environ.get("BEADS_DIR"):
            return [f"beads: BEADS_DIR is not set, so {', '.join(sorted(cites))} cannot be read"]
        r = subprocess.run(["bd", "show", *sorted(cites), "--json"], capture_output=True, text=True)
        if r.returncode:
            return [f"beads: bd show {' '.join(sorted(cites))} failed: {r.stderr.strip()[:300]}"]
        for b in json.loads(r.stdout):
            if b["status"] == "closed":
                out.append(f"beads: {', '.join(cites[b['id']])} cites {b['id']}, which is closed; "
                           "say what it waits on now")
    if full:
        out += [f"OPEN: {k!r}'s check passes now; take it out of OPEN" for k in OPEN if k not in failed]
    return out


# the owner's teal green ELEGOO Matte PLA (reel r7a68e1ea, AMS slot 3), for the
# stage 10 button test, so it is told apart from the earlier white prints
TEAL = {"material": "PLA", "colour": "Teal green", "hex": "#00897B"}

# Printed on Test prints 3 (9 Dec) and passed: the switch plate piece (14.30
# hole), the rocker panel (retired in stage 18 with the rocker's move to the
# head) and the LED channel. Test prints 4, the socket fit ladder, answered the
# fit: 0.25 (Adam, 9 Dec). The plate piece's, the channel's and the ladder's
# print files are still written and slicechecked, but they are on no plate.
# Test prints 5 passed too (Adam, 9 Dec, 16:50, scb-bni.1): "the key cap works
# and the centeredness is absolutely rock solid".
TEST_PRINTS = [
    {"name": "test_cap", "label": "Button test: cap 1, centred", "file": "test_cap.3mf",
     "test": True, "plate": "Test prints 5", "filament": TEAL,
     "note": "Underside down, dome up, as the real caps. The switch in the cap's middle, a stabiliser "
             "either side (stage 11). Socket fit 0.25 on the switch and both stabilisers. Try it on "
             "Test prints 3's switch plate piece with the switch and stabilisers fitted"},
]


TEST_PLATES = [{"name": "Test prints 5", "filament": TEAL,
                "note": "Cap 1, centred, at socket fit 0.25: does it sit square and press evenly on the "
                        "switch and both stabilisers? Passed (Adam, 9 Dec): it works, and sits rock solid"}]


# the owner's black ELEGOO PLA+ (reel r5146944b, AMS slot 4), for Test prints 6
BLACK = {"material": "PLA+", "colour": "Black", "hex": "#1A1A1A"}

# Test prints 6 (scb-sjo, the stem's two snap joints) passed (Adam, 9 Dec): both clicked, held,
# did not wobble or twist, and went in one way round. Test prints 9 (stage 17c, scb-2aw; stage
# 19, scb-yx3) was each lid's snap as one hook cut from its part, and joint 2's head piece printed
# on its side: the joint passed, both lids' hooks failed (Adam, 9 Dec, scb-fa4: "one way it kind
# of catches the other way it slides until it catches again"). Their pieces are made afresh for
# Test prints 10 (stage 21): the lids' with the one hook, tested whole; the joints' with their
# release faces (scb-z2i)

# Test prints 10 (stage 21): each lid's snaps whole (scb-fa4), then the board's and the key
# plate's (scb-aeh), and both stem joints as they come apart (scb-z2i)
TEST_PRINTS += [{"name": n, "label": lab, "file": f"{n}.3mf", "test": True, "plate": "Test prints 10",
                 "filament": BLACK, "note": note} for n, lab, note in (
    ("test_head_lid", "A1: the head's lid",
     "Outer face down, as the lid, its four arms up; A1 on its inside. No rocker opening: the rocker moves "
     "to the head's underside (scb-s0v)"),
    ("test_head_lid_frame", "A2: the head body's back, round the opening",
     "Front down, as the head body: it stands on its cut edge, the back's rounds up; A2 on the bottom "
     "right rib's inner face, seen from behind. Put the lid's arms into the opening, A1 by A2, and push "
     "it in square until all four click and it sits flush on the ribs' ends. A coin in the notch under "
     "its bottom edge levers it out"),
    ("test_base_lid_rim", "B1: the base's lid, its rim",
     "Underside down, as the lid: its four arms stand on the bed in their slots; B1 on its floor"),
    ("test_base_lid_band", "B2: the base's foot",
     "Bottom down, as the base: its four catches rise from the bed inside the wall; B2 on its top. Set "
     "B1 by B2 and push the rim up into it until all four click and it sits tight on the foot. A coin "
     "in the notch at the back levers it off"),
    ("test_plate", "C1: the switch plate, whole",
     "Bottom down, as the plate: its six snap arms stand on the bed in their slots, two at each corbel; "
     "C1 on its top at the front, by the arrow"),
    ("test_plate_band", "C2: the base's band round the plate",
     "Bottom down, as the base: three catches on its wall, the two tongue slots at the back; C2 on a tab "
     "outside it at the front. Tilt the plate in back first, its tongues into the slots, C1 by C2, then "
     "press it down at "
     "each catch until both its hooks click under their lintels. To take it out: push each arm in with a "
     "fingernail between it and the wall, the front catch's first, lifting that side; then tilt it up and "
     "draw it forward"),
    ("test_board_jig", "D1: the lid's floor under the board",
     "Underside down, as the lid: its four hooks' arms stand on the bed in their slots; D1 on its floor, "
     "under the board. Set the real RevA board on the pegs, its flat to the flat's two hooks, and press "
     "it down until all four hooks click over its edge and it sits on the bosses. To take it off: push "
     "each hook out with a thumbnail and lift that side"),
    ) + tuple((f"test_pegs_{round(d_ * 100)}", f"E{i_ + 1}: the {d_:.2f} peg bar",
               f"Underside down, as the lid; {d_:.2f} and E{i_ + 1} on its top. Press the real board's H1 and H2 holes "
               f"(the two nearest its flat, 64.1 apart) down over both pegs: the size to keep goes "
               f"on with a firm push, stays put and comes off by hand") for i_, d_ in enumerate(P.PEG_LADDER)) + (
    ("test_joint1_plate", "F1: joint F, the plate's spigot",
     "Bottom down, as the plate, the spigot up; F1 on its disc, F's arrow up the key. Made afresh: its "
     "hooks now have release faces"),
    ("test_joint1_foot", "F2: joint F, the stem's foot",
     "Upright, the socket's mouth on the bed, as the stem; F2 up its side. Push the spigot up into it, "
     "F1 by F2, the key in its slot, until both hooks click; then pull them apart, firmly: the hooks' 45 "
     "degree release faces let go"),
    ("test_joint2_stem", "G1: joint G, the stem's top",
     "Upright, as the stem; G1 up its side over the key, G's arrow up the key"),
    ("test_joint2_head", "G2: joint G, the head's sleeve",
     "On its side, as the head body; G2 and G's arrow up the sleeve's flat side. Push the stem's top "
     "into the sleeve, G1 by G2, the key in its slot, until both hooks click; then pull them apart, "
     "firmly: the hooks' 35 degree release faces let go"),
    )]
TEST_PRINTS += [{"name": n, "label": lab, "file": f"{n}.3mf", "test": True, "plate": "Test prints 11",
                 "filament": BLACK, "note": note} for n, lab, note in (
    ("test_seam_front", "H1: the stem's front half, a length",
     "Upright on its cut end, the seam face vertical, a brim; H1 up its right side. The tongue and the notches "
     "over each hook are on this half; the strip's housing is on its inside wall."),
    ("test_seam_back", "H2: the stem's back half, a length",
     "Upright on its cut end, the seam face vertical, a brim; H2 up its right side. Its two snap arms stand "
     "in the groove. Hold H1 over H2, H1 by H2, the tongue over the groove, and push H1 onto H2 along the "
     "seam until both arms click, one after the other; then pull them apart, firmly: the hooks' 45 degree "
     "faces let go."),
    )]
TEST_PLATES += [{"name": "Test prints 11", "filament": BLACK,
                 "note": "Stage 25c. H, the stem's two halves (scb-4zi): a length of each, printed upright as the "
                         "real halves are. Does H1 push onto H2 with two clicks, sit without rattle or "
                         "twist, hold when pulled, and come apart with a firm pull without breaking an arm? "
                         "And did both print: the arms (1.2 thick, 12 long, standing free), the tongue (1.6) "
                         "and the notches over the hooks?"}]
TEST_PLATES += [{"name": "Test prints 10", "filament": BLACK,
                 "note": "Stage 21. A and B, each lid's snaps whole (Test prints 9's lone hooks slid off, "
                         "scb-fa4): does each lid push on with four clicks, sit without rattling, hold when "
                         "pulled, and come off with a coin without breaking? C, the switch plate whole in a "
                         "band of the base (scb-aeh): does it click home at all three catches, hold when "
                         "pulled up by its spigot, and come out again with a fingernail? D, the board on the "
                         "lid's floor (scb-aeh): does it press on with four clicks, sit without rattle, and lift "
                         "off with the hooks pushed out? E, the pegs 3.00 to 3.20: which goes into the board's "
                         "holes with a firm push and holds? That size becomes PEG_D. F and G (1 and 2 "
                         "until stage 23), the stem's joints afresh (scb-z2i): do they still click, sit without wobble, and now pull apart "
                         "with a firm pull?"}]


# Pairs of parts that overlap by design, as viewer.json's clash_ok: [pattern,
# pattern] on the parts' own names, each with why. The build's own checks gate
# each of these where it matters (the strip's path, the link's gap).
CLASH_OK = [
    # the original's meshes, shown for comparison, sit where our parts are
    ["^Ref (stem|head) \\(Urban Circles\\)$", "."],
    # parts inside the RevA board's STEP that touch as the maker drew them
    # (the board and J1, C17 and D13, U7 and R17)
    ["^PCB RevA ", "^PCB RevA "],
    # the switch dummy's plate clips are drawn into its own housing
    ["^Bottom housing and flange$", "^Plate clips$"],
    # the strip rests on its channel's floor (touching, 0.000 mm3; 0.2 clear at
    # each side; checked: the strip's path holds 0.000 mm3 of the base)
    ["^Base shell$", "^LED strip base channel$"],
    # the link's wires are soldered to the base strip's end pads and the stem
    # strip's foot: the bundle starts inside each strip's end
    ["^LED strip (base channel|up the stem)$", "^LED link wires"],
    # one strip, drawn in two pieces mitred at its bend from the bore into the
    # head (led_bend_z): the mitres meet 0.25 deep at the bend (stage 25)
    ["^LED strip up the stem$", "^LED strip in the head$"],
    # the same leads drawn twice (stage 18): up the bore one by one, and as a
    # bundle in the head and from J2 in the base, where each picks the other up
    ["^Printer leads", "^Printer leads"],
    ["^Rocker leads", "^Rocker leads"],
    # the ballast filler fills the lid's pockets to their rim (stage 18)
    ["^Lid with PCB bosses$", "^Ballast filler"],
    # the base's lid's hooks press its catches by HOOK_PRELOAD (stage 19; base_snap_checks gates it)
    ["^Lid with PCB bosses$", "^Base shell$"],
    # the lid's hooks press the board's edge down by HOOK_PRELOAD (stage 21; board_hold_checks gates it)
    ["^Lid with PCB bosses$", "^PCB RevA board$"],
    # the lid's hooks press the ribs' lips by HOOK_PRELOAD and its crush ribs bite the
    # opening's sides by LID_CRUSH (stage 17c; head_checks gates both)
    ["^Head lid", "^Head body$"],
    # the screwdriver reaches the printer's right screw through the open back, drawn with the lid on
    ["^Screwdriver ", "^Head lid"],
    # the rocker's plug, under the printer, sits on its leads (stage 22)
    ["^Rocker's XH-2 plug", "^Rocker leads \\(to J2\\)$"],
    # stage 18 (scb-da8): each lead group starts in its plug's top; J7's ends at the
    # base strip's right end; J8's, J9's and J2's run on up the bore, drawn there apart
    ["^Leads J2 ", "^Plug J2 "], ["^Leads J3 ", "^Plug J3 "], ["^Leads J4 ", "^Plug J4 "],
    ["^Leads J5 ", "^Plug J5 "], ["^Leads J6 ", "^Plug J6 "], ["^Leads J7 ", "^Plug J7 "],
    ["^Leads J8 ", "^Plug J8 "], ["^Leads J9 ", "^Plug J9 "],
    ["^Leads J7 ", "^LED strip base channel$"],
    ["^Leads J(8|9) ", "^Printer leads up the bore"], ["^Leads J2 ", "^Rocker leads up the bore"],
    # each lead's end goes into its plug (the power lead comes in at a slant)
    ["^Printer leads' plugs ", "^Printer leads \\(J8 data, J9 power\\)$"],
]


def test_group(pieces):
    """The test pieces as they lie on the bed, set beside the model (+x)."""
    kids = []
    x = 90.0
    for name, part in pieces:
        bb = part.bounding_box()
        kids.append(named(part.moved(Pos(x - bb.min.X, -bb.center().Y, 0)), f"Test {name[5:].replace('_', ' ')} (as printed)", "test"))
        x += bb.size.X + 10
    return Compound(children=kids, label="Test prints")


# ---------------------------------------------------------------- build
def assembly(press=0.0, test_pieces=None):
    groups = []

    def grp(name, kids):
        kids = [k for k in kids if k is not None]
        if kids:
            groups.append(Compound(children=kids, label=name))
    (cx, cy, cz), (w, d, h) = head_box()
    # the UC stem turned to face as ours, its top plane on ours; the UC head as
    # refs.py leaves it: its mesh already leans HEAD_TILT back, and refs.py lifts
    # its underside onto our tilted top plane (scb-qee: TILT here leaned it twice)
    grp("References", [ref_mesh("Ref stem (Urban Circles)", "stem.stl",
                                Pos(0, 0, HEAD_Z0 - P.UC_TOP_Z) * Rot(0, 0, 180)),
                       ref_mesh("Ref head (Urban Circles)", "head.stl")])
    grp("Printer CSN-A4L", ref_printer())
    grp("PCB RevA", ref_pcb_look())
    grp("Base", base() + lid() + plate() + lid_hardware() + ballast())
    sd = switch_dummies(press=press)
    sd[1] = stabiliser_look(sd[1].label, press)
    grp("Keys", [Compound(children=caps(press), label="Key caps"),
                 Compound(children=[switch_look(s_.label, cap_frame(k) * Pos(0, P.SW_R, PLATE_TOP), press,
                                                stem_label=KEY1_STEM if k == 0 else None)
                                    for k, s_ in enumerate(sd[0::2])], label="Key switches"),
                 Compound(children=sd[1::2], label="Key stabilisers")])
    if test_pieces:
        groups.append(test_group(test_pieces))
    grp("Stem", stem(split=True))
    rk, rl, plug = head_rocker_parts()
    grp("Head", head() + [rk])
    grp("LED path", led_path())
    grp("Cables", [head_leads(), rl] + [named(sol, what, "comp") for what, ref, sol in lead_solids() if ref]
        + [named(w, what, "comp") for what, w in bore_leads()])
    grp("Plugs", plug_parts() + [plug])
    # stage 17c: the screwdriver at the printer's right screw, through the open back
    grp("Assembly aids", [named(screwdriver_look(1).moved(TILT), "Screwdriver PH1 at the right screw", "tool")])
    return Compound(children=groups, label="Scribe Evolution")


BUILDERS = {"test": None, "key_section": None, "bore_section": None, "prints": None, "drawing": None, "base": base, "lid": lid, "plate": plate, "buttons": lambda: caps() + switch_dummies(),
            "stem": stem, "head": head}


DRAWINGS = [{"file": "drawing_switch.svg", "title": "Baby Kangaroo switch (MX)"},
            {"file": "drawing_printer.svg", "title": "CSN-A4L printer: what to measure"}]


def write_drawing(folder=OUT):
    """The switch's drawing sheet (stage 9), for Plynth's Drawings panel."""
    import drawing
    path = folder / DRAWINGS[0]["file"]
    path.write_text(drawing.sheet(bk_switch(), P.CAP_SEAT - P.BK_COLLAR_Z,
                                  P.CAP_SEAT + P.STEM_DEPTH - P.BK_TIP_Z))
    (folder / DRAWINGS[1]["file"]).write_text(drawing.printer_sheet())   # stage 13
    return path


def sc_fail(sc, skip=()):
    """The build's message when slicecheck fails: which print files, and why
    (scb-bni.3: a bare "a print file needs support" named none of them)."""
    bad = [ln.split()[1] for ln in sc.splitlines() if ln.startswith("BAD ") and ln.split()[1] not in skip]
    return "slicecheck: these print files would print onto nothing: " + ", ".join(bad)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=sorted(BUILDERS))
    ap.add_argument("--fast", action="store_true", help="skip the slow geometric checks")
    a = ap.parse_args()
    fails, notes = checks(fast=a.fast or bool(a.only))
    for n in notes:
        print("  ", n)
    print("   the head goes together:")
    for k, step in enumerate(HEAD_ASSEMBLY):
        print(f"     {k + 1}. {step}")
    for f in [f for f in fails if f.split(":")[0] in OPEN]:
        print(f"OPEN ({OPEN[f.split(':')[0]]}): {f}")
    failed = {f.split(":")[0] for f in fails}
    fails = [f for f in fails if f.split(":")[0] not in OPEN] + waiting_checks(failed, full=not (a.fast or a.only))
    for f in fails:
        print("CHECK FAILED:", f)
    for k, why in RETIRED.items():
        print(f"RETIRED ({k}): {why}")
    said = {"guess": "still a guess", "estimate": "still an estimate", "assumed": "assumed, not checked",
            "scaled": "scaled, not measured"}
    for tag, names in guesses().items():
        print(f"{said[tag]}:", ", ".join(names))
    if fails:
        sys.exit(1)
    OUT.mkdir(exist_ok=True)
    if a.only == "test":
        T = OUT / "test"
        pieces, sc, tfails = write_test_print(T)
        print(sc)
        if tfails:
            sys.exit("\n".join(tfails))
        for n in prune_prints(T, written_tests(pieces)):
            print(f"   removed {T.name}/{n}: the build no longer makes it")
        export_gltf(Compound(children=[test_group(pieces)], label="Test prints"), str(T / "assembly.glb"), binary=True)
        viewer = {"title": "Scribe Evolution test prints", "floor_z": 0, "storage_prefix": "scribe-button-test",
                  "prints": TEST_PRINTS, "plates": TEST_PLATES}
        (T / "viewer.json").write_text(json.dumps(viewer, indent=1))
        sheets, hfails, hnotes = test_howtos(T, pieces)          # stage 23 (scb-1ov): from the plates
        for n in hnotes:
            print("  ", n)
        if hfails:
            sys.exit("\n".join("CHECK FAILED: " + f for f in hfails))
        (T / "viewer.json").write_text(json.dumps({**viewer, "drawings": sheets}, indent=1))
        print("wrote the test print, its how-tos and its viewer in", T)
        write_test_pairs(OUT / "test_pairs")
        print("wrote the test pairs, mated and pulled apart, in", OUT / "test_pairs")
        if "BAD" in sc:
            sys.exit(sc_fail(sc))
        return
    if a.only == "drawing":
        print("wrote", write_drawing())
        return
    if a.only == "prints":
        _, sc, pfails = write_prints()
        print(sc)
        if pfails:
            sys.exit("\n".join(pfails))
        if "BAD" in sc:
            sys.exit(sc_fail(sc))
        return
    if a.only == "bore_section":
        # the stem, its strip and the nine leads at rest up its bore (stage 18);
        # plynth shot --section z=80 looks down the neck
        kids = [stem()[0], named(led_stem_strip(), "LED strip up the stem", "led")] + \
            [named(w, what, "comp" if what.startswith("Printer") else "switch") for what, w in bore_leads()]
        T = OUT / "bore_section"
        T.mkdir(parents=True, exist_ok=True)
        export_gltf(Compound(children=kids, label="Bore section"), str(T / "assembly.glb"), binary=True)
        (T / "viewer.json").write_text(json.dumps({"title": "The stem's bore and its leads", "floor_z": 0,
                                                   "storage_prefix": "scribe-bore-section"}))
        print("wrote", T)
        return
    if a.only == "key_section":
        # key 1's parts turned so its line (switch and both stabilisers) runs
        # along x at y = SW_R; plynth shot --section y=SW_R cuts along it
        inv = cap_frame(0).inverse()
        sd = switch_dummies()
        kids = [named(p.moved(inv), p.label, c) for p, c in
                ((base()[0], "white"), (plate()[0], "plate"), (sd[0], "switch"), (sd[1], "stab"),
                 (caps()[0], "cap"))]
        kids += [named(p.moved(inv), p.label, "pcb" if "board" in p.label else "comp") for p in ref_pcb()]
        T = OUT / "key_section"
        T.mkdir(parents=True, exist_ok=True)
        export_gltf(Compound(children=kids, label="Key 1 section"), str(T / "assembly.glb"), binary=True)
        (T / "viewer.json").write_text(json.dumps({"title": "Key 1, along its line", "floor_z": 0,
                                                   "storage_prefix": "scribe-key-section"}))
        print("wrote", T, f"(cut at y={P.SW_R})")
        return
    if a.only:
        export_gltf(Compound(children=BUILDERS[a.only](), label=a.only), str(OUT / f"{a.only}.glb"), binary=True)
        print("wrote", OUT / f"{a.only}.glb")
        return
    pieces, sc, tfails = write_test_print()
    parts, psc, pfails = write_prints()
    sc += "\n" + psc
    print(sc)
    if tfails + pfails:
        sys.exit("\n".join(tfails + pfails))
    for n in prune_prints(OUT, written_tests(pieces) | set(parts)):
        print(f"   removed {n}: the build no longer makes it")
    export_gltf(assembly(test_pieces=pieces), str(OUT / "assembly.glb"), binary=True)
    # Every print file is gated: a part may go in NOT_GATED only with its known
    # findings, while a fix waits for the owner (empty since scb-0md).
    bad =[ln.split()[1] for ln in sc.splitlines() if ln.startswith("BAD ")]
    # NOT_GATED covers a file's known findings only: a large overhang (scb-bni.3)
    # in any file, gated or not, fails the build (scb-bni.2 re-gated the base)
    cur = None
    for ln in sc.splitlines():
        if ln.startswith(("BAD ", "ok ")):
            cur = ln.split()[1]
        elif "large overhang" in ln and cur in NOT_GATED:
            sys.exit(f"slicecheck: {cur} has a large overhang, which NOT_GATED does not cover: {ln.strip()}")
    for f in bad:
        if f in NOT_GATED:
            print(f"NOT GATED: {f} {NOT_GATED[f]}")
    if [f for f in bad if f not in NOT_GATED]:
        sys.exit(sc_fail(sc, NOT_GATED))
    if not a.fast:
        for k, v in deviations().items():
            print(f"   deviation from the original, {k}: {v[0]:.2f} mm at {v[1]}")
    viewer = {"title": "Scribe Evolution enclosure", "floor_z": -(P.FOOT[1] - P.FOOT_RECESS),   # on its feet
              "hidden": ["References/Ref stem (Urban Circles)", "Assembly aids/Screwdriver PH1 at the right screw"],
              "frame": "Base shell", "storage_prefix": "scribe-enclosure",
              # the model faces +y (params.py HEAD_BOX), Plynth's Front looks from -y:
              # turn it so the view cube's Front shows the paper slot (scb-dch)
              "rotate_z": 180,
              # *** TEST PRINTS ARE A KIND (Adam, 10 Dec 2026), as on SofaPanel: one
              # eye at the top of Plynth's Browser hides or shows them all, and they
              # start hidden so the page opens on the model. Every test print's
              # name is "Test ... (as printed)".
              "kinds": [{"name": "Test prints", "match": r"^Test .+ \(as printed\)$", "badge": "TEST",
                         "hidden": True}],
              # the switch's clear top housing and metal pins (Adam, 9 Dec); Plynth
              # keeps the glb's 0.3 alpha for a clear part (at most 0.45)
              "finishes": [["^Top housing$", "clear"], ["^Pins$", "metal"],
                           ["^Printer brackets", "clear"], ["^Printer mounting screws", "metal"],
                           ["^Feet ", "clear"]],
              # overlaps by design, which Plynth lists as expected and does not count
              # (stage 16, scb-sjd)
              "clash_ok": CLASH_OK,
              "prints": TEST_PRINTS + PART_PRINTS,
              "plates": TEST_PLATES,
              "drawings": DRAWINGS,
              "motions": [key_press_motion()]}
    (OUT / "viewer.json").write_text(json.dumps(viewer, indent=1))
    sheets, hfails, hnotes = test_howtos(OUT, pieces)            # stage 23 (scb-1ov): from the plates
    for n in hnotes:
        print("  ", n)
    if hfails:
        sys.exit("\n".join("CHECK FAILED: " + f for f in hfails))
    viewer["drawings"] = DRAWINGS + sheets
    (OUT / "viewer.json").write_text(json.dumps(viewer, indent=1))
    print("wrote", OUT / "assembly.glb", "and viewer.json;", write_drawing())


if __name__ == "__main__":
    main()
