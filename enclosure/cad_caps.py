"""Scribe Evolution enclosure — caps."""
from __future__ import annotations

import params as P
import math
from build123d import (
    Axis, Box, Cylinder, Line, Plane, Pos, Rectangle, Rot, Spline, Wire, loft, make_face, revolve,
)
from cad_common import CAP_U, PRESSED_U, cap_frame, key_angle, named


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


def pocket_divide():
    """Where the switch pocket's mouth and each stabiliser pocket's overlap along the chord (scb-o7ny),
    as the |u| halfway through the overlap, or None when they do not meet. The wall between them must
    stand on the bed: left to the pockets' own walls, two slopes cross in a V whose edge starts in
    mid-air, a 12 mm bridge over the bed."""
    pk = pockets()
    sw_half = pk[0][2]
    stab_edge = min(abs(u) - a for u, v, a, b, *_ in pk[1:])
    return (sw_half + stab_edge) / 2 if stab_edge < sw_half else None


def pocket_solid():
    """The pockets as one solid to cut, in the cap's frame. Where the switch pocket's mouth meets a
    stabiliser pocket's, each is clipped square to the chord, P.CAP_POCKET_WALL apart about the middle
    of their overlap, so the wall between them is whole from the bed up (scb-o7ny)."""
    out = None
    uc = pocket_divide()
    big = 200.0
    for u, v, a, b, a1, b1, d in pockets():
        e = 0.05                                   # start just below the underside, so the cut is clean
        ea, eb = e * (a - a1) / d, e * (b - b1) / d
        pk = loft([Plane.XY.offset(CAP_U - e) * Rectangle(2 * (a + ea), 2 * (b + eb)),
                   Plane.XY.offset(CAP_U + d) * Rectangle(2 * a1, 2 * b1)], ruled=True).moved(Pos(u, v, 0))
        if uc is not None:
            half = P.CAP_POCKET_WALL / 2
            if u == 0.0:
                pk &= Box(2 * (uc - half), big, big).moved(Pos(0, v, CAP_U))
            else:
                lo, sgn = uc + half, 1 if u > 0 else -1
                pk &= Box(big, big, big).moved(Pos(sgn * (lo + big / 2), v, CAP_U))
        out = pk if out is None else out + pk
    return out


POCKET_D = max(p[-1] for p in pockets())            # the deepest pocket's flat top


def boss_cyls(grow=0.0, *, stab_d=P.STAB_BOSS_D):
    """Each socket's round boss in the cap's frame, from below the underside to
    its pocket's flat top, with the fit its socket grips with."""
    o = P.STAB_OFFSET_2U
    tops = {round(p[0], 3): p[-1] for p in pockets()}
    return [(Cylinder((stab_d if x else P.STEM_BOSS_D) / 2 + grow, tops[round(x, 3)] + 1).moved(
        Pos(x, P.SW_R, CAP_U + (tops[round(x, 3)] - 1) / 2)), fit)
        for x, fit in ((0.0, P.STEM_FIT), (-o, P.STAB_STEM_FIT), (o, P.STAB_STEM_FIT))]


def cap(k, *, stab_d=P.STAB_BOSS_D):
    """Only the two stabiliser bosses vary for the scb-qn4 fit comparison."""
    ring = revolve(cap_profile_face(), Axis.Z, 360)
    g = P.BTN_SPLIT_GAP / 2
    keep = Box(60, 60, 50).moved(Pos(30 + g, 30 + g, CAP_U))
    c = (ring & keep).moved(Rot(0, 0, key_angle(k) + P.SPLIT_TURN))
    # the pockets over the switch and stabiliser housings, closed all round
    bosses = None
    sockets = None
    for bz, fit in boss_cyls(stab_d=stab_d):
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
