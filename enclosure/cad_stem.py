"""Scribe Evolution enclosure — stem."""
from __future__ import annotations

import params as P
import math
from build123d import (
    Axis, Box, Circle, Cone, Cylinder, Line, Location, Polyline, Pos, Rot, Spline, Vector, Wire, loft,
    make_face, revolve, extrude,
)
from cad_arrows import cut_arrows
from cad_base import port_gap_x
from cad_cache import fresh_shape
from cad_channel import bow, cradle, lens_rows, lens_drop
from cad_common import HEAD_Z0, PLATE_TOP, POLE_TOP, TILT, WALL, ell_ab, named, vol
from cad_joints import groove_floor, socket_cut, spigot
from cad_plate import plate_collar


# ---------------------------------------------------------------- the stem
def stem_profile_pts():
    """(r, z) up the outside: the pole, then the original's foot flare from
    where it is as wide as the pole down to its neck, r 9.3 [the original],
    squeezed to STEM_FLARE_H tall (scb-ah0, Adam 9 Dec: the stem looked
    "quite chunky"; until then the flare was the original's own 31.1)."""
    foot = [(r, z) for z, r in P.UC_FOOT_FLARE]
    z_start = None
    for (r0, z0), (r1, z1) in zip(foot, foot[1:]):
        if r1 <= P.POLE_R <= r0:
            z_start = z0 + (P.POLE_R - r0) / (r1 - r0) * (z1 - z0)
    k = P.STEM_FLARE_H / (foot[-1][1] - z_start)
    return [(P.POLE_R, POLE_TOP)] + [(r, POLE_TOP + (z - z_start) * k) for r, z in foot if z > z_start]


def stem_top_gap(st):
    """mm3 of a ring 0.6 deep under the stem's tilted top, from the bore out
    to 1.0 past the spigot, that the stem does not fill."""
    ring = Cylinder(P.SPIGOT_R + 1.0, 0.6).moved(Pos(0, 0, HEAD_Z0 - 0.31)) - \
        Cylinder(P.CABLE_BORE / 2 + 0.2, 2).moved(Pos(0, 0, HEAD_Z0))
    ring = ring.moved(TILT)
    return vol(ring) - vol(ring & st)


def foot_wall():
    """The least wall between the stem's bottom socket (its sides, groove and
    45 degree roof, up to where the roof meets the bore) and the stem's
    outside, measured on the profile, which both are turned from (the key's
    slot stays under the pole's top). Past the roof the bore has the neck's
    own wall, NECK_WALL. Option A: the plate's foot, round the socket the stem's
    end goes down into, from its mouth (where the 45 degree seat starts) to its floor."""
    flare = stem_profile_pts()
    outside = [Line((P.POLE_R, 0, PLATE_TOP), (P.POLE_R, 0, POLE_TOP)), Spline(*[(r, 0, z) for r, z in flare]),
               Line((flare[-1][0], 0, flare[-1][1]), (P.STEM_D / 2, 0, flare[-1][1] + 5))]
    r = P.SPIGOT_R + P.FIT
    if P.STEM_FOOT == "A":
        from cad_stem_options import seat_root
        mouth = seat_root() + P.FIT             # the seat's cone meets the socket's side here
        floor = seat_root() - P.STEM_SPIGOT_L - 0.5
        rg = r + P.SNAP_HOOK + 0.2
        socket = Polyline((r, 0, mouth), (r, 0, floor + 5.0), (rg, 0, floor + 5.0), (rg, 0, floor), (0, 0, floor))
        return min(socket.distance_to(e) for e in outside)
    top = PLATE_TOP + P.STEM_SPIGOT_L
    rg, g_lo = r + P.SNAP_HOOK + 0.2, top - 2.9
    rb = P.CABLE_BORE / 2
    b1 = P.STEM_RELEASE[0]
    socket = Polyline((r, 0, PLATE_TOP), (r, 0, groove_floor(top, r, b1)), (rg, 0, groove_floor(top, rg, b1)),
                      (rg, 0, g_lo + 1.8), (r, 0, g_lo + 1.8 + rg - r),
                      (r, 0, top + 0.5), (rb, 0, top + 0.5 + r - rb))
    # (socket is a polyline, a wire: no volume to bury; plain distance_to is exact; scb-vg28)
    return min(socket.distance_to(e) for e in outside)


def head_flare_z(z_uc):
    """The original's head flare height z_uc in the assembly: its top plane
    meets the axis at HEAD_Z0."""
    return HEAD_Z0 - (P.UC_TOP_Z - z_uc)


def stem(led=True, split=False):
    """The stem as it stands. split=True (stage 25c, scb-4zi): its two
    halves, [front (H1), back (H2)], ribs, tongue and snaps included, with the
    seam's SEAM_FIT between them, as the assembly and the print files have
    them; split=False: the whole stem as one solid, for the checks that do not
    look inside the bore (it has no ribs). See stem_plain and stem_halves."""
    from cad_stem_halves import stem_halves
    if not split:
        return stem_plain(led)
    return stem_halves()


def stem_outer():
    """The stem's outside, solid, from the plate to its tilted top (stem_plain)."""
    flare = stem_profile_pts()
    r_n = P.STEM_D / 2
    # the neck ends where the head flare's loft starts, on the loft's own first
    # section, made the neck's circle (the original's is r 9.3, 0.03 off the
    # axis): two cylinders 0.03 apart left the mesh open there (91 edges)
    z_neck_top = head_flare_z(P.UC_HEAD_FLARE[0][0])
    edges = [Line((0, 0, PLATE_TOP), (P.POLE_R, 0, PLATE_TOP)),
             Line((P.POLE_R, 0, PLATE_TOP), (P.POLE_R, 0, POLE_TOP)),
             Spline(*[(r, 0, z) for r, z in flare]),
             Line((flare[-1][0], 0, flare[-1][1]), (r_n, 0, z_neck_top)),
             Line((r_n, 0, z_neck_top), (0, 0, z_neck_top)),
             Line((0, 0, z_neck_top), (0, 0, PLATE_TOP))]
    s = revolve(make_face(Wire(edges)), Axis.Z, 360)
    secs = [Pos(0, 0, z_neck_top) * Circle(r_n)] + \
        [Pos(0, -c, head_flare_z(z)) * Circle(r) for z, r, c in P.UC_HEAD_FLARE[1:]]
    s += loft(secs, ruled=False)
    return s & Box(200, 200, 400).moved(Pos(0, 0, -200)).moved(Rot(P.HEAD_TILT, 0, 0)).moved(Pos(0, 0, HEAD_Z0))


@fresh_shape
def stem_plain(led=True):
    """The slim stem (stage 3): the pole, the original's foot flare down to
    its r 9.3 neck, the neck, and the original's head flare, which leans with
    the top: a loft of its sections, each centre moved towards the back.
    Cut on top by the tilted plane (HEAD_TILT, facing the back), with the
    keyed snap spigot standing square to it. With led, the LED strip's
    housing up its bore (stage 15; Test prints 6's joint pieces leave it out)."""
    if P.STEM_FOOT != "today":                 # scb-ft4s
        from cad_stem_options import option_stem
        return [named(option_stem(P.STEM_FOOT, led), "Stem", "white")]
    s = stem_outer()
    s -= plate_collar(PLATE_TOP, socket=True)
    s -= socket_cut(PLATE_TOP, P.STEM_SPIGOT_L, P.STEM_RELEASE[0])
    s += spigot(HEAD_Z0, P.STEM_SPIGOT_L, back=P.STEM_RELEASE[1]).moved(TILT)
    s -= bore_path(P.CABLE_BORE / 2)
    s = cut_arrows(s, "stem")                  # stage 23 (scb-6cl): F's and G's
    if led:
        s += led_housing()
    return [named(s, "Stem", "white")]


def bore_path(r, z_lo=None):
    """The cable bore, r round, as it runs (scb-j1e): up the axis to the plane
    that halves the head's lean, then along the tilted top's axis through the
    spigot. Both cylinders cut that plane in the same ellipse, a mitre, so the
    bore bends with no ledge. (Stages 3 to 11 cut it straight up and let the
    spigot bring its own tilted bore: where they met on the tilted plane they
    left two crescents 0.11 wide, which the mesh drew straight across the bore,
    a half moon and a triangle; Adam saw both in Plynth, 9 Dec.)"""
    z_lo = PLATE_TOP - 1 if z_lo is None else z_lo
    below = Box(200, 200, 400).moved(Pos(0, 0, -200)).moved(Rot(P.HEAD_TILT / 2, 0, 0)).moved(Pos(0, 0, HEAD_Z0))
    up = Cylinder(r, HEAD_Z0 + 20 - z_lo).moved(Pos(0, 0, (HEAD_Z0 + 20 + z_lo) / 2)) & below
    top = Cylinder(r, P.STEM_SPIGOT_L + 25).moved(Pos(0, 0, HEAD_Z0 + (P.STEM_SPIGOT_L + 5) / 2)).moved(TILT) - below
    return up + top


def mitred(prism, z_lo, top_z=None):
    """A prism along the bore's axis (built in the bore's own frame, its axis
    z, from below z_lo to above the stem's top), bent as the bore is
    (bore_path): straight up to the plane that halves the head's lean, along
    the tilted axis above it, to the top spigot's face (or to top_z)."""
    below = Box(200, 200, 400).moved(Pos(0, 0, -200)).moved(Rot(P.HEAD_TILT / 2, 0, 0)).moved(Pos(0, 0, HEAD_Z0))
    top_z = HEAD_Z0 + P.STEM_SPIGOT_L if top_z is None else top_z
    up = prism & Box(60, 60, HEAD_Z0 + 20 - z_lo).moved(Pos(0, 0, (HEAD_Z0 + 20 + z_lo) / 2)) & below
    tilted = (prism & Box(60, 60, top_z - HEAD_Z0 + 20).moved(Pos(0, 0, (top_z + HEAD_Z0 - 20) / 2))).moved(TILT) - below
    return up + tilted


def led_stem_section():
    """The strip's slot on the bore's front wall (stage 15, scb-1xy), in the
    bore's own section (x across, +y the front, towards the user): the slot's
    width and depth (the strip and LED_CHANNEL_FIT), y_f its land, the flat
    the LEDs face, on the chord where the slot's corners meet the bore, so
    the neck's wall behind it is NECK_WALL at its edges and 2.5 in the middle;
    y_b the lips' back face; and the housing's half-width."""
    R = P.CABLE_BORE / 2
    sw, sd = P.LED_STRIP_W + P.LED_CHANNEL_FIT, P.LED_STRIP_T + P.LED_CHANNEL_FIT
    y_f = math.sqrt(R * R - (sw / 2) ** 2)
    return sw, sd, y_f, y_f - sd - P.LED_STEM_LIP[1], sw / 2 + P.LED_STEM_SIDE


def in_led_housing(x, y, m=0.3):
    """Whether (x, y), in the bore's section, is within m of the housing's
    solid (the lips, the side walls and the land), not in its slot."""
    sw, sd, y_f, y_b, half = led_stem_section()
    if y < y_b - m or abs(x) > half + m:
        return False
    toe = lens_drop(max(0, -x))
    return abs(x) > sw / 2 - m or y >= y_f - toe - m


def socket_roof_apex():
    """Where the stem's bottom socket's 45 degree roof (socket_cut), carried
    on inwards, would meet the axis."""
    return PLATE_TOP + P.STEM_SPIGOT_L + 0.5 - 0.01 + P.SPIGOT_R + P.FIT


def led_housing():
    """Open tray on H1, lens against +y. H2 closes it with a flat back."""
    sw, sd, y_f, y_b, half = led_stem_section()
    R = P.CABLE_BORE / 2
    H, zc = 200.0, 100.0
    h = Box(2 * half, R + 1 - y_b, H).moved(Pos(0, (R + 1 + y_b) / 2, zc)) & Cylinder(R + 0.6, H).moved(Pos(0, 0, zc))
    # In the split stem the local floor is the left edge, and the strip
    # lowers straight through the open seam instead of threading endwise.
    a = sw / 2
    pts = [(u - a, y_f - d) for u, d in cradle(P.LED_CHANNEL_FIT / 2)]
    pts += [(a, y_f), (a, y_b + .55), (a + .25, y_b + .25),
            (a + .25, y_b - 1), (-a - .25, y_b - 1), (-a - .25, y_b + .25), (-a, y_b + .55)]
    h -= extrude(make_face(Polyline(*pts, close=True)), H + 2, dir=(0,0,1))
    # 0.1 over the roof's own cone, so their faces do not coincide (they made
    # the stem invalid), and stopped 1.0 short of its apex
    z_a = socket_roof_apex() + 0.1
    roof = Cone(z_a - 10.0, 1.0, z_a - 11.0).moved(Pos(0, 0, 10.0 + (z_a - 11.0) / 2))
    return mitred(h - roof, 10.0, led_bend_z())


def led_bend_z():
    """Where the strip leaves the bore's front wall (stage 25b, scb-4zi): the
    bend back out of it starts here, in the head frame, 2.0 under the top
    spigot's face, so the strip and its housing stop here and the strip
    runs back over the spigot in the band under the printer."""
    return HEAD_Z0 + P.STEM_SPIGOT_L - 2.0


def led_stem_z0():
    """The stem strip's foot: 0.5 above where both lips are whole."""
    sw, sd, y_f, y_b, half = led_stem_section()
    return socket_roof_apex() - math.hypot(sw / 2 - P.LED_STEM_LIP[0], y_b) + 0.5


def led_stem_strip():
    """The strip in its slot up the stem, LEDs out, 0.2 off the land (as in
    the base's channel), from led_stem_z0() to the top spigot's face."""
    sw, sd, y_f, y_b, half = led_stem_section()
    z0 = led_stem_z0()
    t = P.LED_STRIP_T
    # Stop the shaped section just before the transition into the head.
    pts = [(h - P.LED_STRIP_W / 2, y_f - .2 - d) for h, d in lens_rows()]
    pts.extend([(x, y_f - .2 - t) for x in (P.LED_STRIP_W / 2, -P.LED_STRIP_W / 2)])
    return mitred(extrude(make_face(Polyline(*pts, close=True)), 300, dir=(0,0,1)), z0, led_bend_z())


def led_handover():
    """Where the head picks the strip up (scb-1xy, scb-9z0): the stem strip's
    end at the top spigot's face, in world terms: (the middle of its end, the
    way it runs on, the way its LEDs face). In the head's own frame (before
    TILT) it is x 0, y = y_f - 0.2 - LED_STRIP_T / 2, z HEAD_Z0 + STEM_SPIGOT_L,
    running up +z, LEDs to +y, 5.0 across x."""
    sw, sd, y_f, y_b, half = led_stem_section()
    y = y_f - 0.2 - P.LED_STRIP_T / 2
    p = (TILT * Location((0, y, led_bend_z()))).position       # stage 25b: where the strip leaves the front wall
    a = math.radians(P.HEAD_TILT)
    return p, Vector(0, -math.sin(a), math.cos(a)), Vector(0, math.cos(a), math.sin(a))


def ring_end(which):
    """The base strip's end (stage 18), at the ports: its middle (in the
    strip's thickness and height) and the polar angle there. "right" is the
    USB-C side (+x), "left" the barrel jack's (-x)."""
    z = P.LED_BAND_Z[0] + P.LED_STRIP_W / 2
    a, b = ell_ab(z)
    w = P.LED_F_COVER + P.LED_F_GAP - .08 + P.LED_STRIP_T / 2              # as led_path() lofts it
    x = port_gap_x()[1 if which == "right" else 0]   # the strip stops square at the gap's sides
    left, right = -math.pi, 0.
    for _ in range(32):
        t = (left + right) / 2
        if (a - w + bow(t)) * math.cos(t) < x:
            left = t
        else:
            right = t
    y = (b - w + bow(t)) * math.sin(t)
    return (x, y, z), math.atan2(y, x)


def led_link_points():
    from cad_wiring import LEAD_ROUTES
    if "link" in LEAD_ROUTES:
        return LEAD_ROUTES["link"][1]
    return led_link_points_stage15()


def led_link_points_stage15():
    """The link's route (LED_LINK; stage 18, scb-4f1): three wires from the
    base strip's end at the ports (LED_LINK_END: the barrel jack's side), up
    over the channel's lip, in past J12 (17.6 tall, so beside it, not over)
    between key 3's and key 2's stabilisers, over J11 and J2, under the
    plate at LED_LINK_Z to the bore, and up through the plate's spigot to the
    stem strip's foot. World (x, y, z). (Stage 15's route left from the
    channel's other end, by the rocker, round key 2's stabiliser.)"""
    (xs, ys, z_s), phi = ring_end(P.LED_LINK_END)
    d = math.radians(3.0) * (1 if P.LED_LINK_END == "right" else -1)   # back into the channel
    r_s = math.hypot(xs, ys)
    sw, sd, y_f, y_b, half = led_stem_section()
    z = P.LED_LINK_Z
    return [(xs, ys, z_s),
            ((r_s - 1.5) * math.cos(phi + d), (r_s - 1.5) * math.sin(phi + d), z - 1.5),
            (-17.0, -37.0, z), (-12.0, -29.0, z), (-6.0, -17.0, z), (-3.0, -5.0, z), (-1.0, 1.5, 24.0),
            (0.0, y_f - 0.2 - P.LED_STRIP_T / 2, led_stem_z0())]
