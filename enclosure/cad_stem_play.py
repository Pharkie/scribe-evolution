"""Scribe Evolution enclosure — what holds the stem's halves (scb-ft4s).

stem_held_checks and stem_keyed_checks are the two checks that were missing: until
23 Dec 2026 every check of the stem's joints used the whole stem, and so did Test
prints 10's pieces, so nothing asked what happens to two separate halves.
"""
from __future__ import annotations

import params as P
from build123d import Pos, Rot
from cad_common import TILT, vol
from cad_plate import plate
from cad_stem_halves import stem_halves

HALF_STEPS = (0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0)


def stem_joint_parts(ribs=True, preload=True, bite=None, foot_arrow=True):
    """Every printed part round the stem's foot: {what: solid}. The arguments
    are stem_plain's; without foot_arrow the plate has no arrows either."""
    front, back = stem_halves(ribs, preload, bite, foot_arrow)
    return {"front": front, "back": back, "plate": plate(foot_arrow)[0]}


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
    STEM_HALVES_LOOSE of home, at the foot (the plate) and at the head.
    parts: stem_joint_parts()'s. Returns (fails, notes)."""
    fails, notes = [], []
    for where, others, frame in (("foot", [parts["plate"]], None), ("head", [head_body], TILT)):
        for name, way in (("front", 1), ("back", -1)):
            d = first_stop(parts[name], way, others, frame)
            said = "nothing stops it" if d is None else f"stopped within {d:g}"
            notes.append(f"stem halves at the {where}: the {name} half pulled out from the seam, {said}")
            if d is None or d > P.STEM_HALVES_LOOSE + 1e-6:
                fails.append(f"stem halves: at the {where} the {name} half comes away from the seam, {said} "
                             f"(need {P.STEM_HALVES_LOOSE:g})")
    return fails, notes


def stem_keyed_checks(parts):
    """The foot cannot go fully home turned away from its key: the key is on
    the stem and its socket is one solid piece. The stem is turned half round.
    Returns (fails, notes, how high it stands when it stops)."""
    front, back, pl = parts["front"], parts["back"], parts["plate"]
    turn = Rot(0, 0, 180.0)

    def meets(up):
        return vol(front.moved(Pos(0, 0, up) * turn) & pl) + vol(back.moved(Pos(0, 0, up) * turn) & pl)
    stands = 0.0
    if meets(0.0) > 3.0:
        ups = [0.5 * i for i in range(1, 34)]
        stands = next((u for u in ups if meets(u) < 1.0), ups[-1])
    notes = ["stem turned off its key: " + (f"stands about {stands:g} proud of home, plain to see" if stands else "goes home")]
    return ([] if stands >= 5.0 else [f"the stem goes onto the base off its key ({notes[0]})"]), notes, stands
