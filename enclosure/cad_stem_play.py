"""Scribe Evolution enclosure — what holds the stem's halves, and how loose each joint is (scb-ft4s).

stem_held_checks and stem_keyed_checks are the two checks that were missing: until
23 Dec 2026 every check of the stem's joints used the whole stem, and so did Test
prints 10's pieces, so nothing asked what happens to two separate halves.
"""
from __future__ import annotations

import params as P
import math
from build123d import Pos, Rot
from cad_common import HEAD_Z0, PLATE_TOP, TILT, vol
from cad_plate import beam, slide, stem_hook_span
from cad_stem_halves import SEAM_ARM_AT, SEAM_ARM_L, SEAM_ARM_X, SEAM_ARM_Y, SEAM_TONGUE_X
from cad_stem_options import option_parts, seat_root, seat_z

HALF_STEPS = (0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0)


# ---------------------------------------------------------------- the two checks
def first_stop(half, way, others, frame=None):
    """How far half moves along y (way 1 front, -1 back) before it meets others
    more than it does at home; None if it never does within 5 mm."""
    def meets(d):
        step = Pos(0, way * d, 0)
        q = half.moved(step if frame is None else frame * step * frame.inverse())
        return [vol(q & o) for o in others]
    # each part round it on its own: a rib inside lets go as one outside bites
    home = meets(0.0)
    for d in HALF_STEPS:
        if max(v - h for v, h in zip(meets(d), home)) > 0.02:
            return d
    return None


def stem_held_checks(parts, head_body):
    """Each half of the stem, alone, is stopped by something round it within
    STEM_HALVES_LOOSE of home, at the foot (the plate, and the ring if there is
    one) and at the head. parts: option_parts()'s. Returns (fails, notes)."""
    fails, notes = [], []
    foot = [parts[k] for k in ("plate", "ring") if k in parts]
    for where, others, frame in (("foot", foot, None), ("head", [head_body], TILT)):
        for name, way in (("front", 1), ("back", -1)):
            d = first_stop(parts[name], way, others, frame)
            said = "nothing stops it" if d is None else f"stopped within {d:g}"
            notes.append(f"stem halves at the {where}: the {name} half pulled out from the seam, {said}")
            if d is None or d > P.STEM_HALVES_LOOSE + 1e-6:
                fails.append(f"stem halves: at the {where} the {name} half comes away from the seam, {said} "
                             f"(need {P.STEM_HALVES_LOOSE:g})")
    return fails, notes


def stem_keyed_checks(parts, opt):
    """The foot cannot go fully home turned away from its key, even with the
    halves pushed apart as far as the key needs. The stem is turned so the
    plate's key bears on the middle of the front half. A: the key is on the
    stem and its socket is one solid piece. Returns (fails, notes, how high
    it stands when it stops)."""
    front, back, pl, ring = parts["front"], parts["back"], parts["plate"], parts.get("ring")
    need = 1.0 - P.FIT + 0.05                  # the key stands 1.0 out of the spigot
    turn = Rot(0, 0, 180.0 if opt == "A" else (P.STEM_TURNED[1] if opt == "C" else P.KEY_ANGLE) - 90.0)

    def meets(up):
        f = front if opt == "A" else front.moved(Pos(0, need, 0))
        v = vol(f.moved(Pos(0, 0, up) * turn) & pl) + vol(back.moved(Pos(0, 0, up) * turn) & pl)
        return v + (vol(f & ring) if ring is not None else 0.0)
    home = meets(0.0)
    stands = 0.0
    if home > 3.0:
        ups = [0.5 * i for i in range(1, 34)]
        stands = next((u for u in ups if meets(u) < 1.0), ups[-1])
        if ring is not None:                   # the halves never open, so the key stops at the foot's face
            stands = P.STEM_SPIGOT_L
    notes = [f"stem turned off its key: " + (f"stands about {stands:g} proud of home, plain to see" if stands else
             f"goes home: its halves open {need:g} and swallow the key")]
    return ([] if stands >= 5.0 else [f"the stem goes onto the base off its key ({notes[0]})"]), notes, stands


# ---------------------------------------------------------------- how loose each joint is
def joint_play(where, opt="today", err=0.0, clips=True):
    """The most each joint moves with every part rigid: both halves given six
    small movements each, every contact a gap they may use up, and each
    movement in turn made as large as the gaps allow (a linear programme).
    where "foot" or "head"; err: extra looseness, a side, from printing; clips
    False: the seam's clips have let go. Half of the total swing each way,
    except lift and the seam's opening (over SEAM_FIT at home)."""
    import numpy as np
    from scipy.optimize import linprog
    new = opt != "today"
    L = P.STEM_SPIGOT_L
    rows, gaps = [], []

    def u(half, p, n):
        """Coefficients of n . (t + w x p) for half 0 (front) or 1 (back)."""
        row = np.zeros(12)
        row[6 * half:6 * half + 3] = n
        row[6 * half + 3:6 * half + 6] = np.cross(p, n)
        return row

    def at(r, deg, z):
        t = math.radians(deg)
        return np.array([r * math.cos(t), r * math.sin(t), z])

    def out(deg):
        return at(1.0, deg, 0.0)
    a = math.degrees(math.asin(P.SEAM_Y / P.SPIGOT_R))
    arcs = ((0, np.linspace(a, 180 - a, 13)), (1, np.linspace(180 - a, 360 + a, 17)))
    male = where == "head" or opt == "A"       # the stem's own spigot goes into a socket
    dn = -1.0 if where == "foot" and opt == "A" else 1.0
    z_home = HEAD_Z0 if where == "head" else (seat_root() if opt == "A" else PLATE_TOP)
    key = P.STEM_TURNED[1] if (opt == "C" and where == "foot") else P.KEY_ANGLE
    back = P.STEM_RELEASE[1 if where == "head" else 0]
    snug = max(0.0, err - P.STEM_RIB_BITE)       # a rib, after its crush
    z_rib = L - 2.9 - 0.5 - P.STEM_RIB[1] / 2

    def add(row, gap):
        rows.append(row)
        gaps.append(gap)
    for half, degs in arcs:
        for d in degs:
            for z in (0.0, L - 3.0):
                add(u(half, at(P.SPIGOT_R, d, dn * z), (1 if male else -1) * out(d)), P.FIT + err)
        ribs = [d for d in P.STEM_RIB_ANGLES if (half == 0) == (a < d < 180 - a)]
        if new and (male or opt == "B"):
            for d in ribs:
                add(u(half, at(P.SPIGOT_R, d, dn * z_rib), (1 if male else -1) * out(d)), snug)
        if where == "foot" and opt in ("B", "C", "D"):
            ri, h, land = P.STEM_RING
            for d in degs:
                for z in (0.6, h - 1.5):
                    add(u(half, at(ri, d, z), out(d)), P.STEM_RING_FIT + err)
            for d in ribs:
                add(u(half, at(ri, d, h - 2.8), out(d)), snug)
        # the seat
        for d in degs:
            if where == "head":
                add(u(half, at(P.STEM_SEAT_R, d, 0), np.array([0, 0, 1.0])), 0.0)
            elif opt == "A":
                add(u(half, at(12.4, d, 1.6), out(d) - np.array([0, 0, 1.0])), 0.0)
            else:
                add(u(half, at(22.0, d, 0), np.array([0, 0, -1.0])), 0.0)
    # the hooks: each bears on the half it is in
    lift = max(0.0, err - P.STEM_PRELOAD) if new else 0.1 + err
    turned_foot = opt == "C" and where == "foot"
    for d, half in (((357.0, 1), (177.0, 1)) if turned_foot else ((90.0, 0), (270.0, 1))):
        k = 1.0 / math.tan(math.radians(back))
        if where == "head":
            n = np.array([0, 0, -1.0]) + k * out(d)
        else:
            n = np.array([0, 0, 1.0]) + (k if male else -k) * out(d)
        add(u(half, at(P.SPIGOT_R, d, dn * (L - 2)), n), lift)
    # the key: in or on the back half
    side = out(key + 90.0)
    for z in ((z_rib,) if new else (0.0, L)):
        for s in (-1, 1):
            add(u(1, at(P.SPIGOT_R + 0.5, key, dn * z), s * side), snug if new else P.FIT + err)
    # the halves against each other
    y = np.array([0, 1.0, 0])
    joint_z = [0.0, dn * L] if male else [0.0, L - 3.0]
    along = [z - z_home for z in np.linspace(PLATE_TOP + 25, HEAD_Z0 - 5, 6)]
    r_in = 9.5 if male else 18.0
    for x in (-1, 1):
        for z, r, g in [(z, r_in, P.STEM_END_SEAM if new else P.SEAM_FIT) for z in joint_z] + \
                [(z, 8.0, P.SEAM_FIT) for z in along]:
            p = np.array([x * r, P.SEAM_Y, z])
            add(u(1, p, y) - u(0, p, y), g + err)
        for za in SEAM_ARM_AT if clips else ():
            p = np.array([x * SEAM_TONGUE_X[0], P.SEAM_Y, za + SEAM_ARM_L - z_home])
            add(u(0, p, y) - u(1, p, y), 0.1 + err)
            for n in (np.array([1.0, 0, 0]), np.array([0, 0, 1.0])):
                g = SEAM_TONGUE_X[0] - SEAM_ARM_X[1] if n[0] else 0.3
                for s in (-1, 1):
                    add(s * (u(0, p, n) - u(1, p, n)), g + err)
    A, b = np.array(rows), np.array(gaps)

    def most(c):
        r = linprog(-np.asarray(c, float), A_ub=A, b_ub=b, bounds=[(-20, 20)] * 6 + [(-20, 20)] * 6)
        return r.x @ c if r.success else float("nan")

    def both(i):
        c = np.zeros(12)
        c[i] = c[6 + i] = 0.5
        return c
    deg = math.degrees(1.0)
    lift_way = -1.0 if where == "head" else 1.0
    r_out, z_out = (P.SPIGOT_R, 0.0) if male else (P.POLE_R, 0.0)
    mouth = np.array([0.0, P.SEAM_Y, z_out])
    return {"turn": deg * most(both(5)), "rock_front_back": deg * most(both(3)), "rock_side": deg * most(both(4)),
            "lift": most(lift_way * both(2)), "open": most(u(0, mouth, y) - u(1, mouth, y))}


def stem_push_forces():
    """N: one plate arm pressing out as its hook goes in; one seam clip letting
    go; the pull and the push of a whole joint; its hold home, by the preload."""
    a0, _ = stem_hook_span()
    k, f, _ = beam(a0, P.SNAP_T, lambda s_: P.SNAP_H + P.SNAP_ARC - s_, P.SNAP_HOOK - P.FIT)
    w = SEAM_ARM_Y[1] - SEAM_ARM_Y[0]
    _, fc, _ = beam(SEAM_ARM_L - P.HOOK_W, SEAM_ARM_X[1] - SEAM_ARM_X[0], lambda s_: w, 0.5)
    seat = [2 * k * P.STEM_PRELOAD * slide(b, back=True) for b in P.STEM_RELEASE]
    return {"arm": f, "clip": fc * slide(45.0), "push": 2 * f * slide(45.0), "seat": seat}


def stem_foot_report(opt, head_body):
    """Both checks and the play of both joints, for one option. (fails, notes)."""
    parts = option_parts(opt)
    fails, notes = stem_held_checks(parts, head_body)
    f2, n2, _ = stem_keyed_checks(parts, opt)
    for where in ("foot", "head"):
        for err in (0.0, 0.15):
            q = joint_play(where, opt, err)
            n2.append(f"{where}, " + ("as drawn" if not err else f"printed {err:g} loose a side") + ": turns "
                      f"{q['turn']:.2f} degrees each way, rocks {q['rock_side']:.2f} side to side and "
                      f"{q['rock_front_back']:.2f} front to back, lifts {q['lift']:.2f}, seam opens {q['open']:.2f}")
    return fails + f2, notes + n2
