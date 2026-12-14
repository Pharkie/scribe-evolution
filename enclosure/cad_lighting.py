"""Scribe Evolution enclosure — lighting."""
from __future__ import annotations

import params as P
from build123d import Box, Cylinder, Pos, Rectangle, Rot, loft
from cad_base import port_sector
from cad_common import HEAD_Z0, TILT, WALL, ell_loft, named
from cad_head import led_floor_gap, led_ring, led_stem_y, led_y, led_z_twist
from cad_stem import led_bend_z, led_stem_strip
from cad_wiring import led_link


def strip_arc(cy, cz, R, up):
    """A quarter of the strip round (cy, cz), in the head frame, its middle R
    out (stage 25b): up, the first bend (from +z round to -y, its centre
    behind and under it), else the second (from -y round to +z, its centre
    above and in front)."""
    W, T = P.LED_STRIP_W, P.LED_STRIP_T
    ring = (Cylinder(R + T / 2, W) - Cylinder(R - T / 2, W + 1)).moved(Rot(0, 90, 0)).moved(Pos(0, cy, cz))
    q = R + T
    if up:
        return ring & Box(W + 2, q, q).moved(Pos(0, cy + q / 2, cz + q / 2))
    return ring & Box(W + 2, q, q).moved(Pos(0, cy - q / 2, cz - q / 2))


def strip_run_local():
    """The strip from the bore's front wall to the loop plane (stage 25b):
    up the wall to led_bend_z(), back in the band under the printer (its
    middle LED_UNDER_Z over the floor's outside) and up behind the printer to
    led_z_twist(), two bends of LED_BEND_R. Head frame."""
    W, T, R = P.LED_STRIP_W, P.LED_STRIP_T, P.LED_BEND_R
    y0, yc = led_stem_y(), led_y()
    zb = led_bend_z()
    zr = HEAD_Z0 + P.LED_UNDER_Z
    z1 = zr - R                                       # the first bend's centre height, under the band
    z1 = zb
    assert abs((zb + R) - zr) < 0.31, (zb + R, zr)
    run = Box(W, (y0 - R) - (yc + R), T).moved(Pos(0, ((y0 - R) + (yc + R)) / 2, zr))
    up = Box(W, T, led_z_twist() - (zr + R)).moved(Pos(0, yc, (led_z_twist() + zr + R) / 2))
    stub = Box(W, T, 0.5).moved(Pos(0, y0, zb))       # 0.25 over the stem strip's end, so they are one piece
    return stub + strip_arc(y0 - R, zb, R, True) + run + strip_arc(yc + R, zr + R, R, False) + up


def head_strip_local():
    """The strip in the head, head frame: from the bore's front wall (the
    hand-over, led_bend_z) back in the band under the printer and up behind
    it (strip_run_local, stage 25b), a 90 degree twist (LED_TWIST_L) that
    turns its LEDs from the front (+y) to the right (+x), a hairpin over to
    the right, its leg down in its guide (hairpin_guide) to the floor, then
    round the head flat on its inside, LEDs into the wall: the floor's right
    run, the right wall, the top, the left wall and the floor's left run, to
    its end short of the socket."""
    yc = led_y()
    W, T = P.LED_STRIP_W, P.LED_STRIP_T
    z_tw = led_z_twist()
    z_top = z_tw + P.LED_TWIST_L
    up = strip_run_local()
    secs = [Pos(0, yc, z_tw + P.LED_TWIST_L * k / 6) * Rot(0, 0, -90 * k / 6) * Rectangle(W, T) for k in range(7)]
    twist = loft(secs)
    R = P.LED_HAIRPIN_R
    hp = (Cylinder(R + T / 2, W) - Cylinder(R - T / 2, W + 1)).moved(Rot(90, 0, 0)).moved(Pos(R, yc, z_top))
    hp &= Box(4 * R, 2 * W, 2 * R).moved(Pos(R, yc, z_top + R))
    x_leg = 2 * R
    zf = HEAD_Z0 + P.HEAD_WALL + 0.05 + T / 2                     # the floor run's middle
    rb = P.LED_FLOOR_BEND_R
    leg = Box(T, W, z_top - (zf + rb)).moved(Pos(x_leg, yc, (z_top + zf + rb) / 2))
    bend = (Cylinder(rb + T / 2, W) - Cylinder(rb - T / 2, W + 1)).moved(Rot(90, 0, 0)).moved(Pos(x_leg + rb, yc, zf + rb))
    bend &= Box(rb + T, W + 2, rb + T).moved(Pos(x_leg + rb - (rb + T) / 2, yc, zf + rb - (rb + T) / 2))
    loop = led_ring(0.05, 0.05 + T, yc - W / 2, yc + W / 2)
    g0, g1 = led_floor_gap()
    loop -= Box(x_leg + rb - g0, 30, 30).moved(Pos((x_leg + rb + g0) / 2, yc, HEAD_Z0 + 15))
    return up + twist + hp + leg + bend + loop


def led_path():
    """The strip: the U channel round the base wall (not the port sector), the
    three wires from its end to the stem strip (LED_LINK), the stem strip in
    its slot up the bore, LEDs out to the front (stage 15), and round the head
    in its channel (head_strip_local, stage 13)."""
    lo = P.LED_BAND_Z[0]
    strip = ell_loft([lo, lo + P.LED_STRIP_W], WALL + 0.2) - ell_loft([lo - 1, lo + P.LED_STRIP_W + 1], WALL + 0.2 + P.LED_STRIP_T)
    strip -= port_sector()
    riser = led_stem_strip()
    return [named(strip, "LED strip base channel", "led"), named(riser, "LED strip up the stem", "led"),
            named(head_strip_local().moved(TILT), "LED strip in the head", "led"),
            named(led_link(), "LED link wires (base strip's end to the stem strip)", "led")]
