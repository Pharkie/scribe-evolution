"""Scribe Evolution enclosure — base."""
from __future__ import annotations

import params as P
import math
from build123d import Axis, Box, Circle, Ellipse, Plane, Polyline, Pos, Rot, extrude, fillet, make_face, revolve
from build123d import Edge, loft
from cad_channel import bow, cradle, lens_rows
from cad_common import (
    BOARD_TOP, CAP_U, LED_W_THICK, PLATE_BOT, RIM_Z, WALL, cached, clearance, dome_h, ell_ab, ell_loft,
    named, near, parts_far_from,
)
from cad_pcb import pcb_box, pcb_parts, pcb_xy, ref_pcb


# ---------------------------------------------------------------- the base
def port_gap_x():
    """The LED band's gap at the back (stage 18, scb-4f1): in x, from
    LED_PORT_MARGIN left of the barrel jack's opening to LED_PORT_MARGIN right
    of USB-C's wiring clearance. The two openings are 2.1 apart, too little for an LED, so they
    make one gap. Until stage 18 the channel stopped 60 degrees left of the
    back and short of the rocker's pad on the right, about half way round."""
    o = port_openings()
    lo = min(xc - w / 2 for xc, w, *_ in o.values()) - P.LED_PORT_MARGIN
    usb_x, usb_w, *_ = o["USB-C"]
    hi = usb_x + max(usb_w, P.LED_USB_KEEP_OUT) / 2 + P.LED_PORT_MARGIN
    return lo, hi


def port_sector(z0=-5, z1=40):
    """Where there is no LED channel (stage 18): the back, between
    port_gap_x(), its ends square to the wall's line as the openings' sides
    are, so every end keeps LED_PORT_MARGIN of wall to its opening."""
    x0, x1 = port_gap_x()
    return Box(x1 - x0, 60, z1 - z0).moved(Pos((x0 + x1) / 2, -50, (z0 + z1) / 2))


def led_face_pts(n=3000):
    """The LEDs' face round the channel at the strip's middle height (0.22 in
    from the cover, as the strip sits), from the ring's right end at the
    ports, round the front, to its left end: [(x, y, outward unit normal)],
    each point with the strip's whole section (2.6 in from its face) outside
    port_sector() (stage 18)."""
    z = P.LED_BAND_Z[0] + P.LED_STRIP_W / 2
    a, b = ell_ab(z)
    w = P.LED_F_COVER + P.LED_F_GAP - .08
    x0, x1 = port_gap_x()

    def at(phi):
        d = w - bow(phi)
        x, y = (a - d) * math.cos(phi), (b - d) * math.sin(phi)
        nx, ny = x / a ** 2, y / b ** 2
        k = math.hypot(nx, ny)
        nx, ny = nx / k, ny / k
        return x, y, nx, ny

    def clear(phi):
        x, y, nx, ny = at(phi)
        xi = x - P.LED_STRIP_T * nx
        return y > -20 or min(x, xi) >= x1 or max(x, xi) <= x0
    pts = []
    for i in range(n + 1):
        phi = math.radians(-90.0 + 360.0 * i / n)
        if clear(phi):
            pts.append(at(phi))
    return pts


def led_channel_length():
    """The strip's room round the channel, along the LEDs' face, end to end."""
    pts = led_face_pts()
    return sum(math.dist(p[:2], q[:2]) for p, q in zip(pts, pts[1:]))


def ring_summary():
    """How much of the ring is lit (stage 18): the channel's ends (polar
    degrees), the arc between them, its length along the LEDs' face, the
    LEDs in it, the face's whole length round, and the gap in degrees and in
    LEDs' room."""
    pts = led_face_pts()
    ang = [math.degrees(math.atan2(p[1], p[0])) for p in (pts[0], pts[-1])]
    right, left = ang[0] % 360, ang[1] % 360
    lit = (left - right) % 360
    z = P.LED_BAND_Z[0] + P.LED_STRIP_W / 2
    a, b = ell_ab(z)
    face = []
    for i in range(3001):
        phi = 2 * math.pi * i / 3000
        r = ell_r((a, b), phi) - P.LED_F_COVER - P.LED_F_GAP + .08 + bow(phi)
        face.append((r * math.cos(phi), r * math.sin(phi)))
    full = sum(math.dist(p, q) for p, q in zip(face, face[1:]))
    length = led_channel_length()
    return {"right": right, "left": left, "lit_deg": lit, "gap_deg": 360 - lit, "length": length, "full": full,
            "n": len(led_positions()), "gap_leds": (full - length) / P.LED_PITCH}


def led_positions():
    """Each LED's middle on the strip's face round the base (stage 18): as
    many as fit at LED_PITCH, the strip cut between two LEDs, the slack split
    at its two ends. [(i, x, y, z, nx, ny)], from the ring's right end."""
    pts = led_face_pts()
    s = [0.0]
    for p, q in zip(pts, pts[1:]):
        s.append(s[-1] + math.dist(p[:2], q[:2]))
    L = s[-1]
    n = int(L // P.LED_PITCH)
    s0 = (L - n * P.LED_PITCH) / 2 + P.LED_PITCH / 2
    z = P.LED_BAND_Z[0] + P.LED_STRIP_W / 2
    out, j = [], 0
    for i in range(n):
        t = s0 + i * P.LED_PITCH
        while s[j + 1] < t:
            j += 1
        f = (t - s[j]) / (s[j + 1] - s[j])
        (x0, y0, nx, ny), (x1, y1, _, _) = pts[j], pts[j + 1]
        out.append((i + 1, x0 + f * (x1 - x0), y0 + f * (y1 - y0), z, nx, ny))
    return out


def band_reliefs(band):
    """The band let in over the board's parts (stage 18): with the ring
    carried round the back, L1's corner (a 10 x 11 inductor turned 50 degrees)
    comes under the band's shelf and lip. Each part that comes within
    BAND_PART_CLEAR of the band: its outline grown by that, from under the
    board to that over its top, so the board still goes in from below."""
    from build123d import offset
    out = None
    parts = [(r, s) for r, _, s in pcb_parts()]
    far = parts_far_from(band, parts, P.BAND_PART_CLEAR)
    for ref, s in parts:
        if ref in far or not near(s, band, P.BAND_PART_CLEAR) or clearance(s, band) >= P.BAND_PART_CLEAR:
            continue
        foot = offset(s.faces().sort_by(Axis.Z)[0], P.BAND_PART_CLEAR)
        top = s.bounding_box().max.Z + P.BAND_PART_CLEAR
        # straight up (a part's bottom face looks down, and extrude follows it)
        c = extrude(foot.moved(Pos(0, 0, -foot.center().Z - 5)), top + 5, dir=(0, 0, 1))
        out = c if out is None else out + c
    # the board's own edge, FIT from the band's ends at the ports (its back
    # corners come 0.15 from the shelf where the band stops square at x)
    # Follow the round board instead of cutting a square ledge across the
    # shelf. Taper the clearance above it to avoid starting a layer in air.
    z = BOARD_TOP + P.FIT
    r = P.PCB_R + P.FIT
    c = loft([Plane.XY.offset(h) * Pos(0, P.PCB_OFFSET_Y) * Circle(radius)
              for h, radius in [(-5, r), (z, r), (z + 6, r - 10.8)]], ruled=True)
    return c if out is None else out + c


def band_point(a, b, inset, t):
    """The base strip's ring at angle t: the ellipse a, b taken in by inset, less the bow."""
    d = inset - bow(t)
    return ((a - d) * math.cos(t), (b - d) * math.sin(t))


def band_face():
    """The base strip's inset: its seated face."""
    return P.LED_F_COVER + P.LED_F_GAP - .08


def band_bend_inside(n=720):
    """The tightest radius inside the strip round the base: along its back, the
    least circle through three neighbouring points of the curve base_tape draws."""
    a, b = ell_ab(P.LED_BAND_Z[0] + P.LED_STRIP_W / 2)
    pts = [band_point(a, b, band_face() + P.LED_STRIP_T, 2 * math.pi * i / n) for i in range(n)]
    least = math.inf
    for i in range(n):
        p, q, r = pts[i - 2], pts[i - 1], pts[i]
        area2 = abs((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
        if area2 > 1e-12:
            least = min(least, math.dist(p, q) * math.dist(q, r) * math.dist(r, p) / (2 * area2))
    return least


def band_skin(rows):
    """Ruled sections with a common angular datum, independent of the shell taper."""
    a, b = ell_ab(P.LED_BAND_Z[0] + P.LED_STRIP_W / 2)
    sections = []
    for z, inset in rows:
        pts = [(*band_point(a, b, inset, 2 * math.pi * i / 60), z) for i in range(60)]
        sections.append(make_face(Edge.make_spline(pts, periodic=True, parameters=list(range(len(pts) + 1)))))
    return loft(sections, ruled=True)


def entry_rows():
    """Ease the tape inwards above the seat to follow the tapered shell."""
    top = P.LED_BAND_Z[0] + P.LED_STRIP_W
    return [(top, 0), (top + 3, 1.65), (PLATE_BOT + 1, 2.25)]


def band_window(clearance=0.0):
    """Open seat, including the route from above the backing to the plate."""
    lo = P.LED_BAND_Z[0]
    top = lo + P.LED_STRIP_W
    face = P.LED_F_COVER + clearance
    back = face + P.LED_STRIP_T + P.LED_F_GAP - 2 * clearance
    outside = band_skin([(lo + h + clearance, face + d) for h, d in cradle()] +
                        [(z, face + d) for z, d in entry_rows()])
    stop = band_skin([(lo - 1, back), (top - .35, back), (top, back + .35),
                      (top + 3, back + 2), (PLATE_BOT + 2, back + 3)])
    return outside - stop


def led_band(blank=False):
    lo = P.LED_BAND_Z[0]
    top = lo + P.LED_STRIP_W
    back = P.LED_F_COVER + P.LED_STRIP_T + P.LED_F_GAP
    inside = back + P.LED_F_WEB
    # Slope measured in the bed frame. The lid and RevA take local reliefs.
    # Start flush inside the existing wall just above the lid lip.
    start = 4.5 + P.FIT
    inner = band_skin([(start - .1, -.55), (lo - .30, inside), (top + 1, inside)])
    outer = ell_loft([start, 6, 8, 10, 12, 14, top], WALL - .45)
    band = (outer - inner) - port_sector() - lid_lip_room()
    band -= band_reliefs(band)
    return band if blank else band - band_window()


def base_tape():
    lo = P.LED_BAND_Z[0]
    face = band_face()
    strip = band_skin([(lo + h + .025, face + d) for h, d in lens_rows()])
    back = face + P.LED_STRIP_T
    return strip - band_skin([(lo - 1, back), (lo + P.LED_STRIP_W + 1, back)]) - port_sector()


CORBEL_ANGLES = tuple(a + P.SPLIT_TURN for a in P.CORBEL_SPLITS)  # under the splits; not the fourth, over J12


def strip_path():
    """The LED strip's path round the base (scb-fob): its channel, the strip
    and LED_CHANNEL_FIT, from the channel's floor up past the plate's
    underside, the way the strip drops in. Only the band's outer wall may
    reach into it. 0.05 more on the inside for the lofts' facets."""
    lo = P.LED_BAND_Z[0]
    zs = [lo + i * (PLATE_BOT + 1.0 - lo) / 10 for i in range(11)]
    w_in = P.LED_F_COVER + P.LED_STRIP_T + P.LED_F_GAP + .12
    return ell_loft(zs, WALL - 0.3, ruled=True) - band_skin(
        [(lo - 1, w_in)] + [(z, w_in + d + .35) for z, d in entry_rows()] + [(PLATE_BOT + 2, w_in + 3)])


def board_boxes():
    """What stands on the board, as (x0, y0, x1, y1, top z), world frame:
    its parts (the real RevA's, pcb_parts(): a part turned off the axes as the
    box round it) and the lid's four pegs' tips (stage 21: until then the
    screws' pan heads, 5.6 across and 2.4 tall)."""
    out = []
    for _, _, s in pcb_parts():
        bb = s.bounding_box()
        out.append((bb.min.X, bb.min.Y, bb.max.X, bb.max.Y, bb.max.Z))
    r = P.PEG_D / 2
    for hx, hy in P.PCB_HOLES.values():
        bx, by = pcb_xy(hx, hy)
        out.append((bx - r, by - r, bx + r, by + r, BOARD_TOP + P.PEG_TIP))
    return out


def corbel_rs(ang):
    """A corbel's radii along its split (stage 15, scb-fob and scb-8ag; stage
    21, scb-aeh): r_in, its top's inner edge, CORBEL_TOP inside the strip's
    path where that is narrowest, the 4.0 under the plate (until stage 21 the
    plate screw's insert, with INSERT_WALL round it, set it 7.5 in); r_p,
    its pillar's inner face, CORBEL_CLEAR past the furthest the board or a
    part on it reaches under the corbel; and c, its 45 degree underside
    z = c - r over the board, CORBEL_CLEAR (square to it) from the board's
    top edge and every part's."""
    phi = math.radians(ang)
    u, v = (math.cos(phi), math.sin(phi)), (-math.sin(phi), math.cos(phi))
    w_in = P.LED_F_COVER + P.LED_STRIP_T + P.LED_F_GAP + .12
    r_path = ell_r(ell_ab(P.LED_BAND_Z[0] + P.LED_STRIP_W / 2), phi) - w_in - 2.6
    r_in = r_path - P.CORBEL_TOP
    h, cl = P.CORBEL_W / 2, P.CORBEL_CLEAR
    cl45 = cl * math.sqrt(2)                      # up the 45 degree line, for cl square to it
    cx, cy = 0.0, P.PCB_OFFSET_Y                  # the board: its circle and its flat
    reach, c = 0.0, 0.0
    for i in range(33):
        t = -h - cl + (2 * h + 2 * cl) * i / 32
        px, py = t * v[0] - cx, t * v[1] - cy
        b = u[0] * px + u[1] * py
        r = -b + math.sqrt(b * b - (px * px + py * py - P.PCB_R ** 2))
        if u[1] > 1e-9:
            r = min(r, (cy + P.PCB_FLAT - t * v[1]) / u[1])
        reach = max(reach, r)
    for x0, y0, x1, y1, top in board_boxes():
        for i in range(21):
            for j in range(21):
                x, y = x0 + (x1 - x0) * i / 20, y0 + (y1 - y0) * j / 20
                if abs(x * v[0] + y * v[1]) <= h + cl:
                    r = x * u[0] + y * u[1]
                    reach = max(reach, r)
                    c = max(c, r + top + cl45)
    c = max(c, reach + BOARD_TOP + cl45)
    return r_in, reach + cl, c


def corbel_xy(ang):
    """The middle of the corbel's top under split ang (degrees)."""
    r, t = corbel_rs(ang)[0] + P.CORBEL_TOP / 2, math.radians(ang)
    return r * math.cos(t), r * math.sin(t)


def port_cut(xc, width, bottom, top, run, radius):
    """Match the four 45 degree corners and round their joins to the sides."""
    h = width / 2
    flat = h - run
    low, high = bottom + run, top - run
    points = [(-flat, bottom), (flat, bottom), (h, low), (h, high),
              (flat, top), (-flat, top), (-h, high), (-h, low)]
    face = make_face(Polyline(*[(x, 0, z) for x, z in points], close=True))
    cut = extrude(face, 20, dir=(0, 1, 0))
    corners = [e for e in cut.edges().filter_by(Axis.Y) if abs(abs(e.center().X) - h) < 1e-5]
    return fillet(corners, radius).moved(Pos(xc, -60, 0))


def port_roof_z(z):
    """Snap the board-relative ceiling to a layer boundary in print coordinates."""
    return P.LID_FLOOR + round((z - P.LID_FLOOR) / P.PORT_LAYER) * P.PORT_LAYER


def port_openings():
    """Mirror each roof about the connector axis, including the layer adjustment."""
    x0, _, z0, x1, _, z1 = pcb_box("J1")
    w, rise, run, radius = P.USB_CUT
    top = port_roof_z((z0 + z1) / 2 + rise)
    usb = ((x0 + x1) / 2, w, z0 + z1 - top, top, run, radius)
    x0, _, z0, x1, _, z1 = pcb_box("J12")
    rise, run, radius = P.JACK_CUT
    top = port_roof_z(z1 + rise)
    jack = ((x0 + x1) / 2, x1 - x0 + 2 * P.PORT_CLEAR, z0 + z1 - top, top, run, radius)
    return {"USB-C": usb, "barrel jack": jack}


def port_with_bridge(xc, width, bottom, top, run, radius):
    """Start the roof one layer inside the opening, behind the outer skin.

    A 45 degree bevel on the underside leads out to the original mouth.
    Intersecting with the port cutter keeps the curved shell above it intact.
    """
    cut = port_cut(xc, width, bottom, top, run, radius)
    z = top - P.PORT_LAYER / 2
    a, b = ell_ab(z)
    y = -b * math.sqrt(1 - (xc / a) ** 2)
    slope = -b ** 2 * xc / (a ** 2 * y)
    x = xc - width / 2
    line = y - slope * width / 2
    outer, inner = P.PORT_BRIDGE_INSETS
    front, back = line + outer, line + WALL - inner
    # Leave a straight strip across the opening at the first layer centre.
    # The next layer widens it to meet both sides of the curved wall.
    points = [(x, front + P.PORT_LAYER / 2, top - P.PORT_LAYER),
              (x, back - P.PORT_LAYER / 2, top - P.PORT_LAYER),
              (x, back + 1 + P.PORT_LAYER / 2, top + 1),
              (x, front - 1 - P.PORT_LAYER / 2, top + 1)]
    face = make_face(Polyline(*points, close=True))
    return cut - extrude(face, width * math.hypot(1, slope), dir=(1, slope, 0))


def lid_lip_room():
    """The room the lid's lip goes up into, FIT round it (lid(): a ring from
    WALL + FIT to 2.0 further in, up to z 4.5). Its inside goes straight up
    from the lip's top (stage 19, scb-yx3): the lip leans in with the wall,
    so short of home its inside is further in than the room's was where it
    is, and it met the corbels' feet on the way up (5.6 mm3 1 mm short of
    home; found by base_snap_checks, which pushes the lid on straight)."""
    z1 = 4.5 + P.FIT
    a, b = ell_ab(z1)
    w = WALL + 2 * P.FIT + 2.0
    z0 = P.LID_FLOOR - 2
    inner = extrude(Plane.XY.offset(z0) * Ellipse(a - w, b - w), z1 + 1 - z0)
    return ell_loft([P.LID_FLOOR - 1, z1], WALL - 0.01) - inner


def corbels():
    """Three corbels under the switch plate at the split lines, where its
    snaps are (stage 21; until then its screws, each in an insert in the
    corbel's top). Stage 15 (scb-fob, scb-8ag): the corbel's outer face is the
    channel's inner lip carried up to the plate, so the strip drops in past
    it. Its foot is a pillar from the base's foot (z LID_FLOOR, on the bed
    and on the lid), CORBEL_CLEAR outside the board, and it reaches in over
    the board's edge on a 45 degree underside where it must, so the base
    still prints bottom down. Until stage 15 each corbel grew from the wall
    across the channel, 184.5 mm3 in the strip's way."""
    out = None
    h = P.CORBEL_W / 2
    for ang in CORBEL_ANGLES:
        r_in, r_p, c = corbel_rs(ang)
        R = 70.0
        if r_p <= r_in:                            # the board stops short: a plain pillar
            pts = [(r_in, PLATE_BOT), (r_in, P.LID_FLOOR), (R, P.LID_FLOOR), (R, PLATE_BOT)]
        else:
            pts = [(r_in, PLATE_BOT), (r_in, c - r_in), (r_p, c - r_p), (r_p, P.LID_FLOOR),
                   (R, P.LID_FLOOR), (R, PLATE_BOT)]
        cb = extrude(make_face(Polyline(*[(r, -h, z) for r, z in pts], close=True)), 2 * h, dir=(0, 1, 0))
        cb = cb.moved(Rot(0, 0, ang))
        out = cb if out is None else out + cb
    zs = [P.LID_FLOOR] + [r[0] for r in P.BASE_ELLIPSES if P.LID_FLOOR + 0.5 < r[0] < PLATE_BOT] + [PLATE_BOT + 1]
    return (out & ell_loft(zs, 1.0)) - strip_path() - lid_lip_room()


def wall_cuts():
    """Keep the full jack insertion path inside the rounded outer opening."""
    openings = port_openings()
    x, w, bottom, *_ = openings["barrel jack"]
    _, y, _, _, _, z = pcb_box("J12")
    height = z + P.PORT_CLEAR - bottom
    relief = Box(w, 10, height).moved(Pos(x, y - P.PORT_CLEAR + 5, bottom + height / 2))
    # The clearance envelope around the two top corners is round. Square
    # corners here would cut a notch through the sloping outside wall.
    roof = relief.edges().filter_by(Axis.Y).sort_by(Axis.Z)[-2:]
    relief = fillet(roof, P.PORT_CLEAR)
    return port_with_bridge(*openings["USB-C"]) + (port_with_bridge(*openings["barrel jack"]) + relief)


# (The rocker's pad, opening and checks left the base in stage 18, scb-d5u: it fits
# nowhere on the base against the real board. Its numbers stay in params.py for the head.)


def lip_rs():
    """The lip's inside radius (the plate's cavity, straight up) and its outside
    where it is thinnest (LIP_WALL_MIN over it)."""
    r_i = P.BTN_R_OUT + P.LIP_GAP
    return r_i, r_i + P.LIP_WALL_MIN


def lip_top(r):
    """The lip's top at radius r: the caps' dome at rest, carried out over it."""
    return CAP_U + P.CAP_SKIRT + dome_h(r)


def taper_fit():
    """The taper above the original rim (stage 11b, Adam: "continue the tapering
    all the way from the base to the top of the side"): each semi-axis carries
    on at the original's own slope at the rim (its last 1 mm), easing off as
    s0 exp(-dz / tau), so the flank has no kink and keeps thinning to the top.
    tau is chosen so the narrower semi-axis (y) ends at the lip's top exactly
    LIP_WALL_MIN outside the lip's inside. Returns (z0, (a0, b0), (sa, sb),
    tau, z_top): z_top is where the lip's top meets the flank along y."""
    (z1, a1, b1), (z0, a0, b0) = P.BASE_ELLIPSES[-2], P.BASE_ELLIPSES[-1]
    sa, sb = (a1 - a0) / (z0 - z1), (b1 - b0) / (z0 - z1)
    r_i, r_t = lip_rs()
    z_top = lip_top(r_t)
    L, D = z_top - z0, b0 - r_t
    lo, hi = 0.01, 100.0                    # drop s tau (1 - exp(-L/tau)) grows with tau
    for _ in range(60):
        tau = (lo + hi) / 2
        if sb * tau * (1 - math.exp(-L / tau)) > D:
            hi = tau
        else:
            lo = tau
    return z0, (a0, b0), (sa, sb), tau, z_top


def taper_ab(z):
    z0, (a0, b0), (sa, sb), tau, _ = taper_fit()
    f = tau * (1 - math.exp(-(z - z0) / tau))
    return a0 - sa * f, b0 - sb * f


def above_dome():
    """Everything above the caps' dome surface at rest, carried outwards flat:
    cut from the base, it makes the lip's top follow the dome."""
    # the dome's own samples from r 44 out (CAP_DOME, straight between them,
    # as near 0.03 as its spline); a fine polyline here made OCCT's cut and
    # intersect silently return nothing (stage 11b)
    rs = sorted({r for r, _ in P.CAP_DOME if 44.0 <= r <= P.BTN_R_DOME} | {44.0, P.BTN_R_DOME})
    pts = [(r, lip_top(r)) for r in rs] + [(54.0, lip_top(54.0)), (54.0, 60.0), (44.0, 60.0)]
    return revolve(make_face(Polyline(*[(r, 0, z) for r, z in pts], close=True)), Axis.Z, 360)


def lip_wall_least():
    """The lip's thinnest wall at its top: (mm, degrees). At each angle the
    flank's radius where it meets the lip's top (z = lip_top(r))."""
    r_i = lip_rs()[0]
    out = []
    for d in range(0, 360, 2):
        phi, r = math.radians(d), 47.0
        for _ in range(6):
            r = ell_r(ell_ab(lip_top(r)), phi)
        out.append((r - r_i, d))
    return min(out)


def outside_r(z, phi):
    """The base's outside at height z and polar angle phi: the original flank,
    and the lip's taper above the rim."""
    a, b = ell_ab(z)
    return a * b / math.hypot(b * math.cos(phi), a * math.sin(phi))


def oval(a, b):
    """An ellipse, or a circle when its semi-axes are equal: OCCT's ellipse of
    equal axes cuts into an invalid solid (stage 11, once the plate's cavity
    became round with the collar's shelf gone)."""
    return Circle((a + b) / 2) if abs(a - b) < 0.01 else Ellipse(a, b)


def ell_r(ab, phi):
    a, b = ab
    return a * b / math.hypot(b * math.cos(phi), a * math.sin(phi))


def wall_zs():
    """Heights from the plate's underside to the rim, every 0.02."""
    n = int((RIM_Z - PLATE_BOT) / 0.02)
    return [PLATE_BOT + i * (RIM_Z - PLATE_BOT) / n for i in range(n + 1)]


def plate_cavity():
    """The base's inside from the plate's underside up past the rim (stage 6):
    straight up, so the plate drops in square, PLATE_WALL inside the outside
    where that is narrowest. The base narrows towards the rim, so before stage 6
    the plate (90.3 along y) was wider than the rim's opening (89.0) and could
    only go in tilted. The semi-axes, along x and y."""
    zs = wall_zs()
    return tuple(min(outside_r(z, phi) for z in zs) - P.PLATE_WALL for phi in (0.0, math.pi / 2))


def plate_outline():
    a, b = plate_cavity()
    return a - P.PLATE_EDGE_FIT, b - P.PLATE_EDGE_FIT


def plate_wall_least():
    """The thinnest base wall beside and above the plate: (mm, z, degrees)."""
    cav = plate_cavity()
    return min((outside_r(z, math.radians(d)) - ell_r(cav, math.radians(d)), round(z, 2), d)
               for z in wall_zs()[::5] for d in range(0, 360, 3))


def base_shell():
    # the sections above the lid (stage 4: was >= 2.0, which put z 2.05 after
    # LID_FLOOR 2.5, so the loft folded back on itself at the foot and the
    # base was not a closed solid; found writing its print file)
    # (stage 6: and 0.5 clear of it, or LID_FLOOR 2.0 puts a section 0.05 under z 2.05's)
    from cad_arrows import cut_arrows
    from cad_lid import base_catches
    from cad_plate import plate_catches, plate_slots
    zs = [r[0] for r in P.BASE_ELLIPSES if r[0] > P.LID_FLOOR + 0.5]
    z_top = taper_fit()[4]                  # on up the lip, one loft (stage 11b)
    ext = [P.BASE_H + (z_top - P.BASE_H) * i / 6 for i in range(1, 7)] + [z_top + 1.0]
    outer = ell_loft([P.LID_FLOOR] + zs + ext, 0.0)
    inner = ell_loft([P.LID_FLOOR - 1] + zs[:-1] + [P.BASE_H + 1], WALL)
    shell = outer - inner
    shell += led_band(blank=True)
    # The existing inside taper intrudes at the rear. Clear it for the lens.
    shell -= band_window() - port_sector()
    shell += corbels()
    shell += base_catches()                 # stage 19 (scb-yx3): the lid's snaps click over these
    shell -= extrude(Plane.XY.offset(PLATE_BOT) * oval(*plate_cavity()), RIM_Z + 10 - PLATE_BOT)
    shell += plate_catches()                # stage 21 (scb-aeh): the plate's hooks click under these
    shell -= above_dome()
    shell -= wall_cuts()
    shell -= plate_slots()                  # scb-gz3: the plate's back tongues
    return cut_arrows(shell, "base")        # stage 23 (scb-6cl): B's and C's


def base():
    shell = cached("base", base_shell)
    return [named(shell, "Base shell", "white")]
