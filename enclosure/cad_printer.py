"""Scribe Evolution enclosure — printer."""
from __future__ import annotations

import params as P
from build123d import (
    Axis, Box, Color, Cylinder, Plane, Polyline, Pos, RectangleRounded, Rot, extrude, fillet, make_face,
)
from cad_common import HEAD_Z0, TILT, named


def head_box():
    """The head's centre and size before it is tilted (TILT): its floor on
    the stem's top plane, HEAD_FWD in front of the axis (stage 13)."""
    w, d, h = P.HEAD_BOX
    return (0.0, P.HEAD_FWD, HEAD_Z0 + h / 2), (w, d, h)


def prn_z():
    """The printer's middle, z: HEAD_PRN_UP over the head's middle (scb-o7h4).
    Head frame."""
    return head_box()[0][2] + P.HEAD_PRN_UP


def head_port():
    """The printer's port, wide and tall, and its middle z, in the head frame
    (stage 13: the body as the drawing has it, PRN_PORT_FIT round it)."""
    bw, bh = P.PRN_DRAWING_WH
    return bw + 2 * P.PRN_PORT_FIT, bh + 2 * P.PRN_PORT_FIT, prn_z()


def screw_axes():
    """Each side's screw axis, head frame: [(x, z)] from -x, and the panel's
    back face (y), where each bracket's wide end presses (stage 17, scb-c8g)."""
    (cx, cy, cz), (w, d, h) = head_box()
    x, cz = P.PRN_BODY_WH[0] / 2 - P.PRN_SCREW_IN, prn_z()
    return [(-x, cz), (x, cz)], cy + d / 2 - P.HEAD_WALL


def bracket(s_, y_front):
    """One side's clear wedge bracket (s_ -1 or 1), its wide end at y_front:
    the trapezoid lying on the body's side, the U cut into its wide end, and
    the block at its narrow end, in the groove round the screw. Head frame."""
    cz = prn_z()
    bw = P.PRN_BODY_WH[0]
    t, h0, h1, L = P.PRN_BRACKET
    uh, ud = P.PRN_BRACKET_U
    pts = [(bw / 2, y_front, cz - h0 / 2), (bw / 2, y_front, cz + h0 / 2),
           (bw / 2, y_front - L, cz + h1 / 2), (bw / 2, y_front - L, cz - h1 / 2)]
    wedge = extrude(make_face(Polyline(*pts, close=True)), amount=t, dir=(1, 0, 0))
    u = Cylinder(uh / 2, 3 * t).moved(Rot(0, 90, 0)).moved(Pos(bw / 2 + t / 2, y_front - ud + uh / 2, cz))
    u += Box(3 * t, ud - uh / 2 + 1.0, uh).moved(Pos(bw / 2 + t / 2, y_front - (ud - uh / 2) / 2 + 0.5, cz))
    bh_, bi, bl = P.PRN_BRACKET_BLOCK
    # the block: the groove's round section FIT smaller, bh_ tall, from bi inside the side face,
    # its round centred on the side face (the groove itself may be deeper than the block)
    gw = P.PRN_GROOVE[0]
    y0 = y_front - L
    block = Cylinder(gw / 2 - P.FIT, bl).moved(Rot(90, 0, 0)).moved(Pos(bw / 2, y0 + bl / 2, cz))
    block &= Box(bi + t, bl + 1, bh_).moved(Pos(bw / 2 - bi + (bi + t) / 2, y0 + bl / 2, cz))
    # the screw's tip goes into it from behind
    xs = bw / 2 - P.PRN_SCREW_IN
    hole = Cylinder(P.PRN_SCREW[0] / 2 + 0.1, 2 * P.PRN_SCREW_TIP).moved(Rot(90, 0, 0)).moved(Pos(xs, y0, cz))
    s = (wedge - u) + block - hole
    return s if s_ > 0 else s.mirror(Plane.YZ)


def printer_parts(bracket_back=0.0):
    """The CSN-A4L as it really mounts (stage 17, scb-c8g), seated: the
    bezel's back on the head's front face. Head frame, untilted.
    The bezel with rounded corners, the tear bar's slot along its top, the
    door's finger notch at its bottom and the round feed button at its top
    right (seen from the front); the body, with a round-bottomed groove down
    the middle of each side from behind the boss at its front to its back,
    and the groove's round notch through the back cover; in each groove an
    small screw, its head at the back, and a clear wedge bracket on it, its
    wide end on the panel's back face (bracket_back: that far back along the
    screw, loosened); the routing volumes for the two seated plugs and their
    straight wire exits. Stage 13 had boxes and guessed spring clips."""
    (cx, cy, cz), (w, d, h) = head_box()
    front, cz = cy + d / 2, prn_z()
    bw, bh = P.PRN_BODY_WH
    L = P.PRN_BODY_L
    zw, zh = P.PRN_BODY[0], P.PRN_BODY[1]
    bt = P.PRN_BEZEL_T
    y_back = front - L
    body = Box(bw, L, bh).moved(Pos(0, front - L / 2, cz))
    bezel = extrude(Plane.XZ.offset(-front) * Pos(0, cz) * RectangleRounded(zw, zh, P.PRN_BEZEL_R), amount=-bt)
    bezel = fillet(bezel.edges().group_by(Axis.Y)[-1], P.PRN_BEZEL_EDGE)
    dw, dh, dt = P.PRN_DOOR
    nw, nh = P.PRN_DOOR_NOTCH
    tw, tz = P.PRN_TEAR
    bezel -= Box(nw, 1.0, nh).moved(Pos(0, front + bt, cz - dh / 2 + nh / 2 + 2.0))   # the door's finger notch
    slot = Pos(0, front + bt, cz + zh / 2 - tz)
    bezel -= Box(tw, 1.6, 1.2).moved(slot)
    outlet = Box(tw, 0.1, 1.2).moved(Pos(0, -0.75, 0) * slot)  # dark back of the slot
    door = Box(dw, dt, dh).moved(Pos(0, front + bt - dt / 2, cz))
    bd, bx, bz = P.PRN_BUTTON
    button = Cylinder(bd / 2, 1.0).moved(Rot(90, 0, 0)).moved(Pos(-bx, front + bt + 0.5, cz + bz))
    gw, gd = P.PRN_GROOVE
    sd, hd, hh = P.PRN_SCREW
    (xl, _), (xr, _) = screw_axes()[0]
    y_g = front - P.PRN_BOSS[1]
    screws = None
    for x in (xl, xr):
        sx = 1 if x > 0 else -1
        xc = sx * (bw / 2 - gd + gw / 2)
        g = Cylinder(gw / 2, y_g - y_back + 1).moved(Rot(90, 0, 0)).moved(Pos(xc, (y_g + y_back - 1) / 2, cz))
        g += Box(gw, y_g - y_back + 1, gw).moved(Pos(xc + sx * gw / 2, (y_g + y_back - 1) / 2, cz))
        # the back cover's round notch, round the screw's head
        g += Cylinder(hd / 2 + 0.5, L - P.PRN_SEAM_L + 1).moved(Rot(90, 0, 0)).moved(
            Pos(x, y_back + (L - P.PRN_SEAM_L - 1) / 2, cz))
        body -= g
        # the shaft forward along the groove, its tip PRN_SCREW_TIP into the bracket's block;
        # wound back (bracket_back) the whole screw comes back with the bracket
        y_h = y_back + P.PRN_SCREW_HEAD_Y
        sh_l = (front - P.HEAD_WALL - P.PRN_BRACKET[3] + P.PRN_SCREW_TIP) - (y_h + hh)
        y_h -= bracket_back
        sc = Cylinder(hd / 2, hh).moved(Rot(90, 0, 0)).moved(Pos(x, y_h + hh / 2, cz))
        sc += Cylinder(sd / 2, sh_l).moved(Rot(90, 0, 0)).moved(Pos(x, y_h + hh + sh_l / 2, cz))
        screws = sc if screws is None else screws + sc
    _, y_f = screw_axes()
    brackets = bracket(-1, y_f - bracket_back) + bracket(1, y_f - bracket_back)
    plugs = None
    for px, pz, pw, ph in (P.PRN_POWER, P.PRN_SERIAL):
        p = Box(pw, P.PRN_PLUG_OUT, ph).moved(Pos(px, y_back - P.PRN_PLUG_OUT / 2, cz + pz))
        plugs = p if plugs is None else plugs + p
    ux, uz, uw, uh = P.PRN_USB
    body -= Box(uw, 2.0, uh).moved(Pos(ux, y_back, cz + uz))
    return {"body": body, "bezel": bezel, "door": door, "button": button, "screws": screws,
            "brackets": brackets, "plugs": plugs, "outlet": outlet}


PRINTER_KEYS = ("body", "bezel", "button", "screws", "brackets", "plugs")


def printer_solid(pr=None):
    """The whole printer as one solid (its door is in the bezel)."""
    pr = pr or printer_parts()
    s = None
    for k in PRINTER_KEYS:
        s = pr[k] if s is None else s + pr[k]
    return s


def ref_printer():
    """The printer for the viewer, each part named (its own group)."""
    p = printer_parts()
    feed = p["button"].moved(TILT)
    feed.label = "Printer feed button"
    feed.color = Color(*P.PRN_FEED_COLOUR)
    kids = [named(p["body"].moved(TILT), "Printer body (CSN-A4L)", "white"),
            named(p["bezel"].moved(TILT), "Printer bezel and door", "white"),
            feed,
            named(p["screws"].moved(TILT), "Printer mounting screws (2)", "screw"),
            named(p["brackets"].moved(TILT), "Printer brackets (2, clear)", "bracket"),
            named(p["plugs"].moved(TILT), "Printer leads' plugs and wire clearance", "printer"),
            named(p["outlet"].moved(TILT), "Printer paper slot", "comp")]
    return kids


def screwdriver_paths(r=None):
    """Each printer screw's screwdriver: a shaft r round (SCREWDRIVER_CHECK
    across unless given) on the screw's axis, from 60 behind the head's back
    face to the screw's head; and the screw's own way in, its head's round
    from outside to where it sits. Stage 17c: in through the open back, the
    lid off. [(driver, screw's way)], head frame."""
    (cx, cy, cz), (w, d, h) = head_box()
    y_out = cy - d / 2
    r = P.SCREWDRIVER_CHECK / 2 if r is None else r
    y_h = cy + d / 2 - P.PRN_BODY_L + P.PRN_SCREW_HEAD_Y
    hd = P.PRN_SCREW[1]
    out = []
    for x, z in screw_axes()[0]:
        drv = Cylinder(r, y_h - (y_out - 60)).moved(Rot(90, 0, 0)).moved(Pos(x, (y_h + y_out - 60) / 2, z))
        way = Cylinder(hd / 2, y_h - (y_out - 1)).moved(Rot(90, 0, 0)).moved(Pos(x, (y_h + y_out - 1) / 2, z))
        out.append((drv, way))
    return out


def screwdriver_look(k):
    """The screwdriver for the pictures: a PH1's shaft SCREWDRIVER[1] long
    from printer screw k's head, its handle behind (stage 17c: through the
    open back, the lid off). Head frame."""
    (cx, cy, cz), (w, d, h) = head_box()
    y_h = cy + d / 2 - P.PRN_BODY_L + P.PRN_SCREW_HEAD_Y
    x, z = screw_axes()[0][k]
    sd, sl = P.SCREWDRIVER
    shaft = Cylinder(sd / 2, sl).moved(Rot(90, 0, 0)).moved(Pos(x, y_h - sl / 2, z))
    handle = Cylinder(14.0, 90.0).moved(Rot(90, 0, 0)).moved(Pos(x, y_h - sl - 45.0, z))
    return shaft + handle
