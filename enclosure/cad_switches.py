"""Scribe Evolution enclosure — switches."""
from __future__ import annotations

import params as P
import math
from build123d import (
    Box, Color, Compound, Cone, Cylinder, Location, Plane, Polyline, Pos, RectangleRounded, Rot, extrude,
    loft, make_face,
)
from cad_cache import fresh_shape
from cad_common import KEY_PLUG, PLATE_TOP, cap_frame, named
from cad_stabilisers import stab_housings, stab_stems, stab_wire, stab_wire_angle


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


def key_press_motion(k):
    """One control for the cap, switch and sliders. Tabulate the wire angle
    against travel so dragging, Play and clash sweeps use the same linkage."""
    key = f"Key {k + 1}"
    frame = cap_frame(k)
    py, pz, _ = P.STAB_WIRE
    pivot = (frame * Pos(0, P.SW_R + py, PLATE_TOP + pz)).position
    axis = (frame * Pos(1, 0, 0)).position
    a0, _ = stab_wire_angle()
    gap = P.REST_GAP
    travel = [gap * i / 30 for i in range(31)]
    return {"label": f"Press cap {k + 1}", "nodes": [f"Key cap {k + 1}", f"{key} stem and collar", f"{key} stabiliser sliders"],
            "joints": [{"slide": [0, 0, -1], "min": 0, "max": gap, "label": "Press"}],
            "followers": [{"node": f"{key} stabiliser wire", "turn": list(axis), "at": list(pivot),
                           "samples": [[t, math.degrees(stab_wire_angle(t)[0] - a0)] for t in travel]}],
            "frames": [[0, 0], [600, gap], [1200, gap], [1800, 0]]}


@fresh_shape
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
