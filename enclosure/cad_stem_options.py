"""Scribe Evolution enclosure — ways to hold the stem's halves at the foot (scb-ft4s).

The stem is split front and back. At the head its spigot goes inside a round
sleeve, which holds the halves shut; at the foot the plate's spigot goes inside
the stem, so nothing goes round it. params.STEM_FOOT picks one of:

    A  the sloped foot is part of the switch plate; the stem's end clicks down into it
    B  today's stem and plate, with a loose ring round both halves
    C  the ring is part of the switch plate, and the plate's arms press along the seam
    D  as C, with the plate's arms where they are today, so each half is clicked down

Each option has the same tighter joints: crush ribs that take up FIT, arms still
bent when home, and the halves touching inside each joint. The head's own socket
is unchanged in all of them.
"""
from __future__ import annotations

import params as P
import math
from build123d import Axis, Box, Cone, Cylinder, Polyline, Pos, Rot, make_face, revolve
from cad_arrows import cut_arrows
from cad_cache import fresh_shape
from cad_common import HEAD_Z0, PLATE_TOP, TILT, named
from cad_joints import socket_cut, spigot
from cad_plate import plate_collar, plate_with
from cad_stem import bore_path, led_housing, stem_outer, stem_profile_pts
from cad_stem_halves import seam_box, split_halves


def turned(pts):
    """A solid of revolution about z from its (r, z) outline."""
    return revolve(make_face(Polyline(*[(r, 0, z) for r, z in pts], close=True)), Axis.Z, 360)


def rib_z(top):
    """A joint's ribs' middle: just under the hooks' groove, far from the seat,
    so the seat and the ribs together stop it rocking."""
    return top - 2.9 - 0.5 - P.STEM_RIB[2] / 2


def crush_rib(x, y, z):
    """One crush rib, upright, its middle at (x, y, z), with 45 degree ends so
    neither starts in mid-air."""
    r, h = P.STEM_RIB[1], P.STEM_RIB[2]
    e = 0.35
    return Cylinder(r, h).moved(Pos(x, y, z)) + Cone(r - e, r, e).moved(Pos(x, y, z - h / 2 - e / 2)) + \
        Cone(r, r - e, e).moved(Pos(x, y, z + h / 2 + e / 2))


def round_ribs(reach, z, inwards=False):
    """The four ribs round a joint, their tips at radius reach, facing out (or in)."""
    c = reach + P.STEM_RIB[1] * (1 if inwards else -1)
    out = None
    for a in P.STEM_RIB_ANGLES:
        t = math.radians(a)
        q = crush_rib(c * math.cos(t), c * math.sin(t), z)
        out = q if out is None else out + q
    return out


def rib_bite(bite=None):
    """How far a crush rib goes into the other part: STEM_RIB[0], or bite for the
    stem's test pieces, which try a second size (scb-j382)."""
    return P.STEM_RIB[0] if bite is None else bite


def key_ribs(z, key, inwards=False, bite=None):
    """A rib on each side of the key (or, inwards, of its slot), its tip
    rib_bite() into the other part."""
    e, r = rib_bite(bite), P.STEM_RIB[1]
    half = P.STEM_KEY_W / 2
    c = half - e + r if inwards else half + P.FIT + e - r
    x = P.SPIGOT_R + 0.6
    return (crush_rib(x, c, z) + crush_rib(x, -c, z)).moved(Rot(0, 0, key))


def male_ribs(z0, key=None, bite=None):
    """The ribs on a spigot from z0: round it and on its key's sides."""
    z = rib_z(z0 + P.STEM_SPIGOT_L)
    return round_ribs(P.SPIGOT_R + P.FIT + rib_bite(bite), z) + \
        key_ribs(z, P.KEY_ANGLE if key is None else key, bite=bite)


def end_seam_pad(x0, x1, z0, z1):
    """On the back half's face at a joint: closes the seam from SEAM_FIT to STEM_END_SEAM."""
    y0, y1 = P.SEAM_Y - P.SEAM_FIT / 2 - 0.05, P.SEAM_Y + P.SEAM_FIT / 2 - P.STEM_END_SEAM
    return seam_box(x0, x1, y0, y1, z0, z1) + seam_box(-x0, -x1, y0, y1, z0, z1)


def preload_drop(back):
    """How much lower a hook's release face sits so its arm stays STEM_PRELOAD
    bent when home: past the 0.1 that today's groove leaves under it."""
    return 0.1 + P.STEM_PRELOAD / math.tan(math.radians(back))


# ---------------------------------------------------------------- A: the foot on the plate
def seat_z():
    """A: where the stem meets the foot, on the flare at STEM_SEAT_R."""
    pts = stem_profile_pts()
    for (r0, z0), (r1, z1) in zip(pts, pts[1:]):
        if r1 <= P.STEM_SEAT_R <= r0:
            return z0 + (r0 - P.STEM_SEAT_R) / (r0 - r1) * (z1 - z0)
    raise ValueError("STEM_SEAT_R is not on the flare")


def seat_root():
    """A: the stem's lower spigot's root, where the 45 degree seat reaches it."""
    return seat_z() - (P.STEM_SEAT_R - P.SPIGOT_R)


def under_seat():
    """A: everything under the seat: a 45 degree cone up and out through the
    flare. The stem's underside prints on it; it presses the halves together."""
    zr, r = seat_root(), P.SPIGOT_R
    return turned([(0, 0), (60, 0), (60, zr + 60 - r), (r, zr), (0, zr)])


def pointing_down(part, z0):
    """A joint drawn pointing up from 0, turned to point down from z0; its key stays at +x."""
    return part.moved(Rot(180, 0, 0)).moved(Pos(0, 0, z0))


def foot_on_plate():
    """A: the pole and the lower flare, solid, with the round socket the stem's end clicks into."""
    zr = seat_root()
    tip = zr - P.STEM_SPIGOT_L - 0.5
    sock = pointing_down(socket_cut(0.0, P.STEM_SPIGOT_L, P.STEM_RELEASE[0]), zr)
    sock &= Box(80, 80, 60).moved(Pos(0, 0, tip + 30))
    foot = (stem_outer() & under_seat()) - sock
    return foot - Cylinder(P.CABLE_BORE / 2, 80).moved(Pos(0, 0, PLATE_TOP))


# ---------------------------------------------------------------- B, C and D: a ring round the foot
def ring_solid():
    """The ring of B, C and D, from the plate up: its inside top edge leans out at 45
    degrees, so the foot's shoulder drops in and centres."""
    ri, h, land = P.STEM_RING
    zt = PLATE_TOP + h
    run = P.POLE_R - land - ri
    return turned([(ri, PLATE_TOP), (P.POLE_R, PLATE_TOP), (P.POLE_R, zt), (P.POLE_R - land, zt), (ri, zt - run)])


def ring_room():
    """What the stem of B, C and D gives up for the ring: the pole's outside, up to a 45 degree shoulder."""
    ri, h, land = P.STEM_RING
    rf = ri - P.STEM_RING_FIT
    z1 = PLATE_TOP + h - (P.POLE_R - land - ri) + P.FIT * math.sqrt(2) - P.STEM_RING_FIT
    return turned([(rf - 0.6, PLATE_TOP - 1), (rf - 0.6, PLATE_TOP), (rf, PLATE_TOP + 0.6), (rf, z1),
                   (rf + 10, z1 + 10), (40, z1 + 10), (40, PLATE_TOP - 1)])


def ring_ribs(bite=None):
    """The foot's four ribs, near the ring's top, pressing the halves together."""
    ri, h, land = P.STEM_RING
    return round_ribs(ri + rib_bite(bite), PLATE_TOP + h - (P.POLE_R - land - ri) - 0.6 - P.STEM_RIB[2] / 2)


# ---------------------------------------------------------------- the parts, per option
def option_stem(opt, led=True, ribs=True, preload=True, bite=None, foot_arrow=True):
    """The whole stem for option opt, before it is split. ribs, preload: off for
    the checks that ask whether the parts fit without crushing anything.
    bite: the ribs' other size (rib_bite). foot_arrow False: A's test pieces, which
    have a label where the plate's arrow is, go without joint F's arrows."""
    L = P.STEM_SPIGOT_L
    back1, back2 = P.STEM_RELEASE
    d1, d2 = (preload_drop(back1), preload_drop(back2)) if preload else (0.0, 0.0)
    s = stem_outer()
    if opt == "A":
        s -= under_seat()
        end = spigot(0.0, L, back=back1, drop=d1)
        s += pointing_down(end + male_ribs(0.0, bite=bite) if ribs else end, seat_root())
    else:
        key = P.STEM_TURNED[1] if opt == "C" else P.KEY_ANGLE
        s -= ring_room()
        s -= plate_collar(PLATE_TOP, socket=True)
        s -= socket_cut(PLATE_TOP, L, back1, key=key, lift=d1)
        if ribs:
            z = rib_z(PLATE_TOP + L)
            s += ring_ribs(bite) + key_ribs(z, key, inwards=True, bite=bite)
            if opt == "B":                     # its ring is loose, so the spigot has to place the stem
                s += round_ribs(P.SPIGOT_R - rib_bite(bite), z, inwards=True)
    top = spigot(HEAD_Z0, L, back=back2, drop=d2)
    if ribs:
        top += male_ribs(HEAD_Z0, bite=bite)
    s += top.moved(TILT)
    s -= bore_path(P.CABLE_BORE / 2)
    s = cut_arrows(s, "stem", joints=("FG" if foot_arrow else "G") if opt == "A" else "GH")
    return s + led_housing() if led else s


@fresh_shape
def option_halves(opt, ribs=True, preload=True, bite=None, foot_arrow=True):
    """Option opt's stem in its two halves, [front, back]."""
    s = option_stem(opt, True, ribs, preload, bite, foot_arrow)
    front, back = split_halves(s)
    L = P.STEM_SPIGOT_L
    back += end_seam_pad(8.3, 10.2, HEAD_Z0 + 0.3, HEAD_Z0 + L).moved(TILT)
    if opt == "A":
        zr = seat_root()
        back += end_seam_pad(8.3, 10.2, zr - L, zr)
    else:
        ri, h, land = P.STEM_RING
        back += end_seam_pad(14.5, 21.0, PLATE_TOP, PLATE_TOP + h)
        if opt in ("B", "D"):                  # the key slot's end wall, as in stem_halves()
            ys, r = P.SEAM_Y - P.SEAM_FIT / 2, P.SPIGOT_R + P.FIT
            back += seam_box(r - 0.4, r + 1.7, ys - 0.2, ys + 0.1, PLATE_TOP - 1, PLATE_TOP + L + 0.49) & s
    return [named(front, "Stem front half (H1)", "white"), named(back, "Stem back half (H2)", "white")]


@fresh_shape
def option_plate(opt, with_arrows=True, foot_arrow=True):
    """Option opt's switch plate. Its underside is flat on the bed in all of them."""
    L = P.STEM_SPIGOT_L
    if opt == "A":
        joint = foot_on_plate()
    elif opt in ("B", "D"):
        joint = spigot(PLATE_TOP, L, back=P.STEM_RELEASE[0], collar=True)
    else:
        angles, key = P.STEM_TURNED
        joint = spigot(PLATE_TOP, L, back=P.STEM_RELEASE[0], collar=True, angles=angles, key=key)
    p = plate_with(joint)
    if with_arrows and opt in ("A", "B") and foot_arrow:       # the test piece's disc would cut through C's
        p = cut_arrows(p, "plate")
    if opt in ("C", "D"):
        p += ring_solid()
    return p


def option_parts(opt, ribs=True, preload=True, bite=None, foot_arrow=True):
    """Every printed part round the stem's foot for opt ("today" too): {what: solid}."""
    from cad_plate import plate
    from cad_stem_halves import stem_halves
    if opt == "today":
        if P.STEM_FOOT != "today":
            raise ValueError("today's parts need STEM_FOOT today")
        front, back = stem_halves()
        return {"front": front, "back": back, "plate": plate()[0]}
    front, back = option_halves(opt, ribs, preload, bite, foot_arrow)
    out = {"front": front, "back": back, "plate": option_plate(opt, foot_arrow=foot_arrow)}
    if opt == "B":
        out["ring"] = named(ring_solid(), "Foot ring", "white")
    return out
