"""Scribe Evolution enclosure — wiring."""
from __future__ import annotations

import params as P
import math
from build123d import Box, Circle, Cylinder, FilletPolyline, Location, Plane, Pos, Vector, sweep
from cad_common import BOARD_TOP, HEAD_Z0, KEY_PLUG, PLATE_TOP, TILT, cap_frame, named
from cad_joints import bundle_d
from cad_pcb import pcb_box
from cad_printer import head_box, prn_z
from cad_stem import led_link_points, mitred


# The board's plugs (stage 18, scb-da8): which header takes what, its housing's
# kind and how many leads. J1 (USB-C), J10-J13 take no lead inside.
PLUGS = {"J2": ("XH", 2, "the rocker (in the head, up the bore)"),
         **{ref: ("XH", 2, f"key {number}'s switch") for number, ref in enumerate(KEY_PLUG, 1)},
         "J7": ("XH", 3, "the base ring's right end (5 V, GND, data)"),
         "J8": ("PH", 5, "the printer's data, up the bore"), "J9": ("XH", 2, "the printer's power, up the bore")}


def mated_plugs():
    """Each header's plug, mated (stage 18, scb-da8): over the header's own
    outline, from its top to XH_MATED_H (PH_MATED_H for J8) over the board,
    the datasheets' heights. {ref: (solid, top z)}."""
    out = {}
    for ref, (kind, n, _) in PLUGS.items():
        x0, y0, _, x1, y1, z1 = pcb_box(ref)
        top = BOARD_TOP + (P.XH_MATED_H if kind == "XH" else P.PH_MATED_H)
        out[ref] = (Box(x1 - x0, y1 - y0, top - z1).moved(Pos((x0 + x1) / 2, (y0 + y1) / 2, (z1 + top) / 2)), top)
    return out


# The leads' routes in the base (stage 18, scb-da8), [decision]: found on a
# 0.15 grid by enclosure/out/e18/route.py (each plug's leads straight up out
# of its top, over it under the plate (18.4; J8's 18.24), then down to where
# there is room: MID (15.85) over the board's tall capacitors, LOW (12.4)
# between the plugs' rows and under the switches, 14.0 under a switch to its
# pins, 14.85 for key 3's, over the link), each route an obstacle for the
# next; checked here on the real solids (lead_checks). World (x, y, z).
# {name: (leads, [points])}; a key's route ends between its switch's pins.
# J8's five leave its PH-5 plug as two groups, pins 1-2 and 3-5 ("J8:1-2"):
# as one round bundle (2.8) they would not pass over an XH plug (3.16 room).
LEAD_ROUTES = {
    "link": (3, [(-15.41, -42.25, 13), (-15.41, -42.25, 15.4), (-15.41, -41.85, 17.15), (-16.6, -37, 17), (-16.6, -37, 12.4),
                 (-15.7, -15.1, 12.4), (-19.45, -12.7, 12.4), (-23.2, -12.4, 12.4), (-25.6, -8.2, 12.4),
                 (-23.5, -3.85, 12.4), (-15.4, 2.15, 12.4), (-1, 2.6, 12.4), (-1, 2.6, 22.32), (0, 5.28, 42.97)]),
    "J9": (2, [(15.5, -11.18, 16.66), (15.5, -11.18, 18.4), (20.75, -11.2, 18.4), (20.8, -11.18, 15.85),
               (18.95, 1.1, 15.85), (4.4, 2.6, 15.85), (4.4, 2.6, 22.32)]),
    "J8:1-2": (2, [(1.55, -10.38, 14.86), (1.55, -10.38, 18.24), (-0.85, -3.4, 18.24), (-0.9, -3.4, 22.32)]),
    "J8:3-5": (3, [(6.55, -10.38, 14.86), (6.55, -10.38, 18.24), (2.6, -4.6, 18.24), (2.6, -4.6, 22.32)]),
    "J7": (3, [(-7.7, -11.03, 16.66), (-7.7, -11.03, 18.3), (-7.75, -15.4, 18.3), (-7.7, -15.4, 12.4),
               (12.05, -31.45, 12.4), (12.05, -40, 12.4), (12.05, -43.7, 13), (12.4, -44.1, 13),
               (13.8, -44.33, 13)]),
    "J4": (2, [(-3.4, -2.8, 16.66), (-3.4, -2.8, 18.4), (-3.4, -6.85, 18.4), (-3.4, -6.9, 15.85), (-13, -7, 15.85),
               (-13.3, -7.15, 15.85), (-13.45, -7.3, 15.85), (-14.35, -8.95, 15.85), (-14.5, -20.05, 15.85),
               (-14.5, -20.05, 14.85), (-28.3, -26.5, 14.85), (-30.25, -24.4, 14.85), (-30.55, -22.15, 14.85)]),
    # stage 25c (Adam 13 Dec, scb-4zi): J2's leads come up at the bore's RIGHT, in the rocker's lane (the head's
    # lanes are 25b's), so they no longer cross the printer's: along behind J8's plugs, up the right of J5's
    # corner (the leads there are 18.4 over the board, J5's run along y -7 only 15.85) and in to x 6.1
    "J2": (2, [(-4.2, -27.25, 16.66), (-4.2, -27.25, 18.4), (9.8, -14, 18.4), (9.8, -3, 18.4), (6.1, 0.2, 18.4),
               (6.1, 0.2, 22.32)]),
    "J5": (2, [(5.2, -2.8, 16.66), (5.2, -2.8, 18.4), (7.4, -7, 18.4), (7.4, -7, 15.85), (17, -7, 15.85),
               (17, -7, 18.4), (23.45, -8.95, 18.4), (23.5, -9, 14), (26.6, -19.3, 14), (26.45, -29.65, 14),
               (22.55, -30.7, 14), (22.25, -30.55, 14)]),
    "J3": (2, [(-12, -2.8, 16.66), (-12, -2.8, 18.4), (-11.95, 11, 18.4), (-12, 11, 15.85), (-16, 15.95, 15.85),
               (-16, 16, 14), (-16.45, 30.05, 14), (-18.55, 30.95, 14), (-21.7, 30.95, 14), (-22.15, 30.65, 14)]),
    "J6": (2, [(13.8, -2.8, 16.66), (13.8, -2.8, 18.4), (13.85, 11, 18.4), (13.8, 11, 15.85),
               (15.95, 15.95, 15.85), (16, 16, 14), (30.05, 16.4, 14), (31.25, 19.25, 14), (31.1, 19.85, 14),
               (30.65, 22.25, 14)]),
}
LEAD_SERVICE = 40.0     # [decision] each lead that long again, so the lid comes down 40 to unplug it


def key_pins(k):
    """Key k's switch's two pins: where a lead is soldered, on the pin's
    side, WIRE_OD / 2 off it, 0.6 over its tip. World (x, y, z)."""
    out = []
    z = PLATE_TOP - P.BK_BELOW - P.BK_PIN_L + 0.6
    for x, y in P.BK_PINS:
        p = (cap_frame(k) * Pos(x, P.SW_R + y, z)).position
        out.append((p.X, p.Y, p.Z))
    return out


def base_lead_paths():
    """Every lead group's path in the base (stage 18; the head's printer
    leads are lead_paths()): {name: (plug, leads, [polyline,
    ...], [length of each lead])}. A key's pair splits between its pins, each
    lead to its own pin's side."""
    from cad_checks import tube_length
    out = {}
    for name, (n, pts) in LEAD_ROUTES.items():
        ref = name.split(":")[0]                # "J8:1-2": a plug's leads in groups
        ref = ref if ref in PLUGS else None
        L = tube_length(pts)
        lines = [pts]
        lens = [L] * n
        if ref in KEY_PLUG:
            k = KEY_PLUG.index(ref)
            m = pts[-1]
            lens = []
            for px, py, pz in key_pins(k):
                d = math.hypot(px - m[0], py - m[1])
                f = (d - P.BK_PIN_D / 2 - P.WIRE_OD / 2) / d
                end = (m[0] + f * (px - m[0]), m[1] + f * (py - m[1]), pz)
                lines.append([m, end])
                lens.append(L + math.dist(m, end))
        out[name] = (ref, n, lines, lens)
    return out


def lead_solids():
    """[(label, plug, solid)]: each group's route as its round bundle, a
    key's two ends as single leads."""
    out = []
    for name, (ref, n, lines, _) in base_lead_paths().items():
        sol = tube(lines[0], P.LED_LINK_D if name == "link" else bundle_d(n))
        for ln in lines[1:]:
            sol += tube(ln, P.WIRE_OD)
        what = "LED link wires (base strip's end to the stem strip)" if name == "link" else \
            f"Leads {ref} ({n}{'' if n == PLUGS[ref][1] else ' of ' + str(PLUGS[ref][1]) + ', pins ' + name.split(':')[1]}, " \
            f"to {PLUGS[ref][2]})"
        out.append((what, ref, sol))
    return out


def rocker_leads_points():
    """The rocker's two leads in the base (stage 18, scb-d5u): from J2's plug,
    up out of its top, under the plate to the bore's back, and up it. World."""
    if "J2" in LEAD_ROUTES:
        return LEAD_ROUTES["J2"][1]
    x0, y0, _, x1, y1, z1 = pcb_box("J2")
    xc, yc = (x0 + x1) / 2, (y0 + y1) / 2
    return [(xc, yc, z1 + 1.0), (xc, yc, P.LED_LINK_Z - 0.4), (1.0, -16.0, P.LED_LINK_Z - 0.4),
            (2.5, -4.0, P.LED_LINK_Z), (2.5, -4.0, PLATE_TOP + 2.0)]


def rocker_leads():
    return tube(rocker_leads_points(), bundle_d(P.ROCKER_LEADS))


def bore_wire_centres():
    """Nine conductor axes in the straight and mitred bore sections."""
    dx, dy = LEAD_AT["data"]
    data = [(dx + 1.0 * math.cos(math.radians(90 + 72 * k)), dy + 1.0 * math.sin(math.radians(90 + 72 * k)))
            for k in range(5)]
    power = [(LEAD_AT["power"][0], LEAD_AT["power"][1] + o) for o in (0.6, -0.6)]
    rocker = [(LEAD_AT["rocker"][0], LEAD_AT["rocker"][1] + o) for o in (0.6, -0.6)]
    return data, power, rocker


def bore_leads():
    """The leads at rest up the stem's bore (stage 18; stage 25b: in the back
    half beside the seam's ribs), each WIRE_OD round, from the switch plate's hole
    to just over the tilt plane, where the head's leads take them (lead_paths,
    from LEAD_AT), bent as the bore is: J8's five at the bore's back left,
    J9's two at the back right and the rocker's two (J2) beside them, the
    strip's housing on its front wall. [(label, solid)]."""
    d = P.WIRE_OD
    s = d + 0.05
    # stage 18 (scb-da8): they come up through the plate (J8's and J2's over
    # J4's and J5's plugs, J9's in front of them) and draw to these by
    # BORE_REST_Z, behind the strip's foot, and so up to the tilt plane
    data, power, rocker = bore_wire_centres()
    z0 = BORE_REST_Z
    z_end = HEAD_Z0 + 2.0

    def wires(xys, groups, to):
        out = None
        for x, y in xys:
            w = mitred(Cylinder(d / 2, 300).moved(Pos(x, y, z0 + 150)), z0, z_end)
            out = w if out is None else out + w
        for name, (n, pts) in LEAD_ROUTES.items():
            if name.split(":")[0] in groups:
                # (stage 25c: J2's come up the bore's right and rise straight to z 33 before they lean into
                # their lane, so they pass the power's leads, which lean in from the front, 2.5 clear)
                via = [(pts[-1][0], pts[-1][1], 33.0)] if name == "J2" else []
                out += tube([pts[-1]] + via + [(to[0], to[1], z0 + 0.5)], bundle_d(n))
        return out
    return [("Printer leads up the bore (J8's 5 at the left, J9's 2 at the right)",
             wires(data, ("J8",), LEAD_AT["data"]) + wires(power, ("J9",), LEAD_AT["power"])),
            ("Rocker leads up the bore (J2's 2)", wires(rocker, ("J2",), LEAD_AT["rocker"]))]


BORE_REST_Z = 40.0   # [decision, stage 18] the leads are at the bore's back by here, under the strip's foot


def tube(pts, d):
    """A round bundle d across along the polyline pts: cylinders and balls."""
    from build123d import Sphere
    out = None
    for a, b in zip(pts, pts[1:]):
        a, b = Vector(*a), Vector(*b)
        L = (b - a).length
        c = Cylinder(d / 2, L).moved(Location(Plane(origin=(a + b) * 0.5, z_dir=b - a)))
        out = c if out is None else out + c
    for p in pts[1:-1]:
        out += Sphere(d / 2).moved(Pos(*p))
    return out


def led_link():
    return tube(led_link_points(), P.LED_LINK_D)


# Where the leads sit in the bore's back half (stage 25b, scb-4zi): x, y in the bore's section (+y the
# front), the strip's housing on the front wall; the seam's ribs inside the bore at |x| 4.3 to 7.3,
# |y| under SEAM_RIB_T / 2. The data (5) at the left, the power's two (J9) and the rocker's two (J2)
# at the right, each group in its lane (LEAD_LANE) beside the strip's band under the printer.
LEAD_AT = {"data": (-4.4, -2.4), "power": (3.6, -2.4), "rocker": (5.6, -1.6)}


def lead_paths():
    """The printer's two leads, each from the stem's bore beside the strip,
    back in the band under the printer (the sleeve trimmed, the strip beside
    them) and out to PRINTER_RISE_AT, up between the strip's riser and the
    rocker, back behind the printer's plugs (LEAD_BACK_Y), out sideways at
    LEAD_CROSS_Z and up into its plug from behind, every bend WIRE_BEND_MIN
    (stage 17: to the real sockets, the data's at the top left seen from
    behind and the power's at the top right). The power lead rises at x 30,
    clear of the right screw's screwdriver, and crosses 2 over the data's
    height, over the rocker's connector. [(points, wires)], head frame."""
    (_, cy, _), (_, d, _) = head_box()
    cz = prn_z()
    y_plug = cy + d / 2 - P.PRN_BODY_L - P.PRN_PLUG_OUT
    yb = P.LEAD_BACK_Y
    sx, sz = P.PRN_SERIAL[:2]
    px, pz = P.PRN_POWER[:2]
    (xd, yd), (xp, yp) = LEAD_AT["data"], LEAD_AT["power"]
    zb = HEAD_Z0 + P.LED_UNDER_Z
    z0 = HEAD_Z0 + 1
    (xd2, yd_up), (xp2, yp_up) = P.PRINTER_RISE_AT
    zd, zp = (HEAD_Z0 + z for z in P.LEAD_CROSS_Z)
    return [([(xd, yd, z0), (xd, yd, zb), (xd2, yd_up, zb), (xd2, yd_up, HEAD_Z0 + 25), (xd2, yb, zd), (sx, yb, zd), (sx, yb, cz + sz),
              (sx, y_plug, cz + sz)], 5),
            ([(xp, yp, z0), (xp, yp, zb), (xp2, yp_up, zb), (xp2, yp_up, HEAD_Z0 + 25), (xp2, yb, zp), (30.0, yb, zp),
              (30.0, yb, cz + pz), (px, y_plug, cz + pz)], 2)]


def head_leads_local():
    """The two leads as round bundles along lead_paths(): head frame."""
    out = None
    for pts, n in lead_paths():
        path = FilletPolyline(*pts, radius=P.WIRE_BEND_MIN)
        s = sweep(Plane(origin=pts[0], z_dir=(0, 0, 1)) * Circle(bundle_d(n) / 2), path=path)
        out = s if out is None else out + s
    return out


def head_leads():
    return named(head_leads_local().moved(TILT), "Printer leads (J8 data, J9 power)", "comp")
