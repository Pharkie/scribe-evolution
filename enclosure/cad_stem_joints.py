"""Scribe Evolution enclosure — the stem's two joints: its foot on the switch plate, and what holds its halves (scb-ft4s).

The stem is split front and back. At each end its spigot goes inside something round,
which holds the halves shut: at the head the head's own sleeve, at the foot the sloped
foot, which is part of the switch plate (Adam, 23 Dec 2026). Both joints have crush ribs
that take up FIT, arms still bent when home, and the halves touching inside the joint.
stem_plain, stem_halves and plate put these shapes together.
"""
from __future__ import annotations

import params as P
import math
from build123d import Axis, Box, Cone, Cylinder, Polyline, Pos, Rot, make_face, revolve
from cad_common import PLATE_TOP
from cad_joints import socket_cut
from cad_stem import stem_outer, stem_profile_pts
from cad_stem_halves import seam_box


def turned(pts):
    """A solid of revolution about z from its (r, z) outline."""
    return revolve(make_face(Polyline(*[(r, 0, z) for r, z in pts], close=True)), Axis.Z, 360)


def rib_z(top):
    """A joint's ribs' middle: just under the hooks' groove, far from the seat,
    so the seat and the ribs together stop it rocking."""
    return top - 2.9 - 0.5 - P.STEM_RIB[1] / 2


def crush_rib(x, y, z):
    """One crush rib, upright, its middle at (x, y, z), with 45 degree ends so
    neither starts in mid-air."""
    r, h = P.STEM_RIB
    e = 0.35
    return Cylinder(r, h).moved(Pos(x, y, z)) + Cone(r - e, r, e).moved(Pos(x, y, z - h / 2 - e / 2)) + \
        Cone(r, r - e, e).moved(Pos(x, y, z + h / 2 + e / 2))


def round_ribs(reach, z):
    """The four ribs round a spigot, their tips at radius reach."""
    c = reach - P.STEM_RIB[0]
    out = None
    for a in P.STEM_RIB_ANGLES:
        t = math.radians(a)
        q = crush_rib(c * math.cos(t), c * math.sin(t), z)
        out = q if out is None else out + q
    return out


def rib_bite(bite=None):
    """How far a crush rib goes into the other part: STEM_RIB_BITE, or bite for the
    stem's test pieces, which try a second size (scb-j382)."""
    return P.STEM_RIB_BITE if bite is None else bite


def key_ribs(z, bite=None):
    """A rib on each side of a spigot's key, its tip rib_bite() into the other part."""
    e, r = rib_bite(bite), P.STEM_RIB[0]
    c = P.STEM_KEY_W / 2 + P.FIT + e - r
    x = P.SPIGOT_R + 0.6
    return (crush_rib(x, c, z) + crush_rib(x, -c, z)).moved(Rot(0, 0, P.KEY_ANGLE))


def male_ribs(z0, bite=None):
    """The ribs on a spigot from z0: round it and on its key's sides."""
    z = rib_z(z0 + P.STEM_SPIGOT_L)
    return round_ribs(P.SPIGOT_R + P.FIT + rib_bite(bite), z) + key_ribs(z, bite)


def end_seam_pad(x0, x1, z0, z1):
    """On the back half's face at a joint: closes the seam from SEAM_FIT to STEM_END_SEAM."""
    y0, y1 = P.SEAM_Y - P.SEAM_FIT / 2 - 0.05, P.SEAM_Y + P.SEAM_FIT / 2 - P.STEM_END_SEAM
    return seam_box(x0, x1, y0, y1, z0, z1) + seam_box(-x0, -x1, y0, y1, z0, z1)


def preload_drop(back):
    """How much lower a hook's release face sits so its arm stays STEM_PRELOAD
    bent when home: past the 0.1 that the groove leaves under it."""
    return 0.1 + P.STEM_PRELOAD / math.tan(math.radians(back))


# ---------------------------------------------------------------- the foot on the plate
def seat_z():
    """Where the stem meets the foot, on the flare at STEM_SEAT_R."""
    pts = stem_profile_pts()
    for (r0, z0), (r1, z1) in zip(pts, pts[1:]):
        if r1 <= P.STEM_SEAT_R <= r0:
            return z0 + (r0 - P.STEM_SEAT_R) / (r0 - r1) * (z1 - z0)
    raise ValueError("STEM_SEAT_R is not on the flare")


def seat_root():
    """The stem's lower spigot's root, where the 45 degree seat reaches it."""
    return seat_z() - (P.STEM_SEAT_R - P.SPIGOT_R)


def under_seat():
    """Everything under the seat: a 45 degree cone up and out through the
    flare. The stem's underside prints on it; it presses the halves together."""
    zr, r = seat_root(), P.SPIGOT_R
    return turned([(0, 0), (60, 0), (60, zr + 60 - r), (r, zr), (0, zr)])


def pointing_down(part, z0):
    """A joint drawn pointing up from 0, turned to point down from z0; its key stays at +x."""
    return part.moved(Rot(180, 0, 0)).moved(Pos(0, 0, z0))


def foot_on_plate():
    """The pole and the lower flare, solid, with the round socket the stem's end clicks into."""
    zr = seat_root()
    tip = zr - P.STEM_SPIGOT_L - 0.5
    sock = pointing_down(socket_cut(0.0, P.STEM_SPIGOT_L, P.STEM_RELEASE[0]), zr)
    sock &= Box(80, 80, 60).moved(Pos(0, 0, tip + 30))
    foot = (stem_outer() & under_seat()) - sock
    return foot - Cylinder(P.CABLE_BORE / 2, 80).moved(Pos(0, 0, PLATE_TOP))
