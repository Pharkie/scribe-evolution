"""Scribe Evolution enclosure — stabilisers."""
from __future__ import annotations

import params as P
import math
from build123d import Box, Compound, Cylinder, Pos, Rot
from cad_common import PLATE_TOP, cap_frame, named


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


def stabiliser_look(k, label, press=0.0):
    """Open the internal travel paths in the viewer only. The channel and
    slot widths are estimates, not print cuts."""
    key = f"Key {k + 1}"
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
    loc = cap_frame(k)
    return Compound(label=label, children=[
        named(fixed.moved(loc), f"{key} stabiliser housings", "stab"),
        named(sliders.moved(loc), f"{key} stabiliser sliders", "stab"),
        named(stab_wire(press).moved(loc), f"{key} stabiliser wire", "stab")])
