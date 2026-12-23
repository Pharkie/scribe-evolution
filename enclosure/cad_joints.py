"""Scribe Evolution enclosure — joints."""
from __future__ import annotations

import params as P
import math
import sys
from build123d import Axis, Box, Cone, Cylinder, Plane, Polyline, Pos, Rot, extrude, make_face, revolve
from cad_common import HEAD_Z0, PLATE_TOP, mesh_afresh
from cad_plate import plate_collar


def spigot(z0, length, name_fit=0.0, back=90.0, *, collar=False, angles=None, key=None, drop=0.0):
    """A keyed spigot r SPIGOT_R pointing up from z0, bore through, with two
    moulded snap arms (the guide's pattern) at its top. Each arm is a curved
    piece of the spigot's wall, SNAP_T thick and SNAP_ARC long, held at its
    root and free at its tip, so it bends inwards along its print layers. Its
    underside rises at 45 degrees from the root, in steps of 0.4 along for 0.4
    up, so each layer of the arm stands on the one below; the slit under it
    follows SNAP_SLIT lower, and SNAP_BACK opens behind it. A hook flush with
    the tip, a 45 degree lead-in on top and its underside back degrees from
    the push (stage 21, STEM_RELEASE: until then square), clicks into the
    socket's groove (socket_cut), and a firm pull frees it.

    scb-sjo (9 Dec 2026): until then 9.6 of a 14 mm arm hung flat over its
    slit, held at the root alone, and the lead-in's chamfer missed the hook by
    0.8, so the hook met the socket's mouth square and could not go in.

    angles, key: the arms' and the key's places, SNAP_ANGLES and KEY_ANGLE if
    not given; drop: the hooks' release faces this much lower (scb-ft4s)."""
    r = P.SPIGOT_R
    angles = P.SNAP_ANGLES if angles is None else angles
    key = P.KEY_ANGLE if key is None else key
    if length < P.SNAP_FLOOR + P.SNAP_SLIT + P.SNAP_ARC + P.SNAP_H - 1e-6:
        sys.exit(f"spigot: {length} is too short for a 45 degree arm {P.SNAP_ARC} long")
    s = Cylinder(r, length).moved(Pos(0, 0, z0 + length / 2))
    s += Box(P.STEM_KEY_W, 1.2, length).moved(Pos(0, r + 0.4, z0 + length / 2)).moved(Rot(0, 0, key - 90))  # the key
    slit_r = r + 2
    if collar:
        # Form the foot BEFORE the slits so even the lowest steps stay open.
        s += plate_collar(z0)
        slit_r += P.PLATE_COLLAR_H + P.PLATE_COLLAR_LAND
    top = z0 + length
    r_back = r - P.SNAP_T - P.SNAP_BACK
    n = math.ceil(P.SNAP_ARC / 0.4 - 1e-6)

    def sector(r0, r1, t0, t1, z_lo, z_hi):
        return extrude(Plane.XY.offset(z_lo) * make_face(Polyline(
            (r0 * math.cos(t0), r0 * math.sin(t0)), (r1 * math.cos(t0), r1 * math.sin(t0)),
            (r1 * math.cos(t1), r1 * math.sin(t1)), (r0 * math.cos(t1), r0 * math.sin(t1)), close=True)), z_hi - z_lo)

    for side in angles:
        a0 = math.radians(side) - (P.SNAP_ARC + P.SNAP_END) / r / 2    # the root
        slit = None
        for i in range(n + 1):
            s0, s1 = (P.SNAP_ARC * i / n, P.SNAP_ARC * (i + 1) / n) if i < n else (P.SNAP_ARC, P.SNAP_ARC + P.SNAP_END)
            t0, t1 = a0 + s0 / r, a0 + s1 / r
            under = top - P.SNAP_H - (P.SNAP_ARC - min(s0, P.SNAP_ARC))   # 45 degrees from the root
            cut = sector(r_back, slit_r, t0, t1, under - P.SNAP_SLIT, top + 1)
            if i < n:                                   # the last step is the gap at the tip
                cut -= sector(r - P.SNAP_T, r + 0.01, t0, t1, under, top + 1)
            slit = cut if slit is None else slit + cut
        s -= slit
        # the hook, flush with the arm's tip (stage 21; it was 1.2 back), 0.3 into
        # the arm (stage 4: at 0.005 into it, each hook was a loose solid), its
        # underside the release face
        ta = a0 + (P.SNAP_ARC - P.STEM_HOOK_W / 2) / r
        h = P.SNAP_HOOK
        z_u = top - 2.8 - drop
        rise = h / math.tan(math.radians(back)) if back < 89.99 else 0.0
        pts = [(r - 0.3, z_u)] + ([(r, z_u)] if rise else []) + \
            [(r + h, z_u + rise), (r + h, top - 1.2 - h), (r, top - 1.2), (r - 0.3, top - 1.2)]
        hook = extrude(Plane.YZ * make_face(Polyline(*pts, close=True)), P.STEM_HOOK_W / 2, both=True)
        s += hook.moved(Rot(0, 0, math.degrees(ta) - 90))
    s -= Cylinder(P.CABLE_BORE / 2, length * 3).moved(Pos(0, 0, z0 + length / 2))
    return s


def groove_floor(top, rho, back):
    """A stem joint's groove floor at radius rho (stage 21, scb-z2i): 0.1
    under the hooks' release face, back degrees from the push, which leaves
    the spigot's face (SPIGOT_R) at top - 2.8; flat at top - 2.9 if square."""
    rise = (rho - P.SPIGOT_R) / math.tan(math.radians(back)) if back < 89.99 else 0.0
    return top - 2.9 + rise


def socket_cut(z0, length, back=90.0, *, key=None, lift=0.0):
    """The socket a spigot from z0 pushes up into: FIT round it and its key,
    a groove for the hooks, its floor the cone their release faces bear on
    (stage 21; until then flat, for square hooks), and a 45 degree roof so it
    prints. key: its place, KEY_ANGLE if not given; lift: the groove's floor
    this much higher (scb-ft4s)."""
    r = P.SPIGOT_R + P.FIT
    key = P.KEY_ANGLE if key is None else key
    c = Cylinder(r, length + 0.5).moved(Pos(0, 0, z0 + (length + 0.5) / 2 - 0.01))
    c += Cone(r, P.CABLE_BORE / 2, r - P.CABLE_BORE / 2).moved(Pos(0, 0, z0 + length + 0.5 + (r - P.CABLE_BORE / 2) / 2 - 0.01))
    c += Box(P.STEM_KEY_W + 2 * P.FIT, 1.2 + P.FIT + 0.4, length + 0.5).moved(Pos(0, r + 0.6, z0 + (length + 0.5) / 2 - 0.01)).moved(Rot(0, 0, key - 90))
    top = z0 + length
    # groove: square floor (holds), 45 degree roof (prints)
    # (stage 3: the floor was 0.7 above the hook's underside, so the spigot
    # could never seat; now 0.1 below it. The hook spans top - 2.8 to top - 1.2)
    g_lo = top - 2.8 - 0.1
    r_g = r + P.SNAP_HOOK + 0.2
    if back >= 89.99:
        g = Cylinder(r_g, 1.8).moved(Pos(0, 0, g_lo + 0.9))
        g += Cone(r_g, r, P.SNAP_HOOK + 0.2).moved(Pos(0, 0, g_lo + 1.8 + (P.SNAP_HOOK + 0.2) / 2))
        return c + g
    r0 = r - 0.01
    prof = [(r0, groove_floor(top, r0, back) + lift), (r_g, groove_floor(top, r_g, back) + lift), (r_g, g_lo + 1.8),
            (r0, g_lo + 1.8 + r_g - r0)]
    g = revolve(make_face(Polyline(*[(x, 0, z) for x, z in prof], close=True)), Axis.Z, 360)
    return c + g


def bundle_d(n):
    """A loose bundle of n leads, as one round: WIRE_OD x sqrt(n) x 1.15."""
    return P.WIRE_OD * math.sqrt(n) * 1.15 if n else 0.0


def bore_passes():
    """Stage 25c (scb-4zi): the plugs never pass the stem, which is in two halves
    with the leads laid in; each plug stays in the head or the base. The same
    sums prove the openings into them, the plate's spigot hole at the base
    (the deck's hole, CABLE_BORE) and the head's sleeve, each the bore's
    round, pass every plug with its leads beside it and the strip's housing
    (the strictest case: the strip does not go through them). The housings go through the round bore one at a time, biggest first
    (J8's PH-5, then J9's XH-2), each pressed against the back wall, past the
    LED strip's housing on the front wall (stage 15: its lips' back face,
    led_stem_section) and the leads already through. A housing w x d sits
    with its far edge on the chord where it is w wide; what is left of the
    bore past it must take the strip's housing and the bundle."""
    out = []
    already = 0
    passes = (("J8's PH-5 housing", P.PH5_HOUSING, 5), ("J9's XH-2 housing", P.XH2_HOUSING, 2),
              ("the rocker's 2 leads (J2), bare ends first", (2 * P.WIRE_OD, P.WIRE_OD), P.ROCKER_LEADS))
    for what, (w, d), n in passes:
        left, need = bore_pass(w, d, already)
        out.append((what, left >= need, f"bore {P.CABLE_BORE}: {what} passes with {left:.2f} left beside it, "
                                         f"the strip's housing and {already} leads need {need:.2f}"))
        already += n
    return out


def bore_pass(w, d, already, bore=None):
    """What a housing w x d leaves beside it in the bore, pressed against its
    back wall with CONNECTOR_CLEAR round it, and what the strip's housing and
    `already` leads need there: (left, need). bore: another bore's diameter,
    the strip's housing on its front wall as led_stem_section() puts it."""
    R = (bore or P.CABLE_BORE) / 2
    c = P.CONNECTOR_CLEAR
    sw = P.LED_STRIP_W + P.LED_CHANNEL_FIT
    y_b = math.sqrt(R * R - (sw / 2) ** 2) - (P.LED_STRIP_T + P.LED_CHANNEL_FIT) - P.LED_STEM_LIP[1]
    half = w / 2 + c
    if half >= R:
        return -1.0, 0.0
    return R + math.sqrt(R * R - half * half) - d - c, R - y_b + bundle_d(already)


def rocker_bore_options():
    """Stage 18 (scb-d5u): the rocker's leads up the bore, the other ways
    they could go than bare: with J2's XH-2 housing on, or crimped (XH_CRIMP),
    after J8's and J9's seven leads; and the bore that would pass the
    housing, with the neck's wall it leaves. [(what, left, need)], bore, wall."""
    out = []
    for what, (w, d) in (("J2's XH-2 housing on", P.XH2_HOUSING), ("crimped, no housing", P.XH_CRIMP)):
        left, need = bore_pass(w, d, 7)
        out.append((what, left, need))
    bore = P.CABLE_BORE
    while True:
        left, need = bore_pass(*P.XH2_HOUSING, 7, bore)
        if left >= need:
            break
        bore += 0.05
    return out, bore, (P.STEM_D - bore) / 2


def bore_blocked(part, print_file, lanes=False):
    """Light down the bore (scb-j1e): rays along its path through the part's
    mesh, the print file's (PRINT_MESH, made afresh, scb-7hy) or the
    viewer's (0.001 relative, as build123d asks; any older mesh dropped), on
    rings out to 0.3 inside the bore's wall. Up the axis from under the socket
    to the plane that halves the head's lean, then along the tilted axis past
    the spigot's top. Returns (rays, the rays that meet a triangle). The B-rep
    was clear when Adam saw the half moon; only its mesh was not, so the mesh
    is what is checked. Stage 15: no rays through the LED strip's housing
    (within 0.3 of it), and three more down its slot, where the strip slides."""
    from cad_stem import in_led_housing, led_stem_section
    import numpy as np
    from nanocct.BRepTools import BRepTools
    if print_file:
        vs, ts = mesh_afresh(part, *P.PRINT_MESH).tessellate(*P.PRINT_MESH)
    else:
        BRepTools.Clean_s(part.wrapped)
        vs, ts = part.tessellate(0.001, 0.1)
    V = np.array([(v.X, v.Y, v.Z) for v in vs])
    T = V[np.array(ts)]
    a, e1, e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    R = P.CABLE_BORE / 2 - 0.3
    sw, sd, y_f, y_b, half = led_stem_section()
    if lanes:
        # The seam ribs and jaws intentionally occupy part of the bore.
        # Probe each wire axis and four points inside its insulation.
        from cad_wiring import bore_wire_centres
        r = P.WIRE_OD * 0.4
        pts = [(x + dx, y + dy) for group in bore_wire_centres() for x, y in group
               for dx, dy in ((0, 0), (r, 0), (-r, 0), (0, r), (0, -r))]
    else:
        pts = [(0.0, 0.0)] + [(rr * math.cos(t), rr * math.sin(t)) for rr in (R / 3, 2 * R / 3, R)
                              for t in np.linspace(0, 2 * math.pi, int(8 * rr) + 6, endpoint=False)]
        pts = [p for p in pts if not in_led_housing(*p)]
    pts += [(x, y_f - sd / 2) for x in (-sw / 2 + 0.3, 0.0, sw / 2 - 0.3)]
    k = math.tan(math.radians(P.HEAD_TILT / 2))
    c, s = math.cos(math.radians(P.HEAD_TILT)), math.sin(math.radians(P.HEAD_TILT))

    def tilt(x, y, z):                     # TILT: about x through (0, 0, HEAD_Z0)
        return np.array([x, y * c - (z - HEAD_Z0) * s, HEAD_Z0 + y * s + (z - HEAD_Z0) * c])

    blocked, n = [], 0
    for x, y in pts:
        for p0, p1 in ((np.array([x, y, PLATE_TOP - 1]), np.array([x, y, HEAD_Z0 + y * k])),
                       (tilt(x, y, HEAD_Z0 - y * k), tilt(x, y, HEAD_Z0 + P.STEM_SPIGOT_L + 5))):
            n += 1
            d = p1 - p0                    # Moller-Trumbore, every triangle at once
            pv = np.cross(d, e2)
            det = (e1 * pv).sum(1)
            ok = np.abs(det) > 1e-12
            inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
            tv = p0 - a
            u = (tv * pv).sum(1) * inv
            qv = np.cross(tv, e1)
            v = (qv * d).sum(1) * inv
            t = (qv * e2).sum(1) * inv
            hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6) & (t < 1 - 1e-6)
            if hit.any():
                blocked.append((tuple(p0.round(2)), tuple((p0 + d * t[hit].min()).round(2))))
    return n, blocked
