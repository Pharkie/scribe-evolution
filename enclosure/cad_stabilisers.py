"""Scribe Evolution enclosure — stabilisers: the Gateron KS-51 2U, plate mount (scb-t9xr)."""
from __future__ import annotations

import params as P
import math
from functools import lru_cache
from build123d import (
    Box, Circle, Compound, Cylinder, FilletPolyline, Plane, Polyline, Pos, extrude, make_face, sweep,
)
from cad_common import PLATE_TOP, cap_frame, named


def block(x0, x1, y0, y1, z0, z1):
    return Box(x1 - x0, y1 - y0, z1 - z0).moved(Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))


def side_cut(w, *yz):
    """A (y, z) outline, w across x, about the stem's axis."""
    return extrude(make_face(Plane.YZ * Polyline(*yz, close=True)), amount=w / 2, both=True)


def stab_wire_angle(press=0.0):
    """The wire's arm, pivot to end, against level, with its end (in its stem)
    pressed down by press: (angle in radians, the arm's length)."""
    py, pz, _ = P.STAB_WIRE
    ey, ez = P.STAB_WIRE_END
    L = math.hypot(ey - py, ez - pz)
    return math.asin(max(-1.0, min(1.0, (ez - press - pz) / L))), L


def stab_wire(press=0.0):
    """A 2U stabiliser's wire in the key's frame: one 1.60 wire, its long run
    under the plate on the pivot (STAB_WIRE), held in the housings' clips, and
    bent (STAB_WIRE_BEND) into an arm at each housing's centre, up through the
    plate's opening to its end in the stem (STAB_WIRE_END), turned about the
    pivot so the end goes down with the stem."""
    py, pz, wr = P.STAB_WIRE
    a, L = stab_wire_angle(press)
    o = P.STAB_OFFSET_2U
    y0, z0 = P.SW_R + py, PLATE_TOP + pz
    y1, z1 = y0 + L * math.cos(a), z0 + L * math.sin(a)
    path = FilletPolyline((-o, y1, z1), (-o, y0, z0), (o, y0, z0), (o, y1, z1), radius=P.STAB_WIRE_BEND)
    return sweep(Plane(path @ 0, z_dir=path % 0) * Circle(wr), path=path)


@lru_cache(maxsize=1)
def stab_slider():
    """One slider at rest about its own axis, z from the plate's top: the
    block the wire's arm end sits in, its shoulder, and its cross."""
    a, b = P.STAB_SLIDER
    lo, sh, top = P.STAB_SLIDER_Z
    s = block(-a / 2, a / 2, -b / 2, b / 2, lo, sh)
    for u, v in P.STAB_CROSS:
        s += block(-u / 2, u / 2, -v / 2, v / 2, sh, top)
    return s


def stab_stems(press=0.0):
    """Each stabiliser's slider with its cross, in the key's frame, down by press."""
    left, right = (stab_slider().moved(Pos(x, P.SW_R, PLATE_TOP - press))
                   for x in (-P.STAB_OFFSET_2U, P.STAB_OFFSET_2U))
    return left + right


@lru_cache(maxsize=1)
def stab_housing():
    """One fixed housing about its stem's axis, z from the plate's top, y out
    from the stem away from the wire: the flange on the plate (a frame at the
    outer end, two arms at the wire's), four L pillars, the body through the
    plate with its side wedges, the latch in the frame and the wire's clip."""
    w, ww, wp = P.STAB_WIDE
    ft, arms = P.STAB_FLANGE
    deep, b0, b1, b2 = P.STAB_BODY
    (g0, gy), (g1, gy1) = P.STAB_ARMS_GAP
    sx, sy = P.STAB_SLIDER[0] / 2 + 0.1, P.STAB_SLIDER[1] / 2 + 0.1       # the slider's way down
    h = block(-w / 2, w / 2, arms, P.STAB_OUT, 0, ft)
    h += side_cut(w, (b0, 0.01), (b1, 0.01), (b2, -deep), (b0, -deep))
    v0, v1, v2 = P.STAB_WEDGE
    h += side_cut(ww, (v0, 0), (v1, 0), (v2, -deep), (v0, -deep))
    pt, pw, p0, p1, p2, p3, t = P.STAB_PILLARS
    for s in (-1, 1):
        for y0, y1, leg in ((p0, p1, p0), (p2, p3, p3 - t)):             # each L: along y, then along x
            h += block(*sorted((s * wp / 2, s * (wp / 2 - t))), y0, y1, 0, pt)
            h += block(*sorted((s * wp / 2, s * (wp / 2 - pw))), leg, leg + t, 0, pt)
    h -= block(-sx, sx, -sy, sy, -deep - 1, ft + 1)
    fw, f0, f1 = P.STAB_FRAME
    h -= block(-fw / 2, fw / 2, 0, f1, -3.15, ft + 1)                    # the frame's window, and the latch's room
    clip_y, clip_z, foot, foot_w = P.STAB_CLIP
    for g, y in ((g0, gy), (g1, gy1 + 1.3)):                             # the wire's way in, over the clip's foot
        h -= block(-g / 2, g / 2, arms - 1, y, -deep + foot, ft + 1)
    lw, l0, l1, l2, lt = P.STAB_LATCH
    t_p = P.PLATE_CLIP_T
    h += side_cut(lw, (l0, -deep), (l0, lt), (l1, lt), (l1, -t_p - 0.1), (l2, -t_p - 0.5), (l1, -deep + 0.4),
                  (l1 - 0.5, -deep))
    end = P.STAB_OUT - P.STAB_LENGTH
    h += block(-foot_w / 2, foot_w / 2, end, b0 + 0.5, -deep, -deep + foot)
    h += block(-w / 2, w / 2, end, clip_y, -deep, -clip_z)
    py, pz, wr = P.STAB_WIRE
    h -= Cylinder(wr + 0.02, 20, rotation=(0, 90, 0)).moved(Pos(0, py, pz))   # the clip and body take the wire
    return h


def stab_boss_opening():
    """The widest round boss that goes down between the four pillars, about the stem."""
    _, wp = P.STAB_WIDE[1:]
    _, pw, p0, p1, p2, p3, t = P.STAB_PILLARS
    return 2 * min(math.hypot(x, y) for x, y in ((wp / 2 - t, p1), (wp / 2 - t, p2), (wp / 2 - pw, p0 + t), (wp / 2 - pw, p3 - t)))


def stab_housings():
    """Both fixed housings in the key's frame."""
    left, right = (stab_housing().moved(Pos(x, P.SW_R, PLATE_TOP)) for x in (-P.STAB_OFFSET_2U, P.STAB_OFFSET_2U))
    return left + right


def stabiliser_look(k, label, press=0.0):
    """Key k's pair for the viewer: the housings, the sliders with the wire's
    slot open in them, and the wire, each on its own so they can move."""
    key = f"Key {k + 1}"
    lo, hi = -P.STAB_SLIDER_Z[1], P.STAB_WIRE_END[1] + P.STAB_WIRE[2] + 0.1
    sliders = stab_stems(press)
    for x in (-P.STAB_OFFSET_2U, P.STAB_OFFSET_2U):
        sliders -= block(x - 0.9, x + 0.9, P.SW_R - 9, P.SW_R + 2.1, PLATE_TOP + lo - press, PLATE_TOP + hi - press)
    loc = cap_frame(k)
    return Compound(label=label, children=[
        named(stab_housings().moved(loc), f"{key} stabiliser housings", "stab"),
        named(sliders.moved(loc), f"{key} stabiliser sliders", "stab"),
        named(stab_wire(press).moved(loc), f"{key} stabiliser wire", "stab")])
