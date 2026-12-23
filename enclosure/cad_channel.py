"""Profile F. Distance across the tape starts at the seated edge.
Depth is measured from the lens apex towards the flat backing.
"""
import math
import params as P


def strip_bends():
    """Every bend the strip makes in the head, by name: the parameter that sets
    it and its radius to the strip's middle. The code that draws a bend takes
    its radius from here, and led_bend_fail checks every entry: add a new bend
    here. (The base's ring is a curve, not a radius: cad_base.band_bend_inside.)"""
    return {
        "out of the bore": ("LED_BEND_R", P.LED_BEND_R),
        "up behind the printer": ("LED_BEND_R", P.LED_BEND_R),
        "hairpin": ("LED_HAIRPIN_R", P.LED_HAIRPIN_R),
        "down onto the floor": ("LED_FLOOR_BEND_R", P.LED_FLOOR_BEND_R),
        # loop_skin's corners: the strip lies 0.05 off the head's inside
        "round the head's corners": ("HEAD_R", P.HEAD_R - P.HEAD_WALL - 0.05 - P.LED_STRIP_T / 2),
    }


def strip_bend_r(name):
    return strip_bends()[name][1]


def strip_bend_inside():
    """Each of strip_bends() as the radius inside the strip."""
    return {name: r - P.LED_STRIP_T / 2 for name, (_, r) in strip_bends().items()}


def lens_drop(x, gap=0.0):
    r = P.LED_F_RADIUS + gap
    return r - math.sqrt(max(0, r * r - x * x))


def cradle(edge=0.0, steps=7):
    """Lower arc only, with straight entry all the way down to the centre."""
    mid = P.LED_STRIP_W / 2 + edge
    return [(mid * i / steps, lens_drop(mid * (1 - i / steps), P.LED_F_GAP))
            for i in range(steps + 1)]


def lens_rows(steps=8):
    """Semicircle and thin flat substrate, in the measured envelope."""
    return [(P.LED_STRIP_W / 2 + P.LED_F_RADIUS * math.sin(a),
             P.LED_F_RADIUS * (1 - math.cos(a)))
            for a in (math.pi * i / (2 * steps) for i in range(-steps, steps + 1))]


def bow(angle):
    """Ease out above RevA's L1 corner only. Zero slope at both ends."""
    amount, centre, span = P.LED_F_RELIEF
    u = (math.degrees(angle) - centre + 180) % 360 - 180
    return amount * (1 + math.cos(math.pi * u / span)) / 2 if abs(u) < span else 0.0
