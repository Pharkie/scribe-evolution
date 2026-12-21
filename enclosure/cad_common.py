"""Scribe Evolution enclosure — common."""
from __future__ import annotations

import params as P
from pathlib import Path
import os
import time
from build123d import Color, Ellipse, Plane, Pos, Rot, Vector, loft
from cad_cache import cache_key


HERE = Path(__file__).parent
OUT = HERE / "out"
REF = OUT / "ref"
PRINT = OUT / "print"

COLOURS = {
    "ref": (0.75, 0.75, 0.78, 0.35), "pcb": (0.1, 0.45, 0.2, 1), "comp": (0.15, 0.15, 0.15, 1),
    "printer": (0.9, 0.9, 0.88, 1), "white": (0.96, 0.96, 0.93, 1), "cap": (0.98, 0.97, 0.94, 1),
    "plate": (0.9, 0.9, 0.86, 1), "switch": (0.85, 0.2, 0.2, 1), "stab": (0.2, 0.2, 0.22, 1),
    "led": (0.2, 0.9, 1.0, 1), "screw": (0.6, 0.6, 0.65, 1), "test": (0.95, 0.6, 0.2, 1),
    "bracket": (0.75, 0.85, 0.95, 0.35), "rocker": (0.9, 0.3, 0.1, 1), "tool": (0.95, 0.75, 0.1, 1),
}


def named(shape, name, colour):
    shape.label = name
    shape.color = Color(*COLOURS[colour])
    return shape


# shapes cached by cache_key, one folder for the main checkout and every worktree (scb-bmp),
# beside enclosure/py's environment
SHAPES = Path(os.environ.get("SCRIBE_CACHE", Path.home() / ".cache/scribe-evolution")) / "enclosure-shapes"


def cached(name, fn):
    """fn() from SHAPES when nothing it is built from has changed since any
    checkout last built it (cache_key; the lofted base takes 2.5 to 5 minutes).
    The key covers what fn is built from, so one checkout's file is right for
    another with the same key (scb-bmp: each new worktree built its base again).
    Written whole, then renamed into place, so no build reads half a file; and
    always read back, so a part is the same shape on a first build as on later
    ones (a fresh shape meshed differently: test_board_jig.stl and assembly.glb
    changed between a first build and the next). Files unused for 7 days go."""
    from build123d import export_brep, import_brep
    path = SHAPES / f"{name}-{cache_key(fn)[0]}.brep"
    if not path.exists():
        SHAPES.mkdir(parents=True, exist_ok=True)
        (SHAPES / ".metadata_never_index").touch()
        tmp = SHAPES / f"{path.name}.{os.getpid()}.tmp"
        export_brep(fn(), str(tmp))
        os.replace(tmp, path)
        for old in (*SHAPES.glob("*.brep"), *SHAPES.glob("*.zip")):
            try:
                if time.time() - old.stat().st_mtime > 7 * 86400:
                    old.unlink()
            except FileNotFoundError:          # another build removed it first
                pass
    os.utime(path)
    return import_brep(str(path))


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
    from cad_base import taper_ab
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


# Facing the paper slot, number clockwise from front left. The CAD frame
# faces +Y, so that first button is in the +X, +Y quadrant (scb-tr4o).
KEY_PLUG = ("J6", "J5", "J4", "J3")


def key_angle(k):
    """Clockwise quarter turns, retaining the original CAD angles."""
    return 90 * (-k % 4)


def cap_frame(k):
    """Cap k's local frame: x along the chord (tangential), y outwards (radial).
    Stabiliser frame as the sofa's: +y away from the wire, so the wire is inwards."""
    return Rot(0, 0, P.SW_ANGLE + P.KEY_TURN + key_angle(k) - 90)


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
    return 0.0 if buried(a, b) else d


def buried(a, b):
    """Whether one of a and b lies wholly inside the other, given their surfaces do not meet (the
    containment half of clearance(), scb-vg28): a vertex of each solid of one, inside the other's box
    and inside the other."""
    for p, q in ((a, b), (b, a)):
        qb = box_of(q)
        for s in (p.solids() or [p]):
            v = s.vertices()[0]
            if (qb.min.X <= v.X <= qb.max.X and qb.min.Y <= v.Y <= qb.max.Y
                    and qb.min.Z <= v.Z <= qb.max.Z and q.is_inside(Vector(v.X, v.Y, v.Z))):
                return True
    return False


def tri_boxes(shape):
    """The boxes (lo, hi arrays, n x 3) of the triangles of shape's mesh (0.02 absolute, 0.05 rad), the
    triangles in the order of their 5 mm cells so that a run of them lies together (scb-cd7j)."""
    import numpy as np
    vs, ts = mesh_afresh(shape, 0.02, 0.05).tessellate(0.02, 0.05)
    V = np.array([(v.X, v.Y, v.Z) for v in vs])
    T = V[np.array(ts)]
    lo, hi = T.min(1), T.max(1)
    c = np.floor((lo + hi) / 10.0).astype(int)
    o = np.lexsort((c[:, 2], c[:, 1], c[:, 0]))
    return lo[o], hi[o]


def mesh_gap_lower(A, B, limit):
    """A lower bound on the distance between two shapes from their tri_boxes: the least gap between a
    triangle's box of one and one of the other, less nothing (add the mesh's 0.02 off the surface
    yourself: parts_far_from's slack). Exact up to limit; any answer >= limit means "at least limit"."""
    import numpy as np
    lo1, hi1 = A
    lo2, hi2 = B
    best = limit
    step = 256
    for i in range(0, len(lo1), step):
        a0, a1 = lo1[i:i + step], hi1[i:i + step]
        c0, c1 = a0.min(0), a1.max(0)
        keep = ((lo2 - best <= c1) & (hi2 + best >= c0)).all(1)
        if not keep.any():
            continue
        b0, b1 = lo2[keep], hi2[keep]
        gap = np.maximum(0.0, np.maximum(a0[:, None, :] - b1[None, :, :], b0[None, :, :] - a1[:, None, :]))
        best = min(best, float(np.sqrt((gap ** 2).sum(2)).min()))
    return best


def clearances_screened(a, shapes, need, cache, slack=0.25, cap=3.0):
    """clearance(a, s) for each s in shapes, but None for the ones that are surely neither under need
    nor the least: its lower bound from the meshes' triangle boxes (mesh_gap_lower, the mesh's 0.02 off
    the surface inside slack) is over both need and the least gap found so far, so the exact distance
    could change neither a failure nor the least (scb-cd7j). A shape wholly inside a, or a inside it, is
    0.0 whatever its surfaces' gap (scb-vg28: buried() is asked of every shape). cache holds the
    triangle boxes by shape, for the caller's use over many a."""
    def boxes(s):
        hit = cache.get(id(s))
        if hit is None or hit[0] is not s:
            hit = cache[id(s)] = (s, tri_boxes(s))
        return hit[1]
    A = tri_boxes(a)
    lbs = [mesh_gap_lower(A, boxes(s), cap) - slack for s in shapes]
    out = [None] * len(shapes)
    best = float("inf")
    for i in sorted(range(len(shapes)), key=lbs.__getitem__):
        if buried(a, shapes[i]):
            out[i] = 0.0
        elif lbs[i] > max(need, best):
            continue
        else:
            out[i] = a.distance_to(shapes[i])
        best = min(best, out[i])
    return out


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


# ---------------------------------------------------------------- checks
def vol(s):
    return s.volume if s is not None else 0.0


def mesh_afresh(shape, tol, ang):
    """Mesh shape's B-rep afresh, at a linear deflection of tol mm (absolute)
    and an angular one of ang rad, and return it (scb-7hy). Two things made
    the print files coarser than asked: build123d's export_stl, Mesher and
    tessellate ask OCCT for a RELATIVE deflection (tol times each face's
    size), and OCCT keeps any mesh a shape already has that is fine enough by
    that measure, whatever its angle. So the old mesh is dropped here and
    the new one made absolute; export_stl and tessellate then keep it.
    Mesher meshes a copy, so it never sees this mesh (write_prints)."""
    from nanocct.BRepMesh import BRepMesh_IncrementalMesh
    from nanocct.BRepTools import BRepTools
    BRepTools.Clean_s(shape.wrapped)
    BRepMesh_IncrementalMesh(shape.wrapped, tol, False, ang, True)
    return shape


def laid(part):
    """A part as modelled, its lowest point on z 0 and centred on whole millimetres."""
    bb = part.bounding_box()
    return part.moved(Pos(-round(bb.center().X), -round(bb.center().Y), -bb.min.Z))


def laid_shift(part):
    """How far laid() moves part up: model z = laid z - this."""
    return -part.bounding_box().min.Z


# Shared by the assembly sequence and the full and sample Plynth part notes.
STEM_WIRING_NOTE = (
    "With power disconnected, look down H2 from the head end with the round holder on the left. "
    "Press wires sideways one at a time. On the right, fit both J2 rocker wires first, through "
    "the shared opening to the outer wall. Seat both J9 printer power wires nearer the centre. "
    "Fit all five J8 data wires in the left holder. Keep the centre and clips clear. "
    "The 0.9 mm openings assume 1.1 mm over insulation. Stop if the jaws or insulation strain."
)
