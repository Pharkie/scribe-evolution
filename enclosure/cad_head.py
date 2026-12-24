"""Scribe Evolution enclosure — head."""
from __future__ import annotations

import params as P
import math
from build123d import (
    Box, Cylinder, Plane, Polyline, Pos, Rectangle, RectangleRounded, loft, extrude, fillet, make_face,
)
from cad_arrows import cut_arrows
from cad_cache import fresh_shape
from cad_channel import cradle, lens_rows
from cad_common import HEAD_Z0, STEM_WIRING_NOTE, TILT, named
from cad_joints import groove_floor, socket_cut
from cad_printer import head_box, head_port, prn_z
from cad_stem import led_stem_section


# ---------------------------------------------------------------- the head (stage 13)
# Everything here is in the head frame (untilted); head(), led_path() and
# head_leads() lean it back with TILT.
def head_outer():
    """The original's box with HEAD_R rounds. The body prints front down (stage
    17c, scb-2aw), so the front's edges meet the bed: each is a chamfer
    HEAD_BED_CHAMFER from the bed, tangent to the round, up to where the
    round is that steep (sizes below at R14; stages 13 to 17: 45 degree teardrops on the floor's
    and the top's edges, printed down then)."""
    (cx, cy, cz), (w, d, h) = head_box()
    R = P.HEAD_R
    o = fillet(Box(w, d, h).edges(), R).moved(Pos(cx, cy, cz))
    a = math.radians(P.HEAD_BED_CHAMFER)
    up = R * (1 - math.cos(a))                   # where it touches the round, 2.5 off the bed
    u_b = R * (1 - math.sin(a)) + up / math.tan(a)   # its edge on the bed, 9.6 in from the box's side
    f = Plane(origin=(cx, cy + d / 2, cz), x_dir=(1, 0, 0), z_dir=(0, -1, 0)) * \
        RectangleRounded(w - 2 * u_b, h - 2 * u_b, R - u_b)
    return o + extrude(f, amount=up, taper=-(90.0 - P.HEAD_BED_CHAMFER))


def head_inner():
    (cx, cy, cz), (w, d, h) = head_box()
    t = P.HEAD_WALL
    return fillet(Box(w - 2 * t, d - 2 * t, h - 2 * t).edges(), P.HEAD_R - t).moved(Pos(cx, cy, cz))


def head_seam():
    """The seam (stage 17c, scb-2aw): where the back's rounds meet the back
    face's flat. (half wide, half tall, the back face's y), head frame."""
    (cx, cy, cz), (w, d, h) = head_box()
    return w / 2 - P.HEAD_R, h / 2 - P.HEAD_R, cy - d / 2


def head_inside():
    """The body's inside (stage 17c): head_inner(), but from HEAD_R in from
    the back face to the lid's opening its back rounds, which would be
    ceilings as the body prints front down, close at 45 degrees instead."""
    (cx, cy, cz), (w, d, h) = head_box()
    R, t = P.HEAD_R, P.HEAD_WALL
    hx, hz, y_out = head_seam()
    inner = head_inner()
    keep = inner & Box(w, d, h).moved(Pos(cx, y_out + R + d / 2, cz))
    f = Plane(origin=(cx, y_out + t, cz), x_dir=(1, 0, 0), z_dir=(0, 1, 0)) * Rectangle(2 * hx, 2 * hz)
    return keep + (extrude(f, amount=R - t, taper=-45) & inner)


def head_opening():
    """The lid's opening through the back: the back face's flat, through the
    wall, its edges the rounds' tangent line. Head frame."""
    (cx, cy, cz), _ = head_box()
    hx, hz, y_out = head_seam()
    t = P.HEAD_WALL
    return Box(2 * hx, t + 2, 2 * hz).moved(Pos(cx, y_out + t / 2, cz))


def led_stem_y():
    """The strip's middle in y in the stem: flat on the bore's front wall,
    LEDs to +y (led_handover, stage 15)."""
    sw, sd, y_f, y_b, half = led_stem_section()
    return y_f - 0.2 - P.LED_STRIP_T / 2


def led_y():
    """The strip's middle in y round the head, head frame: the loop plane,
    LED_LOOP_GAP behind the drawing's back face (stages 13 to 22 had it
    10.7 behind the head's middle with the stem 16 back: the same place in
    the head). The strip comes back to it from the stem's front wall in the
    band under the printer (head_strip_local, stage 25b), twists there and
    stays in that plane all round the head."""
    (cx, cy, cz), (w, d, h) = head_box()
    return cy + d / 2 - P.PRN_DRAWING_L - P.LED_LOOP_GAP


def led_prof(i, y0, y1, i1=None):
    """The head's inside in the strip's plane, inset i (rounds and all), from
    y0 to y1: a solid. With i1, its inset goes on to i1 at y1 (a taper)."""
    (cx, cy, cz), (w, d, h) = head_box()
    t = P.HEAD_WALL
    f = Plane(origin=(cx, y0, cz), x_dir=(1, 0, 0), z_dir=(0, 1, 0)) * \
        RectangleRounded(w - 2 * t - 2 * i, h - 2 * t - 2 * i, P.HEAD_R - t - i)
    if i1 is None or abs(i1 - i) < 1e-9:
        return extrude(f, amount=y1 - y0)
    return extrude(f, amount=y1 - y0, taper=math.degrees(math.atan((i1 - i) / (y1 - y0))))


def led_ring(i0, i1, y0, y1):
    """The band between the head's inside, inset i0 and i1, from y0 to y1:
    the section in the plane of the strip's loop, rounds and all."""
    return led_prof(i0, y0, y1) - led_prof(i1, y0 - 1, y1 + 1)


def led_floor_gap():
    """Where the strip is off the floor round the socket: from its end (-x),
    0.5 short of the socket's sleeve (stage 17, Adam: "a full circle of the
    head unit"; until then -16), to where the hairpin's bend comes down onto
    the floor (+x)."""
    return -(P.SPIGOT_R + P.FIT + P.SLEEVE_WALL + 0.5), 16.0


def led_loop_gap():
    """The floor's stretch the head's loop leaves out, x from and to: from its
    end short of the socket to where the hairpin's bend is flat on the floor.
    head_loop() cuts it and rocker_light() sends no rays from it."""
    return led_floor_gap()[0], 2 * P.LED_HAIRPIN_R + P.LED_FLOOR_BEND_R


def led_z_twist():
    """Where the strip starts its twist: 1.0 up the loop plane from where
    its second bend ends (stage 25b; stages 13 to 24: just out of the
    socket's top)."""
    return HEAD_Z0 + P.LED_UNDER_Z + P.LED_BEND_R + 1.0


def led_lip():
    """Flat backing up to the open mouth, with a lead-in at the rear."""
    top = led_y() - P.LED_STRIP_W / 2 - .4
    return P.LED_SKIN[0] + .25, top + .3, top


def loop_skin(rows):
    """Head loop loft in the same edge/depth coordinates as the base."""
    (cx, cy, cz), (w, d, h) = head_box()
    sections = []
    for u, inset in rows:
        y = led_y() + P.LED_STRIP_W / 2 - u
        t = P.HEAD_WALL + inset
        sections.append(Plane(origin=(cx, y, cz), x_dir=(1, 0, 0), z_dir=(0, 1, 0))
                        * RectangleRounded(w - 2*t, h - 2*t, P.HEAD_R - t))
    return loft(sections, ruled=True)


def head_loop():
    """Measured lens envelope round the head, stopping at the floor bend."""
    yc = led_y()
    half = P.LED_STRIP_W / 2
    loop = loop_skin([(h, .05 + d) for h, d in lens_rows()])
    loop -= led_prof(.05 + P.LED_STRIP_T, yc - half - 1, yc + half + 1)
    g0, x = led_loop_gap()
    return loop - Box(x - g0, 30, 30).moved(Pos((x + g0) / 2, yc, HEAD_Z0 + 15))


def head_channel():
    """F opens to the rear. The front rib prints first, front face down.
    Keep the guide and floor bend clear of the rounded seat.
    """
    yc = led_y()
    half = P.LED_STRIP_W / 2 + P.LED_CHANNEL_FIT / 2
    rt, rh = P.LED_RIB
    s0, st = P.LED_SKIN
    y_f = yc + half                                   # the pocket's floor, the rib's back face
    rib = led_ring(-0.5, rh, y_f, y_f + rt)
    gus = led_prof(-0.5, y_f + rt, y_f + rt + rh) - led_prof(rh, y_f + rt, y_f + rt + rh + 0.5, -0.5)
    ti, ty, top = led_lip()
    skin = led_ring(s0, s0 + st, ty, y_f + .01)
    skin += led_prof(ti, top, ty, s0) - led_prof(s0 + st, top - .5, ty + .5)
    # Keep the loop tangent to the floor bend, .05 from the wall. Offset
    # the radius for lateral play without pinching the strip at the rib.
    edge = P.LED_CHANNEL_FIT / 2
    rows = [(h - edge, d * .65) for h, d in cradle(edge, 5)]
    toe = led_ring(-.25, 2, yc, y_f + .01) - loop_skin([(-edge - .1, 2)] + rows + [(half + .1, 0)])
    g0, g1 = led_floor_gap()
    x_leg = 2 * P.LED_HAIRPIN_R
    ch = rib + gus
    ch -= Box(g1 - g0, 40, 20).moved(Pos((g0 + g1) / 2, yc, HEAD_Z0 + 10))
    # no skin where the strip bends up off the floor to the hairpin
    x1 = x_leg + P.LED_FLOOR_BEND_R + 0.5
    sk = skin + toe
    sk -= Box(x1 - g0, 40, 20).moved(Pos((g0 + x1) / 2, yc, HEAD_Z0 + 10))
    return ch + sk


def below(z):
    return Box(400, 400, 200).moved(Pos(0, 0, z - 100))


def above(z):
    return Box(400, 400, 200).moved(Pos(0, 0, z + 100))


def socket_side_cut(z0, length, back=90.0):
    """The head's socket (stage 17c): socket_cut, for a body that prints on
    its side, -y up. Its bore and groove each get a roof (flat at their own
    radius, 35 degree ears, Bambu's limit 31) except over the last 1.0 below
    the groove's floor, where the round bore is the ledge the top hook
    catches on (the hook sits 13 degrees off the top, x 1.5 to 3.5). The
    key's slot is at +x, its faces flat: 1.8 deep, a bridge. Head frame."""
    r = P.SPIGOT_R + P.FIT
    top = z0 + length
    g_lo = top - 2.8 - 0.1
    r_g = r + P.SNAP_HOOK + 0.2
    c = socket_cut(z0, length, back)

    def roof(rr, za, zb):
        a = math.radians(35.0)
        tx, ty = rr * math.sin(a), rr * math.cos(a)  # where the 35 degree ears touch the round
        fx = tx - (rr - ty) / math.tan(a)            # the flat's half width at rr
        pts = [(-tx, -ty), (-fx, -rr), (fx, -rr), (tx, -ty)]
        f = Plane.XY.offset(za) * make_face(Polyline(*pts, close=True))
        return extrude(f, amount=zb - za)
    c += roof(r, z0 - 0.01, g_lo - 1.0)
    c += roof(r_g, groove_floor(top, r_g, back), g_lo + 1.8)    # stage 21: from the cone floor's top edge
    return c


def socket_rim():
    """Stage 22 (scb-21j): the head socket's 45 degree roof (socket_cut)
    came out through the sleeve's flat top (sleeve_solid) in a knife edge,
    under two lines for its last 0.8 (0.60 at its thinnest, the thin-wall
    scan). This round hole, SOCKET_RIM wider than where the roof comes out,
    cuts it back to a square edge SOCKET_RIM thick. Head frame."""
    r = P.SPIGOT_R + P.FIT
    z_c = HEAD_Z0 + P.STEM_SPIGOT_L + 0.5          # where the roof starts, r out
    z1 = HEAD_Z0 + P.STEM_SPIGOT_L + P.SLEEVE_OVER  # the sleeve's top
    rho = r - (z1 - z_c) + P.SOCKET_RIM
    z_lo = z_c + (r - rho) - 0.01
    return Cylinder(rho, z1 + 1 - z_lo).moved(Pos(0, 0, (z1 + 1 + z_lo) / 2))


def sleeve_solid():
    """The socket's sleeve inside the head, and what holds it as the body
    prints on its front (stage 17c): a round boss sticking out of a wall, so
    under it (+y, down as it prints) a block no wider than the sleeve, its
    underside 45 degrees from the sleeve's bottom at its end to the floor
    (y 26 there). Head frame, before the bore is cut."""
    r = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    L = P.STEM_SPIGOT_L + P.SLEEVE_OVER
    z1 = HEAD_Z0 + L
    sl = Cylinder(r, L).moved(Pos(0, 0, HEAD_Z0 + L / 2))
    R = 40.0
    prof = [(0, 0, z1), (0, r, z1), (0, r + R, z1 - R), (0, 0, z1 - R)]
    return sl + extrude(make_face(Polyline(*prof, close=True)), amount=r, both=True, dir=(1, 0, 0))


def hairpin_guide():
    """The hairpin's guide (stage 20, scb-dp1): a slot for the leg it comes
    down to the floor on, in a wedge on the floor, open behind (-y) and
    closed in front, LED_CHANNEL_FIT / 2 round the strip. Pushed forward
    into the slot, the leg stands where it was bent and cannot fall over
    sideways or forward. The body prints front down (-y up), so the wedge
    rises from the floor 45 degrees towards the back: its top runs y + z =
    k, LED_GUIDE_CLEAR from the drawing's back bottom edge, up to its back
    face LED_GUIDE_BACK behind the strip's back edge. The outer fin is
    LED_GUIDE_T, and stops above the floor bend, which passes under it; the
    inner one runs into the socket's sleeve. Head frame. Returns (the
    guide, k, the slot's front stop y)."""
    (cx, cy, cz), (w, d, h) = head_box()
    yc = led_y()
    W, T = P.LED_STRIP_W, P.LED_STRIP_T
    g = P.LED_CHANNEL_FIT / 2
    x_leg = 2 * P.LED_HAIRPIN_R
    x0 = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL - 0.5                 # into the sleeve
    x1 = x_leg + T / 2 + g + P.LED_GUIDE_T
    z0 = HEAD_Z0 + P.HEAD_WALL - 0.5                               # into the floor
    y_b = yc - W / 2 - P.LED_GUIDE_BACK
    y_pr = cy + d / 2 - P.PRN_DRAWING_L                            # the drawing's back face
    z_pr = prn_z() - P.PRN_DRAWING_WH[1] / 2                            # ...and its bottom
    k = y_pr + z_pr - P.LED_GUIDE_CLEAR * math.sqrt(2)
    prof = [(0, y_b, z0), (0, y_b, k - y_b), (0, k - z0, z0)]
    wedge = extrude(make_face(Polyline(*prof, close=True)), amount=x1 - x0, dir=(1, 0, 0)).moved(Pos(x0, 0, 0))
    y_s = yc + W / 2 + g
    z_t = k - y_b + 1                                              # over the wedge's top, at its back face
    slot = Box(T + 2 * g, y_s - y_b + 1, z_t - z0 + 1).moved(Pos(x_leg, (y_s + y_b - 1) / 2, (z_t + z0 - 1) / 2))
    z_bend = HEAD_Z0 + P.HEAD_WALL + 0.05 + T / 2 + P.LED_FLOOR_BEND_R   # where the leg meets the bend
    xo = x_leg + T / 2 + g
    under = Box(x1 + 1 - xo, y_s - y_b + 1, z_bend + g - z0 + 1).moved(
        Pos((xo + x1 + 1) / 2, (y_s + y_b - 1) / 2, (z_bend + g + z0 - 1) / 2))
    return wedge - slot - under, k, y_s


@fresh_shape
def head_local(guide=True, rim=True):
    """The head body and its lid, head frame (stage 17c, scb-2aw). guide:
    with the hairpin's guide (stage 20; the joint 2 test piece leaves it
    out, so Test prints 9's file stays as printed). Stage 22 (scb-s0v): the
    rocker's pod under the floor, its opening and clip room. rim: the
    socket's top cut back to a square edge (stage 22, scb-21j; the joint 2
    test piece leaves it out, so Test prints 10's file stays as it is)."""
    from cad_head_lid import head_lid_local, pry_notch, snap_ribs
    from cad_rocker import head_rocker_cuts, rocker_pod
    (cx, cy, cz), (w, d, h) = head_box()
    body = head_outer() + rocker_pod() - head_inside() - head_opening()
    front = cy + d / 2
    pw, ph, pz = head_port()
    body -= Box(pw, 20, ph).moved(Pos(0, front, pz))              # the printer's port
    body -= pry_notch()
    # the socket's sleeve and what holds it as the body prints on its front
    body += sleeve_solid() & head_inner()
    # the LED strip's F seat, and the four ribs the lid's hooks click behind
    body += head_channel() & head_inner()
    body += snap_ribs()
    if guide:
        body += hairpin_guide()[0]
    body -= socket_side_cut(HEAD_Z0, P.STEM_SPIGOT_L, P.STEM_RELEASE[1])
    if rim:
        body -= socket_rim()
    body -= bracket_seats()
    body -= head_rocker_cuts()
    body = cut_arrows(body, "head", "head")    # stage 23 (scb-6cl): A's and G's
    return body, head_lid_local()


def bracket_seats():
    """Where each bracket's wide end lies on the front wall's back face, its
    outer 1.2 is past the face's flat, over the inside's round, which comes
    0.07 into it (stage 17 cut this with the cradles, stage 17c dropped
    them): let in there flat, FIT round the end, 0.5 deep. It opens
    upwards as the body prints front down. Head frame."""
    (cx, cy, cz), (w, d, h) = head_box()
    bw = P.PRN_DRAWING_WH[0]
    t, h0, _, _ = P.PRN_BRACKET
    y_f = cy + d / 2 - P.HEAD_WALL
    x0, x1 = bw / 2, bw / 2 + t + P.FIT
    s = Box(x1 - x0, 0.5, h0 + 2 * P.FIT).moved(Pos((x0 + x1) / 2, y_f - 0.25, prn_z()))
    return s + s.mirror(Plane.YZ)


# How the head goes together (stage 17c, scb-2aw): the printer goes in from the
# front, everything else from behind with the lid off. head_checks() checks each step.
# Stage 22 (scb-s0v): the rocker goes in from below, and its plug behind the printer.
HEAD_ASSEMBLY = [
    "The rocker: solder a 2-pin XH header on two wires {rocker_wires} mm long to its tabs, heat-shrink over each; feed the "
    "header and wires up through the opening in the pod under the head's floor, behind the socket, "
    "and leave the rocker hanging below the pod on its wires: it is clipped in only after the strip is pressed "
    "in, since its body would block the tool beside the lower-left lid rib.",
    "Cut the stem's leads first, each from the board plug's crimp to its far end, counting the "
    "{slack} mm of slack past the printer's plug and the {service} mm for the lid to come down: J8's five wires "
    "{J8} mm, J9's two {J9} mm, J2's two {J2} mm (they stop at the rocker's plug, no slack), and the LED link "
    "{link} mm (the stem's lift into the switch plate's foot included).",
    "Disconnect USB and DC. Seat the base ring and feed the head end of the linked strip up through "
    "the centre of C1. Leave only the flexible link in the hole. Feed the board plugs down from above, "
    "one at a time, J8 first, then J9, then the small J2 plug. Leave the switch in the head. "
    "Stop if a plug binds. Lower B1 on its service slack, connect the keys, J7 and J2, and park the "
    "insulated printer plugs for commissioning. Refit B1 and C1 at their matching arrows.",
    STEM_WIRING_NOTE + " Leave the plugs beyond the ends. Keep the foot close to the base so the link "
    "stays slack. Lower the strip into the open tray in H1 with lenses towards "
    "the shell and the flat back towards H2. Click H1 onto H2 along the seam (four clicks a side). "
    "Check for pinched wires, then push the stem into the base "
    "until it clicks, then the head onto the stem's spigot until it clicks (a firm pull takes it off again), "
    "the strip and wires coming up through the socket into the head's open back.",
    "From behind: twist the strip at the riser and over in a hairpin, down onto the floor; push the "
    "hairpin's leg forward into its slot in the guide on the floor, between the two fins and against the "
    "slot's end, the bend under the outer fin; then lower the strip into the open seat, "
    "lens towards the shell, pressing it in all round with a thin flat plastic tool about 3 mm across, such "
    "as a spudger (a finger or a pencil's end is too fat past the back's 45 degree closing).",
    "Bring J2 up between the sleeve and switch. With the back open, connect it to the switch "
    "harness and lay the mated pair across the rear cavity behind the hairpin's guide. Loop the "
    "switch wires up and back over the pair, then down to the tabs. Keep the lid arms and screw paths clear. Then pull the rocker up by its wires and push it in from "
    "below, body first, its long side across, until its clips snap over the panel.",
    "Keep both printer leads disconnected pending docs/a4l-commissioning.md. Identify power and data "
    "on the actual printer label. Insulate and park both ends clear of the brackets.",
    "The printer comes with both brackets attached. Loosen the screws and slide the brackets off "
    "towards the rear before inserting the printer. Keep each screw with its bracket.",
    "With the paper slot at the top and the feed button at the upper right, slide the printer in "
    "back first, keeping the leads clear, until the bezel rests on the head's front face.",
    "From behind, through the open back: slide each clear bracket and its screw back along "
    "the printer's side groove. Use a PH1 with at least 60 mm of shaft to turn each screw. Its tip pushes the "
    "bracket forward onto the front wall's back face, clamping the wall against the bezel.",
    "Set the lid in its opening and press it home, top edge then bottom: each of its four hooks clicks "
    "behind its rib. Nothing is fixed to the lid and no wire runs to it.",
    "To take the lid off: a coin or a fingernail in the notch under its bottom edge, lever it out, then "
    "pull the top edge; it comes away free. To take the printer out: undo both side screws and slide the "
    "brackets off backwards and slide the printer out. Reach the rocker plug through the open back, "
    "behind the printer position and above the lower right lid rib.",
]


def head():
    body, lid = head_local()
    return [named(body.moved(TILT), "Head body", "white"), named(lid.moved(TILT), "Head lid (snaps on)", "white")]
