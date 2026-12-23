"""Scribe Evolution enclosure — test pieces of the stem's two joints, in its two halves (scb-j382).

Until 23 Dec 2026 both joints' test pieces were cut from the whole stem, so a test
print could not show its halves coming apart. These are cut from the split halves,
the key plate and the head body of any option in cad_stem_options.py ("today" too),
never redrawn: joint F, the foot, and joint G, the head. stem_test_pieces.py checks,
writes and draws them; they join Test prints once an option is picked.
"""
from __future__ import annotations

import params as P
import math
import sys
from build123d import Box, Cylinder, Pos, Rot, Vector
from cad_common import HEAD_Z0, PLATE_TOP, POLE_TOP, TILT, vol
from cad_head import head_local
from cad_samples import biggest, lay, mark_on, test_label, tilted
from cad_stem_options import option_parts

STEM_PIECE_WORDS = {
    "plate": "the key plate's disc, with the stem's foot", "ring": "the loose ring",
    "foot_front": "the stem's bottom end, front half", "foot_back": "the stem's bottom end, back half",
    "head_front": "the stem's top, front half", "head_back": "the stem's top, back half",
    "sleeve": "the head's sleeve"}
# each piece's label: the joint's letter and the piece's number; the second pair of halves runs on
STEM_PIECE_LABEL = {"plate": "F1", "foot_front": "F2", "foot_back": "F3", "head_front": "G1", "head_back": "G2",
                    "sleeve": "G3"}
STEM_PIECE_LABEL_2 = {"foot_front": "F4", "foot_back": "F5", "head_front": "G4", "head_back": "G5"}


def stem_piece_windows():
    """What each piece keeps of its real part: {piece: solid}, model frame."""
    z_f, z_h = P.TEST_STEM_CUT
    foot = Box(80, 80, z_f).moved(Pos(0, 0, z_f / 2))
    top = Box(80, 80, 60).moved(Pos(0, 0, z_h + 30))
    # the sleeve's: as joint G's piece in cad_samples.joint_coupons, but its floor runs 0.8 past the
    # stem's seat (x 14.0, y -14.7); over the floor it stops at the sleeve, short of the light strip's lip
    r = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    z0, zf, z1 = HEAD_Z0 - 1, HEAD_Z0 + P.HEAD_WALL, HEAD_Z0 + P.STEM_SPIGOT_L + 3
    sleeve = Box(2 * (r + 1), 2 * (r + 1) + 0.5, zf - z0).moved(Pos(0, -0.25, (z0 + zf) / 2)) + \
        Box(2 * (r + 0.4), 2 * (r + 1) + 0.5, z1 - zf).moved(Pos(0, -0.25, (z1 + zf) / 2))
    sleeve = sleeve.moved(TILT)
    return {"plate": Cylinder(P.TEST_STEM_DISC, 80).moved(Pos(0, 0, PLATE_TOP + 30)), "ring": foot,
            "foot_front": foot, "foot_back": foot, "head_front": top, "head_back": top, "sleeve": sleeve}


def stem_piece_sources(opt, ribs=True, preload=True, bite=None):
    """The real parts each piece is cut from: {piece: solid}, model frame."""
    parts = option_parts(opt, ribs, preload, bite, foot_arrow=False)
    # without the light strip's guide, a fin off the sleeve's outside that the window would cut through
    out = {"plate": parts["plate"], "foot_front": parts["front"], "foot_back": parts["back"],
           "head_front": parts["front"], "head_back": parts["back"], "sleeve": head_local(guide=False)[0].moved(TILT)}
    if "ring" in parts:
        out["ring"] = parts["ring"]
    return out


def stem_piece_solids(sources):
    """Each piece cut from its real part, not labelled: {piece: solid}."""
    wins = stem_piece_windows()
    return {k: biggest(s & wins[k]) for k, s in sources.items()}


def stem_piece_name(piece, second=False):
    """A piece's print file."""
    return f"test_stem_{piece}" + ("_2" if second else "")


def stem_piece_labelled(opt, piece, solid, second=False):
    """solid with its label, all of a joint's side by side at the key's side
    (+x) and the same way up when home. Not for B, whose ring is loose."""
    name = stem_piece_name(piece, second)
    text = (STEM_PIECE_LABEL_2 if second else STEM_PIECE_LABEL)[piece]
    ri, h, land = P.STEM_RING

    def round_z(deg, r, z, size, inside):
        t = math.radians(deg)
        n = (math.cos(t), math.sin(t), 0.0)
        return test_label(name, solid, text, size, (r * n[0], r * n[1], z), (-n[1], n[0], 0.0), n, deep=0.6,
                          inside=inside)
    seam = math.degrees(math.asin(P.SEAM_Y / P.POLE_R))
    if opt == "A" and piece == "plate":        # on the foot's upright side
        return round_z(seam, P.POLE_R, (PLATE_TOP + POLE_TOP) / 2, 7.0, 0.7)
    if opt == "A" and piece in ("foot_front", "foot_back"):        # on the neck, either side of the seam
        return round_z(42.0 if piece == "foot_front" else -8.0, P.STEM_D / 2, 52.0, 4.0, 0.6)
    if piece == "plate":                       # on the ring's outside, under the halves' two
        return round_z(seam, P.POLE_R, PLATE_TOP + h / 2 - 0.5, 6.0, 0.7)
    if piece in ("foot_front", "foot_back"):   # on the pole, over the ring
        z = (PLATE_TOP + h + POLE_TOP) / 2 + 0.1
        return round_z(seam + (10.5 if piece == "foot_front" else -10.5), P.POLE_R, z, 3.3, 0.85)
    if piece == "sleeve":                      # its flat side at the key, reading along it
        r = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
        return test_label(name, solid, text, 5.0, (TILT * Pos(r, 7.5, HEAD_Z0 + P.HEAD_WALL + 6.3)).position,
                          tilted((0, 1, 0)), tilted((1, 0, 0)))
    # on the flare's foot, over where its loft starts (108.6: across that edge the mesh came out
    # open), either side of the seam (18 degrees). Square to the flare as it really runs, and 0.15 out
    # of it: upright at flare_r, a skin was left over the tops of G2 and G5
    z = P.TEST_STEM_CUT[1] + 6.7
    t = math.radians(42.0 if piece == "head_front" else -8.0)
    r0, r, r1 = (skin_r(solid, t, q) for q in (z - 1.5, z, z + 1.5))
    n = Vector(math.cos(t), math.sin(t), -(r1 - r0) / 3.0).normalized()
    o = Vector(r * math.cos(t), r * math.sin(t), z) + n * 0.15
    x = (-math.sin(t), math.cos(t), 0.0)
    over = mark_on(text, 4.0, tuple(o + n * 0.5), x, tuple(n), 0.5)
    if vol(over & solid) > 0.001:
        sys.exit(f"stem test pieces: {vol(over & solid):.3f} mm3 of {name} is left over its {text}")
    return test_label(name, solid, text, 4.0, tuple(o), x, tuple(n), deep=0.75, inside=0.6)


def skin_r(solid, t, z):
    """The outside radius of solid at angle t (radians) and height z, to 0.01."""
    r = next(12.0 - 0.01 * i for i in range(500)
             if solid.is_inside(Vector((12.0 - 0.01 * i) * math.cos(t), (12.0 - 0.01 * i) * math.sin(t), z)))
    return r


def stem_piece_laid(piece, solid, second=False):
    """solid as it prints, the way its real part does: the plate and the halves
    upright, the sleeve on its side, the head's front down."""
    turns = (TILT.inverse(), Rot(-90, 0, 0)) if piece == "sleeve" else ()
    return lay(stem_piece_name(piece, second), solid, *turns)


def stem_piece_parts(pieces):
    """The pieces as the parts stem_held_checks and stem_keyed_checks take:
    each half its foot and its top together, so the checks run unchanged."""
    out = {"front": pieces["foot_front"] + pieces["head_front"], "back": pieces["foot_back"] + pieces["head_back"],
           "plate": pieces["plate"]}
    if "ring" in pieces:
        out["ring"] = pieces["ring"]
    return out


STEM_PIECE_PAIRS = (("foot_front", "foot_back"), ("foot_front", "plate"), ("foot_back", "plate"),
                    ("foot_front", "ring"), ("foot_back", "ring"), ("plate", "ring"),
                    ("head_front", "head_back"), ("head_front", "sleeve"), ("head_back", "sleeve"))


def stem_piece_overlaps(pieces):
    """{(piece, piece): mm3 shared at home}, for those that meet."""
    return {(a, b): vol(pieces[a] & pieces[b]) for a, b in STEM_PIECE_PAIRS if a in pieces and b in pieces}


def surface_points(shape, step=0.25):
    """Points over shape's surface, about step apart."""
    import numpy as np
    import trimesh
    from cad_common import mesh_afresh
    vs, ts = mesh_afresh(shape, 0.02, 0.1).tessellate(0.02, 0.1)
    m = trimesh.Trimesh(np.array([(v.X, v.Y, v.Z) for v in vs]), np.array(ts), process=False)
    return trimesh.sample.sample_surface(m, int(m.area / step ** 2), seed=1)[0]


def stem_piece_true_checks(sources, pieces):
    """Every surface that touches in a joint is the full part's own. Each piece
    adds nothing to its real part; and what it leaves out (the rest of the
    part, its label) is at least 0.25 from every point of the full part that
    comes within 0.35 of its mate in the joint. Returns (fails, notes)."""
    from scipy.spatial import cKDTree
    fails, notes = [], []
    mates = {"plate": ("foot_front", "foot_back"), "sleeve": ("head_front", "head_back"),
             "ring": ("foot_front", "foot_back"), "foot_front": ("plate", "ring"), "foot_back": ("plate", "ring"),
             "head_front": ("sleeve",), "head_back": ("sleeve",)}
    pts = {k: surface_points(s) for k, s in sources.items()}
    for k, piece in pieces.items():
        added = vol(piece - sources[k])
        near_ = None
        for m in mates[k]:
            if m in pts:
                d, _ = cKDTree(pts[m]).query(pts[k])
                near_ = d <= 0.35 if near_ is None else near_ | (d <= 0.35)
        touch = pts[k][near_]
        rest = sources[k] - piece
        if vol(rest) < 1e-6:                   # B's ring is kept whole
            continue
        gone = surface_points(rest)
        d, _ = cKDTree(gone).query(touch)
        # a point on the real part's own skin that the cut took away is on the cut-away piece too
        notes.append(f"{k}: {len(touch) * 0.25 ** 2:.0f} mm2 touches in the joint, all kept; the nearest plastic left out is "
                     f"{d.min():.2f} from it; {added:.3f} mm3 not in the real part")
        if added > 0.01 or d.min() < 0.25 or len(touch) < 200:
            fails.append(f"stem test pieces: {notes[-1]}")
    return fails, notes
