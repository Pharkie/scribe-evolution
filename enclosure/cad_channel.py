"""Profile F. Distance across the tape starts at the seated edge.
Depth is measured from the lens apex towards the flat backing.
"""
import math
import params as P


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
