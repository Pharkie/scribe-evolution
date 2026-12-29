"""Scribe Evolution enclosure — head checks."""
from __future__ import annotations

import params as P
import math
import numpy as np
from build123d import Axis, Box, Polyline, Pos, Rot, make_face, revolve
from cad_caps import caps
from cad_channel import strip_bend_inside
from cad_checks import LEAD_GAP, fastener_contacts, join_checks
from cad_common import HEAD_Z0, TILT, clearance, vol
from cad_head import (
    HEAD_ASSEMBLY, hairpin_guide, head_channel, head_loop, head_inner, head_local, head_seam, led_floor_gap, led_lip, led_stem_y,
    led_y, led_z_twist, sleeve_solid, socket_side_cut,
)
from cad_head_lid import (
    lid_arms, lid_crush_ribs, lid_hooks, lid_snap_at, lid_snap_forces, lid_snap_sizes, pry_notch, snap_ribs, snap_wall,
)
from cad_joints import bundle_d, groove_floor, socket_cut
from cad_lighting import head_strip_local
from cad_printer import (
    PRINTER_KEYS, head_box, head_port, printer_parts, printer_solid, prn_z, screw_axes, screwdriver_paths,
)
from cad_rocker import (
    head_rocker, lead_cut_list, rocker_at, rocker_dims, rocker_finger, rocker_handover, rocker_lead_lengths,
    rocker_leads_local, rocker_light, rocker_plug, rocker_pod,
)
from cad_stem import bore_path, led_bend_z, led_stem_strip, stem
from cad_wiring import head_leads_local


def rocker_checks(body_h, lid_h):
    """The rocker under the head's floor (stage 22, scb-s0v): its pod, pad,
    panel and opening; going in from below; its gaps to everything in the
    head, and the printer over it; the pod and bezel to the stem; its leads
    and its plug behind the printer; a finger on its paddle from below; the
    LED band. The lid carries nothing. Returns (fails, notes)."""
    fails, notes = [], []
    pr = printer_parts()
    rb, bz = head_rocker()
    x, y, z = rocker_at()
    (cx, cy, cz), (w, d, h) = head_box()
    t, T = P.ROCKER_PANEL, P.HEAD_WALL
    (bw, bh), (fw, fh), (zw, zh) = rocker_dims()
    m = P.ROCKER_PAD_MARGIN
    st = stem()[0].moved(TILT.inverse())

    def gap(a, b):
        # (the volume of a & b already catches a part inside the other: -1.0; scb-vg28)
        return -1.0 if vol(a & b) > 0.01 else a.distance_to(b)
    # the pod: its underside ROCKER_POD under the floor's outside, the pad (the bezel and
    # ROCKER_PAD_MARGIN past it) flat on it, the pod clear of the stem
    pod = rocker_pod()
    pad_in = Box(zw + 2 * m, zh + 2 * m, 0.2).moved(Pos(x, y, z + 0.1))
    pad_in -= Box(bw + fw, bh + fh, 1.0).moved(Pos(x, y, z + 0.1))   # round its opening
    flat = vol(pad_in & body_h) / pad_in.volume
    notes.append(f"Rear rocker at ({x:g}, {y:g}), seat {P.ROCKER_POD:g} below the floor tangent. "
                 f"Pad {zw+2*m:g} x {zh+2*m:g}, {100*flat:.1f}% supported.")
    if flat < 0.999:
        fails.append(f"the rocker's pad is not flat on the pod ({100 * flat:.1f}% on it)")
    # the panel: ROCKER_PANEL round the opening, out to the clips' room, nothing over it there
    rw, rh = bw + fw + 2 * P.ROCKER_CLIP_ROOM, bh + fh + 2 * P.ROCKER_CLIP_ROOM

    def ring(z0, z1):
        return (Box(rw, rh, z1 - z0) - Box(bw + fw, bh + fh, z1 - z0 + 1)).moved(Pos(x, y, (z0 + z1) / 2))
    panel = vol(ring(z, z + t) & body_h) / ring(z, z + t).volume
    over = vol(ring(z + t, HEAD_Z0 + T + 2) & (body_h + lid_h))
    if panel < 0.999 or over > 0.001:
        fails.append(f"the rocker's panel is not {t:g} round its opening ({100 * panel:.0f}% there, {over:.2f} mm3 "
                     f"over it)")
    # going in from below, body first: the body's way through the opening, nothing of the head in it
    way = Box(bw, bh, P.ROCKER_DEPTH + t + 60).moved(Pos(x, y, z + t + P.ROCKER_DEPTH - (P.ROCKER_DEPTH + t + 60) / 2))
    inway = vol(way & body_h)
    notes.append(f"the rocker goes in from below, body first, through its {bw + fw:.1f} x {bh + fh:.1f} opening "
                 f"({fw / 2:.2f} and {fh / 2:.2f} a side, {inway:.3f} mm3 of the head in its way); its clips spring "
                 f"out over the {t:g} panel, the clip room {P.ROCKER_CLIP_ROOM:g} past the opening up into the head")
    if inway > 0.001 or vol(rb & body_h) > 0.001 or vol(bz & body_h) > 0.001:
        fails.append(f"the rocker does not go into its pod from below ({inway:.3f} mm3 in its way)")
    # its gaps to everything in the head; the printer over its tabs
    strip = head_strip_local()
    leads = head_leads_local()
    drivers = [d_ for d_, _ in screwdriver_paths()]
    plug = rocker_plug()
    sleeve = (sleeve_solid() & head_inner()) - socket_side_cut(HEAD_Z0, P.STEM_SPIGOT_L, P.STEM_RELEASE[1])
    guide = hairpin_guide()[0] & head_inner()
    things = [("the printer", printer_solid(pr) - pr["plugs"]), ("its plugs", pr["plugs"]),
              ("the printer's leads", leads), ("the strip", strip), ("its pocket", head_channel() & head_inner()),
              ("the printer screws' screwdriver paths", drivers[0] + drivers[1]),
              ("the socket's sleeve and buttress", sleeve), ("the hairpin's guide", guide),
              ("the lid's ribs", snap_ribs()), ("the lid's arms", lid_arms()), ("its plug", plug)]
    g = [(gap(rb, p_), what) for what, p_ in things]
    top = z + t + P.ROCKER_DEPTH
    notes.append(f"the rocker's body, its tabs' top {top - HEAD_Z0:.1f} over the floor's outside, behind "
                 f"the printer; least gaps: "
                 + ", ".join(f"{what} {v:.1f}" for v, what in sorted(g)[:6]))
    for v, what in g:
        if v < P.ROCKER_CLEAR - 1e-6:
            fails.append(f"the rocker's body comes {v:.2f} from {what} (need {P.ROCKER_CLEAR})")
    gs = [(gap(pod, st), "the pod"), (gap(bz, st), "the bezel")]
    notes.append("the rocker's pod and bezel to the stem: " + ", ".join(f"{what} {v:.1f}" for v, what in gs))
    for v, what in gs:
        if v < 1.0:
            fails.append(f"the rocker: {what} comes {v:.2f} from the stem (need 1.0)")
    # its leads: in nothing but its plug; LEAD_GAP from the printer's leads and the strip
    rl, L = rocker_leads_local()
    wl = [(gap(rl, p_), what) for what, p_ in things if what != "its plug"] + \
         [(gap(rl, body_h), "the head body"), (gap(rl, lid_h), "the lid"), (gap(rl, st), "the stem"),
          (gap(rl, rb), "the rocker's body (where they are soldered on)")]
    up, on = rocker_lead_lengths()
    hx_, hy_, hz_ = rocker_handover()
    hw_ = (TILT * Pos(hx_, hy_, hz_)).position
    px, py, pz = P.ROCKER_PLUG
    notes.append(f"the rocker's leads ({bundle_d(2):.2f} round): J2's two from the top spigot's face (head frame "
                 f"({hx_:.2f}, {hy_:.2f}, {hz_:.1f}), world ({hw_.X:.1f}, {hw_.Y:.1f}, {hw_.Z:.1f})) up to "
                 f"{P.ROCKER_LEAD_UP:g} over the floor behind the printer, across to x {px:g} behind "
                 f"the printer to the plug, {up:.0f} long; the rocker's two short wires from the plug to its tabs "
                 f"{on:.0f}; {L:.0f} in all, every bend {P.WIRE_BEND_MIN}; least gaps: "
                 + ", ".join(f"{what} {v:.1f}" for v, what in sorted(wl)[:6]))
    for v, what in wl:
        need = LEAD_GAP if what in ("the printer's leads", "the strip") else 0.0
        if v < need - 1e-6 and "rocker's body" not in what:
            fails.append(f"the rocker's leads come {v:.2f} from {what} (need {need:g})")
    # its plug, behind the printer: in nothing but the leads, plugged in with the printer out
    rg = [(gap(plug, p_), what) for what, p_ in things if what != "its plug"] + \
         [(gap(plug, body_h), "the head body"), (gap(plug, rb), "the rocker")]
    notes.append(f"the rocker's XH-2 plug, mated ({P.XH2_HOUSING[0]:g} x {P.XH2_HOUSING[1]:g} x {P.XH_PLUG_L:g}), "
                 f"runs along x from {px:g} to {px + P.XH_PLUG_L:g} at y {py:g}, {pz:g} above "
                 f"the floor, reached through the open back; least gaps: "
                 + ", ".join(f"{what} {v:.1f}" for v, what in sorted(rg)[:5]))
    for v, what in rg:
        if v < 0.3:
            fails.append(f"the rocker's plug comes {v:.2f} from {what} (need 0.3)")
    # a finger on the paddle, from below
    # Check the resting and depressed paddle on both ends, straight up
    # and from the rear. The base and keys are below the finger's reach.
    world = [("head", body_h.moved(TILT)), ("stem", st.moved(TILT))]
    low = max(c.bounding_box().max.Z for c in caps())
    for angle in (0, 20):
        samples = [rocker_finger(side,angle,travel) for side in (-1,1) for travel in (0,2)]
        g, what = min((gap(fg,part),name) for fg in samples for name,part in world)
        above = min(fg.bounding_box().min.Z for fg in samples)-low
        notes.append(f"Rocker reach {angle} degrees from vertical, both ends, 0 and 2 mm stroke: "
                     f"least gap {g:.2f} to {what}, {above:.1f} above keys.")
        if g <= 0 or above <= 0:
            fails.append(f"rocker finger blocked at {angle} degrees, {what} gap {g:.2f}, keys {above:.2f}")
    n, blocked, by = rocker_light()
    notes.append(f"the LED band: of {n} rays to it from the strip's LEDs (within {P.LED_BEAM:g} degrees of the way they "
                 f"face), {blocked} meet the rocker (" + ", ".join(f"the {k} {b_} of {r_}" for k, (r_, b_) in by.items()) + ")"
                 f"; it is {gap(rb + bz, strip):.1f} from the strip (up to {P.ROCKER_SHADE_MAX:.2%} accepted)")
    if blocked > P.ROCKER_SHADE_MAX * n:
        fails.append(f"the rocker shades the LED band: {blocked} of {n} rays, more than ROCKER_SHADE_MAX "
                     f"{P.ROCKER_SHADE_MAX:.2%}")
    return fails, notes


def hand_reach(r, reach, step=5.0, rocker=False):
    """Can a straight finger (or stick) r round, in through the back opening
    with the lid off (stage 17c, scb-2aw), reach the mouth of the strip's F
    pocket all round: its tip's round on the wall and on the skin's top
    (LED_SKIN out), where it presses the strip's edge in? It looks for a line
    from a grid on the opening to there whose round r stays in the body's
    inside (its back closing at 45 degrees), clear of the lid's ribs, the
    socket's sleeve and buttress, the printer, its plugs and
    brackets, and the strip's riser and hairpin (and, with rocker, the
    rocker's body, once it is clipped in), at most reach in from the
    back face. Done as distances, not solids. Returns ([(x, z up) not
    reached], worst reach, points)."""
    (cx, cy, cz), (w, d, h) = head_box()
    t = P.HEAD_WALL
    R = P.HEAD_R
    hx, hz, y_out = head_seam()
    yc = led_y()
    ri = R - t
    A, B_, C = w / 2 - t, d / 2 - t, h / 2 - t
    _, _, top = led_lip()
    y_t = top - r                                     # the tip's centre, its round on the skin's top
    # obstacles as boxes (x0, x1, y0, y1, z0, z1): the lid's ribs first, behind the LED rib's
    # gusset short of the skin, in front of it up to the wall
    y_p, y_top, A_, B, a_out, y_g = lid_snap_sizes()
    rw = P.LID_RIB[0]
    pz_ = prn_z()                                     # the printer's middle, which the snaps go by
    y_j = yc + P.LED_STRIP_W / 2 + P.LED_CHANNEL_FIT / 2 + P.LED_RIB[0] + P.LED_RIB[1] + 0.5
    boxes = []
    for sx, sz, xh, xr, xt in lid_snap_at():
        W_ = snap_wall(sz)
        S = W_ - P.LED_SKIN[0] - P.LED_SKIN[1] - P.LID_RIB[2]
        boxes.append((xh - rw / 2, xh + rw / 2, y_p, y_j, pz_ + sz * A_, pz_ + sz * S))
        boxes.append((xh - rw / 2, xh + rw / 2, y_j, cy + d / 2, pz_ + sz * B, pz_ + sz * (W_ + 1)))
    r_sl = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    boxes.append((-r_sl, r_sl, -r_sl, r_sl + P.STEM_SPIGOT_L + P.SLEEVE_OVER, HEAD_Z0, HEAD_Z0 + P.STEM_SPIGOT_L + P.SLEEVE_OVER))
    bw, bh = P.PRN_BODY_WH
    front = cy + d / 2
    y_back = front - P.PRN_BODY_L
    boxes.append((-bw / 2, bw / 2, y_back, front, pz_ - bh / 2, pz_ + bh / 2))
    for px, pz, pw, ph in (P.PRN_POWER, P.PRN_SERIAL):
        boxes.append((px - pw / 2, px + pw / 2, y_back - P.PRN_PLUG_OUT, y_back, pz_ + pz - ph / 2, pz_ + pz + ph / 2))
    b_t = P.PRN_BRACKET[0]
    boxes += [(sg * bw / 2, sg * (bw / 2 + b_t), y_back, front, pz_ - 16, pz_ + 16) for sg in (1, -1)]
    x_leg = 2 * P.LED_HAIRPIN_R
    hp_top = led_z_twist() + P.LED_TWIST_L + P.LED_HAIRPIN_R + P.LED_STRIP_T / 2
    boxes.append((-P.LED_STRIP_W / 2 - 0.1, x_leg + P.LED_STRIP_T / 2 + 0.1, yc - P.LED_STRIP_W / 2 - 0.1,
                  yc + P.LED_STRIP_W / 2 + 0.1, HEAD_Z0, hp_top))
    gbb = hairpin_guide()[0].bounding_box()                       # the hairpin's guide (stage 20)
    boxes.append((gbb.min.X, gbb.max.X, gbb.min.Y, gbb.max.Y, gbb.min.Z, gbb.max.Z))
    if rocker:                                                    # scb-2l3s
        rbb = head_rocker()[0].bounding_box()
        boxes.append((rbb.min.X, rbb.max.X, rbb.min.Y, rbb.max.Y, rbb.min.Z, rbb.max.Z))
    boxes = [(min(b[0], b[1]), max(b[0], b[1]), b[2], b[3], min(b[4], b[5]), max(b[4], b[5])) for b in boxes]

    Bx0, Bx1, By0, By1, Bz0, Bz1 = np.array(boxes).T

    def inner_sdf(x, y, z):
        """The inside's, open at the back (band() does the back's closing)."""
        qx, qy = np.abs(x - cx) - (A - ri), np.maximum(y - cy, 0.0) - (B_ - ri)
        qz = np.abs(z - cz) - (C - ri)
        o = np.sqrt(np.maximum(qx, 0) ** 2 + np.maximum(qy, 0) ** 2 + np.maximum(qz, 0) ** 2)
        return o + np.minimum(np.maximum(np.maximum(qx, qy), qz), 0.0) - ri

    y_c = y_out + t                                   # where the closing starts

    def band(u, half, y):
        """Signed clearance in one of the back's two directions (u = |x| or
        |z| from the middle): to the opening's straight side up to y_c, then
        the 45 degree closing out to the full inside; less than 0 outside."""
        pts_ = [(half, y_out - 10.0), (half, y_c), (half + R - t, y_c + R - t)]
        dmin = np.full(u.shape, 1e9)
        for (ua, ya), (ub, yb) in zip(pts_, pts_[1:]):
            du, dy_ = ub - ua, yb - ya
            k_ = np.clip(((u - ua) * du + (y - ya) * dy_) / (du * du + dy_ * dy_), 0.0, 1.0)
            dmin = np.minimum(dmin, np.hypot(u - ua - k_ * du, y - ya - k_ * dy_))
        inside = u < half + np.clip(y - y_c, 0.0, R - t)
        return np.where(inside, dmin, -dmin)

    def clear(x, y, z):
        """Whether the tip's round is clear at each of the points (arrays)."""
        ok = np.ones(x.shape, bool)
        i = np.flatnonzero(y < y_out + R + r)
        ok[i] = ~((band(np.abs(x[i] - cx), hx, y[i]) < r - 1e-6) | (band(np.abs(z[i] - cz), hz, y[i]) < r - 1e-6))
        i = np.flatnonzero(ok & (y > y_out + t))
        ok[i] = ~(inner_sdf(x[i], y[i], z[i]) > -r + 1e-6)
        i = np.flatnonzero(ok)
        x, y, z = x[i, None], y[i, None], z[i, None]
        dx = np.maximum(np.maximum(Bx0 - x, 0), x - Bx1)
        dy = np.maximum(np.maximum(By0 - y, 0), y - By1)
        dz = np.maximum(np.maximum(Bz0 - z, 0), z - Bz1)
        ok[i] = ~(dx * dx + dy * dy + dz * dz < r * r).any(axis=1)
        return ok

    def first_clear(lines, tx, tz):
        """The length of the first of lines ((x0, z0) on the opening, in order)
        to (tx, y_t, tz) that is clear every 1 or so along it, else None. In
        batches, small first: a reached point mostly goes by one of the first."""
        start, size = 0, 1
        while start < len(lines):
            batch = lines[start:start + size]
            start, size = start + size, size * 8
            Ls = [math.dist((x0, y_e, z0), (tx, y_t, tz)) for x0, z0 in batch]
            n = np.array([max(int(L / 1.0), 2) for L in Ls])
            of = np.repeat(np.arange(len(batch)), n + 1)      # each sample's line
            first = np.cumsum(n + 1) - (n + 1)                # and each line's first sample
            i = np.arange(len(of)) - first[of]
            x0, z0 = np.array(batch).T
            x0, z0, ns = x0[of], z0[of], n[of]
            ok = np.logical_and.reduceat(clear(x0 + (tx - x0) * i / ns, y_e + (y_t - y_e) * i / ns,
                                               z0 + (tz - z0) * i / ns), first)
            if ok.any():
                return Ls[int(ok.argmax())]
        return None

    # the points pressed: the pocket's mouth round the loop, the straights every step and the
    # rounds every 10 degrees, but the floor's gap round the socket; the tip's centre r in from
    # the wall, square to it
    a0, c0 = A - ri, C - ri
    g0, g1 = led_floor_gap()
    x1 = x_leg + P.LED_FLOOR_BEND_R + 0.5
    pts = [((sx * A, cz + z_), (-sx, 0)) for sx in (-1, 1) for z_ in frange(-c0, c0, step)]
    pts += [((x_, cz + C), (0, -1)) for x_ in frange(-a0, a0, step)]
    # on the floor, pressed at least 1.5 from the strip's end by the socket (the end's last 1.5 is
    # held by the strip itself; the sleeve stands 0.5 past it)
    pts += [((min(x_, g0 - 1.5), cz - C), (0, 1)) for x_ in frange(-a0, a0, step) if x_ <= g0 or x_ >= x1]
    for sx in (-1, 1):
        for sz in (-1, 1):
            for i in range(1, 9):
                a = math.radians(10 * i)
                pts.append(((sx * (a0 + ri * math.cos(a)), cz + sz * (c0 + ri * math.sin(a))),
                            (-sx * math.cos(a), -sz * math.sin(a))))
    ex = list(frange(-(hx - r), hx - r, 4.0))
    ez = list(frange(cz - (hz - r), cz + (hz - r), 4.0))
    y_e = y_out - 1.0
    missed, worst = [], 0.0
    for (px_, pz_), (nx, nz) in pts:
        tx, tz = px_ + nx * r, pz_ + nz * r
        zs = sorted(ez, key=lambda v: abs(v - tz))
        L = first_clear([(x0, z0) for x0 in sorted(ex, key=lambda v: abs(v - tx)) for z0 in zs], tx, tz)
        best = None if L is None else L * (y_t - y_out) / (y_t - y_e)
        if best is None or best > reach:
            missed.append((round(px_, 1), round(pz_ - HEAD_Z0, 1)))
        else:
            worst = max(worst, best)
    return missed, worst, len(pts)


def hand_unreached(rocker):
    """The strip's pocket points that neither the finger, the pencil nor the flat
    tool reaches (hand_reach in turn), with the rocker clipped in or not."""
    missed, _, _ = hand_reach(P.HAND_FINGER[0] / 2, P.HAND_FINGER[1], rocker=rocker)
    for size in (P.HAND_STICK, P.HAND_TOOL):
        if missed:
            still = hand_reach(size[0] / 2, size[1], rocker=rocker)[0]     # once, not once a point
            missed = [m_ for m_ in missed if m_ in still]
    return missed


def frange(a, b, step):
    """From a to b (both in) about every step."""
    n = max(int(math.ceil((b - a) / step)), 1)
    return [a + (b - a) * i / n for i in range(n + 1)]


def printer_fit_checks():
    """Check the drawing fit and the delivered unit independently (scb-cgq)."""
    fails, notes = [], []
    pw, ph, _ = head_port()
    dw, dh = P.PRN_DRAWING_WH
    bw, bh = P.PRN_BODY_WH
    dx, dz = (pw - dw) / 2, (ph - dh) / 2
    fx, fz = (pw - bw) / 2, (ph - bh) / 2
    notes.append(f"printer port {pw:.1f} x {ph:.1f}, drawing clearance {dx:.2f} x {dz:.2f} per side, "
                 f"white A4L approx {bw:g} x {bh:g} x {P.PRN_BODY_L:g} deep, {fx:.2f} x {fz:.2f} per side")
    if min(dx, dz) < 0.15 - 1e-6 or max(dx, dz) > 0.3 + 1e-6:
        fails.append(f"printer port: drawing clearance {dx:.2f}, {dz:.2f} per side (need 0.15 to 0.3)")
    if min(fx, fz) < 0.15 - 1e-6:
        fails.append(f"printer port: measured body clearance {fx:.2f}, {fz:.2f} per side (need at least 0.15)")
    notes.append(f"seated plugs and wire exits: {P.PRN_PLUG_OUT:g} reserved behind the body "
                 f"before bending, {P.PRN_BEND_SPACE:g} preferred")
    if P.PRN_PLUG_OUT < P.PRN_BEND_SPACE:
        fails.append(f"printer leads: reserve at least {P.PRN_BEND_SPACE:g} before bending")
    return fails, notes


def head_checks():
    """The head's checks (stage 13; stage 17, scb-c8g: the printer's real
    mount; stage 17c, scb-2aw: the body printed front down, the back a
    snap-on lid, the brackets put on and the strip pressed in from behind).
    Each was seen to fail once. Returns (fails, notes)."""
    fails, notes = [], []
    body, lid_h = head_local()
    pieces = (("the head body", body), ("the head lid", lid_h))
    pr = printer_parts()
    strip = head_strip_local()
    leads = head_leads_local()
    (cx, cy, cz), (w, d, h) = head_box()
    front = cy + d / 2
    hx, hz, y_out = head_seam()
    # the printer's body goes through its port: the port over the body, and
    # nothing of the head in the body's way from the front to fully in
    bw, bh = P.PRN_BODY_WH
    pfails, pnotes = printer_fit_checks()
    fails.extend(pfails)
    notes.extend(pnotes)
    path = Box(bw, P.PRN_BODY_L + 60, bh).moved(Pos(0, front - P.PRN_BODY_L + (P.PRN_BODY_L + 60) / 2, prn_z()))
    for what, part in pieces:
        v = vol(path & part)
        if v > 0.01:
            fails.append(f"the printer: its body meets {what} on the way in, {v:.2f} mm3")
    # fully in: nothing of the printer in the head; the screws and brackets in nothing of it
    for k in PRINTER_KEYS:
        for what, part in pieces:
            v = vol(pr[k] & part)
            if v > 0.01:
                fails.append(f"the printer: its {k} overlap {what} by {v:.2f} mm3 when fully in")
    for k in ("screws", "brackets"):
        v = vol(pr[k] & pr["body"])
        if v > 0.01:
            fails.append(f"the printer: its {k} overlap its own body by {v:.2f} mm3 (the groove)")
    # the brackets press the front wall's back face: touching, and the panel in their range
    _, y_f = screw_axes()
    panel = front - y_f
    touch = vol(pr["brackets"].moved(Pos(0, 0.05, 0)) & body) / 0.05
    lo, hi = P.PRN_PANEL_RANGE
    notes.append(f"the brackets press the front wall's back face over {touch:.0f} mm2; the panel {panel:.1f} thick "
                 f"(they take {lo:g} to {hi:g}, an estimate)")
    if touch < 20.0 or not lo <= panel <= hi:
        fails.append(f"the brackets: they press {touch:.0f} mm2 of the wall, or its {panel:.1f} is outside "
                     f"PRN_PANEL_RANGE {lo:g} to {hi:g}")
    # put on from behind: each bracket slides along its groove from behind the printer's back
    # to its place, its screw with it, and nothing of the head is in the way (stage 17c: no cradles)
    off = y_f - (front - P.PRN_BODY_L) + 1.0          # back far enough that its front is off the groove
    worst = 0.0
    for b in frange(0.0, off, 2.0):
        q = printer_parts(bracket_back=b)
        for what, part in pieces[:1]:
            worst = max(worst, vol((q["brackets"] + q["screws"]) & part))
    notes.append(f"each bracket goes on from behind, the lid off: slid {off:.1f} along its groove from behind the "
                 f"printer to the wall, its screw with it, {worst:.3f} mm3 of the head in its way; through the "
                 f"{2 * hx:.1f} x {2 * hz:.1f} opening it goes in turned (it is {P.PRN_BRACKET[0]:g} x "
                 f"{P.PRN_BRACKET[1]:g} x {P.PRN_BRACKET[3]:g})")
    if worst > 0.01:
        fails.append(f"the brackets: put on from behind, they meet the head ({worst:.2f} mm3)")
    # its paper door opens to PRN_DOOR_OPEN, hinged on its top edge or its bottom
    dw, dh, dt = P.PRN_DOOR
    for edge, zh in (("top", prn_z() + dh / 2), ("bottom", prn_z() - dh / 2)):
        sgn = -1 if edge == "bottom" else 1      # outwards (+y) about the hinge
        worst = 0.0
        for a in range(0, int(P.PRN_DOOR_OPEN) + 1, 10):
            door = pr["door"].moved(Pos(0, -(front + P.PRN_BEZEL_T), -zh)).moved(Rot(sgn * a, 0, 0)).moved(
                Pos(0, front + P.PRN_BEZEL_T, zh))
            for what, part in pieces:
                worst = max(worst, vol(door & part))
        if worst > 0.01:
            fails.append(f"the printer: its door, hinged at its {edge}, meets the head opening ({worst:.2f} mm3)")
    notes.append(f"the printer's door opens {P.PRN_DOOR_OPEN:g} degrees clear of the head, hinged top or bottom")
    # the printer's screwdriver: a SCREWDRIVER_CHECK shaft on each screw's axis from behind,
    # through the open back (the lid off), down the printer's notch to the screw's head, in nothing
    others = [pieces[0], ("the printer", pr["body"] + pr["bezel"]), ("the brackets", pr["brackets"]),
              ("the plugs", pr["plugs"]), ("the LED strip", strip), ("the leads", leads)]
    y_h = front - P.PRN_BODY_L + P.PRN_SCREW_HEAD_Y
    for k, (drv, way) in enumerate(screwdriver_paths()):
        side = "left" if k == 0 else "right"
        for what, part in others:
            v = vol(drv & part)
            if v > 0.01:
                fails.append(f"the {side} printer screw: a {P.SCREWDRIVER_CHECK:g} screwdriver meets {what} on the "
                             f"way to it ({v:.2f} mm3)")
            if what in ("the head body", "the printer"):
                v = vol(way & part)
                if v > 0.01:
                    fails.append(f"the {side} printer screw: its head ({P.PRN_SCREW[1]:g} round) cannot pass {what} "
                                 f"on its way in from behind ({v:.2f} mm3)")
    sd, sl = P.SCREWDRIVER
    need = y_h - y_out
    xs = screw_axes()[0][1][0]
    notes.append(f"each printer screw (A4L: at x {xs:.1f}, mid height; the QR204's place, scb-j95): its head "
                 f"{need:.1f} in from the back face, reached through the open back, the driver's "
                 f"{P.SCREWDRIVER_CHECK:g} shaft {hx - xs - P.SCREWDRIVER_CHECK / 2:.2f} inside the opening's side "
                 f"and the screw's {P.PRN_SCREW[1]:g} head {hx - xs - P.PRN_SCREW[1] / 2:.2f}. Driver: a PH1, "
                 f"shaft {sd:g} across, at least {math.ceil(need + 10):g} long (SCREWDRIVER {sl:g})")
    if sl < need + 10:
        fails.append(f"SCREWDRIVER's shaft {sl:g} is under the {need:.1f} to the screw and 10 to hold")
    # the lid: in its opening FIT round, flush, on the ribs' ends; with its hooks bent in it
    # comes straight off backwards (and goes on) clear of the body, and nothing is fixed to it
    # (stage 22, scb-s0v: the rocker, its leads and its plug are behind the printer)
    hooks = lid_hooks()
    plain = lid_h - hooks - lid_crush_ribs()
    flush = lid_h.bounding_box().min.Y - y_out
    sits = vol(plain.moved(Pos(0, 0.05, 0)) & body) / 0.05
    rb, bz = head_rocker()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    back = None                                    # the room each arm bends into, behind it
    for sx, sz, xh, xr, xt in lid_snap_at():
        o0 = a_out - P.HOOK_T - (P.HOOK_PROUD - P.HOOK_FIT + 0.1)
        bk = Box(abs(xt - xr), y_top - y_p - P.SNAP_SLIT, a_out - P.HOOK_T - o0).moved(
            Pos((xr + xt) / 2, (y_top + y_p + P.SNAP_SLIT) / 2, prn_z() + sz * (o0 + a_out - P.HOOK_T) / 2))
        back = bk if back is None else back + bk
    worst, worst_b = 0.0, 0.0
    for dy in (0.0, 0.5, 2, 5, 10, 13, 20, 40):
        if dy:
            worst = max(worst, vol(plain.moved(Pos(0, -dy, 0)) & body))
        worst_b = max(worst_b, vol(back.moved(Pos(0, -dy, 0)) & body))
    # (stage 25b: the rocker's leads and plug lie behind the printer, level with the arms' tips, so
    # the lid's way is swept: nothing of them in it, from home to 40 back)
    in_way = rb + bz + rocker_leads_local()[0] + rocker_plug() + head_leads_local()
    ahead = max(vol(lid_h.moved(Pos(0, -dy, 0)) & in_way) for dy in (0.0, 0.5, 2, 5, 10, 13, 20, 30, 40))
    notes.append(f"the lid: {2 * (hx - P.FIT):.1f} x {2 * (hz - P.FIT):.1f} in the {2 * hx:.1f} x {2 * hz:.1f} "
                 f"opening, its face {flush:+.2f} from the back face's, on the four ribs' ends over {sits:.0f} mm2; "
                 f"its hooks bent in, it comes straight off backwards with {worst:.3f} mm3 of the body in its way, "
                 f"free: nothing is fixed to it, and the rocker, its leads, its plug and the printer's leads "
                 f"have {ahead:.3f} mm3 in the lid's way, home to 40 back; "
                 f"each arm's room to bend in ({P.HOOK_PROUD - P.HOOK_FIT + 0.1:.1f}) has {worst_b:.3f} mm3 "
                 f"of the body in it all the way in")
    if abs(flush) > 0.01 or sits < 4 * 10 or worst > 0.01 or ahead > 0.001 or worst_b > 0.01:
        fails.append(f"the lid: its face {flush:+.2f} off the back face's, on the ribs over {sits:.0f} mm2, or "
                     f"going on and off it meets the body ({worst:.2f}), the rocker, its leads or its plug are "
                     f"in its way ({ahead:.3f} mm3), or an arm has no room to bend ({worst_b:.2f})")
    # the hooks: home, each presses its lip by the preload; pulled back unbent, each is held
    one = P.HOOK_W * P.HOOK_PROUD * P.HOOK_PRELOAD
    held, pulled = fastener_contacts(fails, "head lid hook", hooks, lid_h, body, 4,
                                      (0.5 * one, 1.5 * one), Pos(0, -0.5, 0), 0.1)
    crush = vol(lid_crush_ribs() & body)
    s_, k_, p_, pull, push, home = lid_snap_forces()
    notes.append(f"the lid's four snaps, the one hook (stage 21: HOOK_ARM {P.HOOK_ARM:g}, HOOK_T {P.HOOK_T:g}, "
                 f"HOOK_PROUD {P.HOOK_PROUD:g}, HOOK_W {P.HOOK_W:g}): home, the hooks press the ribs' lips "
                 f"{held:.3f} mm3 (the {P.HOOK_PRELOAD:g} preload, {4 * home:.1f} N pulling the lid onto the ribs' "
                 f"ends); pulled back 0.5 unbent, {pulled:.2f} mm3: held. Each arm bends "
                 f"{P.HOOK_PROUD - P.HOOK_FIT:.1f} past its lip, {100 * s_:.2f}% strain with the lip 0.1 tight (limit "
                 f"{100 * P.SNAP_STRAIN_MAX:.1f}%); it takes about {p_:.0f} N at its hook's near end ({k_:.0f} N/mm, "
                 f"its 45 degree underside and SNAP_E {P.SNAP_E / 1000:g} GPa [estimate]), so about {pull:.0f} N a "
                 f"hook to pull off (45 degree back faces, friction {P.SNAP_MU:g} [estimate]): {2 * pull:.0f} N for "
                 f"the bottom pair at the pry notch, {4 * pull:.0f} N pulled straight; {push:.0f} N a hook to push "
                 f"on ({P.HOOK_LEAD:g} degree lead-in), {4 * push:.0f} N in all; the crush ribs bite {crush:.3f} mm3")
    # the preload's bite: about 4 hooks x HOOK_W x HOOK_PROUD x the preload, the faces parallel
    bite = 4 * P.HOOK_W * P.HOOK_PROUD * P.HOOK_PRELOAD
    if not 0.5 * bite < held < 1.5 * bite or pulled < held + 0.1 or s_ > P.SNAP_STRAIN_MAX or crush < 0.001:
        fails.append(f"the lid's snaps: home they press {held:.3f} mm3, pulled back {pulled:.3f}, strain "
                     f"{100 * s_:.2f}%, or the crush ribs bite {crush:.3f} mm3")
    # the pry notch reaches past the lid's inside
    pn = pry_notch()
    reach = pn.bounding_box().max.Y - y_p
    notes.append(f"the pry notch: {P.LID_PRY[0]:g} wide and {P.LID_PRY[1]:g} deep under the lid's bottom edge, "
                 f"{reach:.1f} past its inside, for a coin or a fingernail")
    if reach < 1.0 or vol(pn & plain) > 0.001:
        fails.append(f"the pry notch: {reach:.1f} past the lid's inside, or in the lid")
    # the ribs and the arms clear of everything in the head
    q = printer_parts(bracket_back=off)
    ribs = snap_ribs()
    arms = lid_arms()
    drv = screwdriver_paths()
    things = [("the printer", printer_solid(pr) - pr["plugs"]), ("its plugs", pr["plugs"]), ("its leads", leads),
              ("the strip", strip), ("the brackets put on", q["brackets"] + q["screws"]),
              ("the printer screws' screwdriver paths", drv[0][0] + drv[1][0]),
              ("the rocker", rb), ("the rocker's leads", rocker_leads_local()[0]),
              ("the rocker's plug", rocker_plug())]
    for nm, sol, need in (("the ribs", ribs, 0.4), ("the lid's arms", arms, 0.3)):
        # (the volume of sol & p_ already catches a part inside the other; scb-vg28)
        gb = [(sol.distance_to(p_) if vol(sol & p_) < 0.01 else -1.0, what) for what, p_ in things]
        notes.append(f"{nm}, least gaps: " + ", ".join(f"{what} {v:.1f}" for v, what in gb))
        for v, what in gb:
            if v < need:
                fails.append(f"{nm} come {v:.2f} from {what} (need {need})")
    # the strip: one piece from the stem's riser round the head, in its
    # pocket with LED_CHANNEL_FIT, and in nothing else
    riser = led_stem_strip().moved(TILT.inverse())
    n = len((riser + strip).solids())
    end = Box(P.LED_STRIP_W - 0.02, P.LED_STRIP_T - 0.02, 0.2).moved(Pos(0, led_stem_y(), led_bend_z() + 0.1))
    miss = end.volume - vol(end & strip)
    notes.append(f"the LED strip: the stem's and the head's are {n} piece(s); the head's starts on the hand-over "
                 f"(y {led_y():.2f}), {miss:.3f} mm3 of its end off it")
    if n != 1 or miss > 0.001:
        fails.append(f"the LED strip: the stem's strip and the head's are {n} pieces, or the head's misses the "
                     f"hand-over ({miss:.3f} mm3)")
    for what, part in pieces:
        v = vol(strip & part)
        if v > 0.01:
            fails.append(f"the LED strip overlaps {what} by {v:.2f} mm3")
    f2 = P.LED_CHANNEL_FIT / 2
    free = max(vol(strip.moved(Pos(0, s_ * (f2 - 0.02), 0)) & body) for s_ in (-1, 1))
    held = vol(strip.moved(Pos(0, f2 + .05, 0)) & body)
    lift = vol(strip.moved(Pos(0, 0, .6)) & body)
    # The old rear hook trapped the lens. Test insertion from the rear
    # against the seat alone, before the strip is routed into the hairpin.
    loop = head_loop()
    seat = head_channel()
    entry = max(vol(loop.moved(Pos(0, -dy, 0)) & seat) for dy in (.5, 2.5, 5.0))
    notes.append(f"head F seat: rear insertion {entry:.3f} mm3 interference, "
                 f"free play {free:.3f}, front stop {held:.3f}, radial stop {lift:.3f} mm3")
    if free > .01 or entry > .01 or held < .01 or lift < .01:
        fails.append(f"head F seat: insertion {entry:.3f}, play {free:.3f}, stops {held:.3f}/{lift:.3f}")
    g0, _ = led_floor_gap()
    notes.append(f"the LED loop: round the head's inside from the hairpin to {-g0:.1f} left of the stem's axis, "
                 f"0.5 short of the socket's sleeve")
    # the hairpin's leg in its guide (stage 20, scb-dp1): clear of it by the
    # fit, held by it across and forward, the guide clear of everything else
    guide, k, y_s = hairpin_guide()
    guide &= head_inner()
    g_strip = clearance(strip, guide)
    held_x = min(vol(strip.moved(Pos(s_ * (f2 + 0.05), 0, 0)) & guide) for s_ in (-1, 1))
    held_y = vol(strip.moved(Pos(0, f2 + 0.05, 0)) & guide)
    # (the volume of guide & p_ already catches a part inside the other; scb-vg28)
    gb = [(-1.0 if vol(guide & p_) > 0.01 else guide.distance_to(p_), what) for what, p_ in (
        ("the printer", printer_solid(pr) - pr["plugs"]), ("its plugs", pr["plugs"]), ("its leads", leads),
        ("the rocker", rb + bz), ("the rocker's leads", rocker_leads_local()[0]),
        ("the rocker's plug", rocker_plug()), ("the head lid", lid_h))]
    bb = guide.bounding_box()
    notes.append(f"the hairpin's guide (scb-dp1): a slot {P.LED_STRIP_T + f2 * 2:.1f} wide on the floor, x "
                 f"{bb.min.X:.1f} to {bb.max.X:.1f}, its fins up to z {bb.max.Z:.1f} (the leg runs from "
                 f"{HEAD_Z0 + P.HEAD_WALL + 0.05 + P.LED_STRIP_T / 2 + P.LED_FLOOR_BEND_R:.1f} to {led_z_twist() + P.LED_TWIST_L:.1f}), "
                 f"its end at y {y_s:.2f}, its top 45 degrees (y + z = {k:.2f}); the strip {g_strip:.2f} from it, "
                 f"moved {f2 + 0.05:.2f} across {held_x:.2f} mm3 in it, forward {held_y:.2f}; least gaps: "
                 + ", ".join(f"{what} {v:.1f}" for v, what in gb))
    if g_strip < f2 - 0.01 or held_x < 0.01 or held_y < 0.01:
        fails.append(f"the hairpin's guide does not hold the leg with LED_CHANNEL_FIT: {g_strip:.2f} from it, "
                     f"{held_x:.2f} and {held_y:.2f} mm3 moved")
    for v, what in gb:
        if v < P.LED_GUIDE_CLEAR - 0.01:
            fails.append(f"the hairpin's guide comes {v:.2f} from {what} (need {P.LED_GUIDE_CLEAR})")
    # the leads: from the bore to the plugs, in nothing
    drivers = [d_ for d_, _ in screwdriver_paths()]
    for what, part in pieces + (("the LED strip", strip), ("the printer", printer_solid(pr) - pr["plugs"]),
                                ("the stem", stem()[0].moved(TILT.inverse())),
                                ("a screwdriver's path", drivers[0] + drivers[1])):
        v = vol(leads & part)
        if v > 0.01:
            fails.append(f"the printer's leads overlap {what} by {v:.2f} mm3")
    notes.append(f"the printer's leads: data ({bundle_d(5):.2f} round) and power ({bundle_d(2):.2f}), to the A4L "
                 f"manual's sockets (data x {P.PRN_SERIAL[0]:g}, {P.PRN_SERIAL[1]:g} up; power x {P.PRN_POWER[0]:g}, "
                 f"{P.PRN_POWER[1]:g} up), bends {P.WIRE_BEND_MIN} inside the head, {P.LEAD_SLACK:g} spare past "
                 f"the plugs to plug in outside the port; the strip's twist over {P.LED_TWIST_L:g}, its bends inside: "
                 + ", ".join(f"{name} {r:.2f}" for name, r in strip_bend_inside().items())
                 + f" (least {P.LED_BEND_MIN})")
    # nothing of the head in the stem, its spigot or the bore
    bore = bore_path(P.CABLE_BORE / 2).moved(TILT.inverse())
    for what, part in pieces:
        v = vol(bore & part)
        if v > 0.01:
            fails.append(f"{what} is in the stem's bore, {v:.2f} mm3")
    # the socket as it prints on its side: the top hook's ledge whole, the roofs where they are
    r_b = P.SPIGOT_R + P.FIT
    top_ = HEAD_Z0 + P.STEM_SPIGOT_L
    b2 = P.STEM_RELEASE[1]
    r1 = r_b + P.SNAP_HOOK + 0.19                  # stage 21: 0.3 under the cone floor
    lp = [(r_b + 0.01, groove_floor(top_, r_b + 0.01, b2)), (r1, groove_floor(top_, r1, b2))]
    lp = lp + [(x, z - 0.3) for x, z in reversed(lp)]
    ledge = revolve(make_face(Polyline(*[(x, 0, z) for x, z in lp], close=True)), Axis.Z, 360)
    held_ = vol(ledge & body) / vol(ledge - socket_cut(HEAD_Z0, P.STEM_SPIGOT_L, b2))   # as the mouth-down socket's (the key's slot out)
    notes.append(f"the head's socket prints on its side, -y up: its bore and groove roofed flat at their radius with "
                 f"35 degree ears, the bore round for the 1.0 under the groove, where the hooks' ledge is "
                 f"{100 * held_:.0f}% whole (the top hook sits 13 degrees off the top)")
    if held_ < 0.999:
        fails.append(f"the head's socket: the hooks' ledge under the groove is {100 * held_:.1f}% there")
    # the hand from behind, the lid off: the strip pressed into its pocket all round
    r, reach = P.HAND_FINGER[0] / 2, P.HAND_FINGER[1]
    missed, worst, n_pts = hand_reach(r, reach)
    stick, sworst, _ = hand_reach(P.HAND_STICK[0] / 2, P.HAND_STICK[1]) if missed else ([], 0.0, 0)
    left = [m_ for m_ in missed if m_ in stick]
    tool, tworst, _ = hand_reach(P.HAND_TOOL[0] / 2, P.HAND_TOOL[1]) if left else ([], 0.0, 0)
    left2 = [m_ for m_ in left if m_ in tool]
    notes.append(f"a {2 * r:g} finger in through the open back reaches the strip's pocket at {n_pts - len(missed)} of "
                 f"{n_pts} points, the furthest {worst:.0f} in from the back face; a {P.HAND_STICK[0]:g} stick (a "
                 f"pencil's end) reaches {len(missed) - len(left)} of the other {len(missed)}, {sworst:.0f} in; a "
                 f"{P.HAND_TOOL[0]:g} flat tool (a spudger, a fingernail) {len(left) - len(left2)} of the last "
                 f"{len(left)} (beside the lid's ribs), {tworst:.0f} in" + (f", but not {left2}" if left2 else ""))
    if left2:
        fails.append(f"the strip cannot be pressed into its pocket from behind at {left2} (x, z up)")
    # scb-2l3s: HEAD_ASSEMBLY clips the rocker in first; with it in, is the pocket still reached?
    with_rocker = hand_unreached(True)
    notes.append(f"the same with the rocker's body clipped in: {len(with_rocker)} points not reached"
                 + (f", {with_rocker}" if with_rocker else ""))
    i_press = next(i for i, t_ in enumerate(HEAD_ASSEMBLY) if "lower the strip into the open seat" in t_)
    i_clip = next(i for i, t_ in enumerate(HEAD_ASSEMBLY) if "clips snap" in t_)
    if with_rocker and i_clip < i_press:
        fails.append(f"HEAD_ASSEMBLY clips the rocker in (step {i_clip + 1}) before it presses the strip in "
                     f"(step {i_press + 1}), but with the rocker in the strip cannot be pressed at {with_rocker} (x, z up)")
    notes.append(f"the rocker is clipped in at step {i_clip + 1}, the strip pressed at step {i_press + 1}")
    # the cut list (scb-m2g1): each lead's whole length, from the paths above
    notes.append("leads to cut (mm, each group to its longest; the how-to prints these): " + "; ".join(
        f"{name} {cut} = " + " + ".join(f"{v:.0f} {part}" for part, v in parts)
        for name, (cut, parts) in lead_cut_list().items()))
    # the power rocker under the head's floor (stage 22, scb-s0v)
    f_, n_ = rocker_checks(body, lid_h)
    jf, jn = join_checks()
    return fails + f_ + jf, notes + n_ + jn
