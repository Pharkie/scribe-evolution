"""Scribe Evolution enclosure — stem halves."""
from __future__ import annotations

import params as P
from build123d import Axis, Box, Cone, Cylinder, Polyline, Pos, extrude, make_face, revolve
from cad_cache import fresh_shape
from cad_common import HEAD_Z0, PLATE_TOP, named
from cad_joints import bundle_d
from cad_stem import bore_path, led_stem_section, led_bend_z, led_stem_z0, mitred, socket_roof_apex, stem_plain
from cad_wiring import LEAD_AT


# ---------------------------------------------------------------- the stem's two halves (stage 25b, 25c)
# The seam, in the bore's frame (x across, +y the front, z up the bore); both halves print upright
# on the pole's foot, the seam plane vertical (scb-0fb3, Adam 13 Dec: "Upright"). The back half
# (y < SEAM_Y) has a rib inside the bore, a floor under a groove, and four snap arms standing in
# the groove (a finger along z, rooted on a post at its foot, free over a 0.4 slit); the front half
# has its rib and a tongue into the groove, notched over each arm's hook.
SEAM_ARM_L = 12.0           # each snap arm's free length along the seam (HOOK_ARM)
SEAM_ARM_AT = (46.0, 66.0, 90.0, 114.0)   # where each arm's root is, z up the bore (none across the tilt plane, 129.6)
SEAM_POST_L = 3.0           # the post an arm stands from, along z: its underside rises 45 degrees from the floor (scb-nsxb), so it
                            # needs the arm's 2.5 of reach (y 0.4 to 2.9)
SEAM_FLOOR_TOP = 0.5        # the groove's floor, y (the rib's floor is y -0.1 to 0.5: 0.6, a line and a half)
SEAM_ARM_Y = (1.0, 2.9)     # an arm's y: 0.5 over the floor (the guide's open gap, scb-nsxb), to the back half's seam face
SEAM_HOOK_H = 0.6           # the hook proud of the arm's outer face (x 4.1), 45 degree flanks both ways: 0.5 over the
                            # tongue's ledge, less 0.1 of float and 0.1 of print error, 0.3 held (scb-nsxb)
SEAM_HOOK_TIP = 0.2         # its flat tip along y (one layer): 2 x 0.6 + 0.2 keeps the hook's 1.4 span
SEAM_HOOK_Y0 = 1.45         # the hook's lowest flank starts here (y); its top ends at 2.85
SEAM_TIP_Y = 0.65           # the tongue's tip: 0.15 over the groove's floor, 0.8 under the notch's bottom (a thin wall under 0.8 otherwise)
SEAM_NOTCH_Y = (1.45, 3.2)  # the tongue's notch over the hook: 0.8 of tongue stays under it (the ledge)
SEAM_LEDGE_OVER = 0.1       # the ledge's extra thickness over the hook's top: as far as the hook's flank leaves it at the
                            # tongue's face (4.4 is 0.1 past the arm's), so the hook never meets it
SEAM_ARM_X = (3.1, 4.3)     # an arm's x (|x|): 1.2 thick, three lines; 0.6 off the LED backing's leg (x 2.5), the room
                            # to bend its hook's 0.6 inwards (was 2.9 to 4.1: 0.4 room, scb-nsxb)
SEAM_TONGUE_X = (4.4, 6.0)  # the tongue's x (|x|), 0.1 off the arm's face
SEAM_SLOT_X = 6.3           # the groove's outer wall (|x|)


def seam_z0():
    """Where the ribs start: 0.5 over where the socket's roof meets the bore."""
    return PLATE_TOP + P.STEM_SPIGOT_L + 0.5 + (P.SPIGOT_R + P.FIT - P.CABLE_BORE / 2) + 0.5


def seam_box(x0, x1, y0, y1, z0, z1):
    """A box in the bore's frame from x0 to x1 (either order), y0 to y1, z0 to z1."""
    return Box(abs(x1 - x0), y1 - y0, z1 - z0).moved(Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))


def seam_xz(sx, pts, y0, y1):
    """A prism along y from y0 to y1 on a polygon in (|x|, z), mirrored for sx -1."""
    prof = make_face(Polyline(*[(sx * x, y0, z) for x, z in pts], close=True))
    return extrude(prof, amount=y1 - y0, dir=(0, 1, 0))


def seam_hook(sx, za):
    """One arm's hook (bore frame): on the arm's outer face (|x| 4.1), at its
    tip, HOOK_W along the seam, a trapezoid in (x, y) with 45 degree flanks,
    its underside cut at 45 degrees too, so it prints upright without a ledge."""
    xo, w, h = SEAM_ARM_X[1], P.HOOK_W, SEAM_HOOK_H
    y0 = SEAM_HOOK_Y0
    pts = [(xo - 0.3, y0), (xo, y0), (xo + h, y0 + h), (xo + h, y0 + h + SEAM_HOOK_TIP), (xo, y0 + 2 * h + SEAM_HOOK_TIP),
           (xo - 0.3, y0 + 2 * h + SEAM_HOOK_TIP)]
    z1 = za + SEAM_ARM_L
    prof = make_face(Polyline(*[(sx * x, y, z1 - w) for x, y in pts], close=True))
    hook = extrude(prof, amount=w, dir=(0, 0, 1))
    wedge = seam_xz(sx, [(xo - 0.3, z1 - w), (xo, z1 - w), (xo + h, z1 - w + h), (xo + h, z1), (xo - 0.3, z1)], 0, 6)
    return hook & wedge


def seam_post(sx, za):
    """The post an arm stands from, SEAM_POST_L along z under za, from the floor (y 0.4, inside it) to the
    seam face. Its underside rises 45 degrees from the floor's face (y 0.5) outwards, so each layer is held
    by the one under it, not by a ledge 2.4 out held on one side (scb-nsxb)."""
    y0, y1 = SEAM_FLOOR_TOP - 0.1, SEAM_ARM_Y[1]
    zb = za - SEAM_POST_L
    pts = [(y0, zb), (SEAM_FLOOR_TOP, zb), (y1, zb + (y1 - SEAM_FLOOR_TOP)), (y1, za), (y0, za)]
    prof = make_face(Polyline(*[(SEAM_ARM_X[0] * sx, y, z) for y, z in pts], close=True))
    return extrude(prof, amount=SEAM_ARM_X[1] - SEAM_ARM_X[0], dir=(sx, 0, 0))


def seam_features():
    """The seam's pieces in the bore's frame, as prisms along the bore (mitred
    by the caller): (back_add, front_add). The back half: a rib 3.0 deep
    (y) under the seam, its groove (x 2.9 to 6.3, y 0.5 up) cut out, and in
    the groove four snap arms, each a finger 12 along z on a post, 0.4 over
    the floor, a hook at its tip. The front half: a rib 1.6 thick over the
    seam and a tongue into the groove, notched over each hook."""
    ys, f = P.SEAM_Y, P.SEAM_FIT / 2
    xi = P.SEAM_RIB_IN - 0.1
    z0, z1 = seam_z0(), HEAD_Z0 + P.STEM_SPIGOT_L
    back_add = front_add = None

    def add(a, b):
        return b if a is None else a + b
    for sx in (-1, 1):
        rib = seam_box(sx * xi, sx * 8.0, ys - f - P.SEAM_RIB_BACK, ys - f, z0, z1)   # floor under the groove 0.8 (y -0.3 to 0.5)
        rib -= seam_box(sx * (xi - 0.1), sx * SEAM_SLOT_X, SEAM_FLOOR_TOP, ys + 1, z0 - 1, z1 + 1)
        # the rib starts in mid-air over the bore: its underside leans 45 degrees up and inwards from the bore's wall
        rib -= seam_xz(sx, [(8.0, z0 - 1.0), (2.0, z0 - 1.0), (2.0, z0 + 3.1), (6.5, z0)], ys - f - 4.0, ys - f + 1)
        for za in SEAM_ARM_AT:
            rib += seam_box(sx * SEAM_ARM_X[0], sx * SEAM_ARM_X[1], SEAM_ARM_Y[0], SEAM_ARM_Y[1], za, za + SEAM_ARM_L)
            rib += seam_post(sx, za)
            rib += seam_hook(sx, za)
        back_add = add(back_add, rib)
        frib = seam_box(sx * xi, sx * 8.0, ys + f, ys + f + P.SEAM_RIB_FRONT, z0, z1)
        frib -= seam_xz(sx, [(8.0, z0 - 1.0), (2.0, z0 - 1.0), (2.0, z0 + 3.1), (6.5, z0)], ys + f - 1, ys + f + 4.0)
        front_add = add(front_add, frib)
        # H2 carries the flat backing. Two feet join it to the groove floors
        # clear of the moving arms. Rise inwards at 45 degrees from the ribs.
        z_start = led_stem_z0()
        end = led_bend_z() - .4
        y_stop = led_stem_section()[2] - P.LED_STRIP_T - P.LED_CHANNEL_FIT
        edge = P.LED_STRIP_W / 2
        shoulder = seam_box(sx * (edge - .9), sx * 3.4, -.3, .5, z_start, end)   # 0.8 thick as the rib's floor (it was 0.6, hidden by the arm's post until it moved out)
        leg = seam_box(sx * (edge - .9), sx * edge, .45, y_stop, z_start, end)
        panel = seam_box(-edge, edge, y_stop - 1, y_stop, z_start, end)
        side = shoulder + leg + panel
        side -= seam_xz(sx, [(-3, z_start - 1), (4, z_start - 1),
                             (-3, z_start + 6)], -1, 5)
        back_add = add(back_add, side)
        tongue = seam_box(sx * SEAM_TONGUE_X[0], sx * SEAM_TONGUE_X[1], SEAM_TIP_Y, ys + f + 0.01, z0, z1)
        tongue -= seam_xz(sx, [(8.0, z0 - 1.0), (2.0, z0 - 1.0), (2.0, z0 + 3.1), (6.5, z0)], SEAM_TIP_Y - 1, ys + f + 0.5)
        for za in SEAM_ARM_AT:
            zt = za + SEAM_ARM_L
            # the notch's roof leans 45 degrees (its outer side lower), so it prints upright
            x0, x1 = SEAM_ARM_X[1], SEAM_TONGUE_X[0] + 0.7
            tongue -= seam_xz(sx, [(x0, zt - P.HOOK_W - 0.3), (x1, zt - P.HOOK_W - 0.3), (x1, zt), (x0, zt)],
                              SEAM_NOTCH_Y[0], SEAM_NOTCH_Y[1])
            # over the hook the ledge is SEAM_LEDGE_OVER thicker: just 0.8, its corner under the roof read
            # 0.70 in the thin-wall scan, by where the scan's pixels fell (scb-e186)
            tongue -= seam_xz(sx, [(x0, zt), (x1, zt), (x0, zt + 0.8)], SEAM_NOTCH_Y[0] + SEAM_LEDGE_OVER,
                              SEAM_NOTCH_Y[1])
        front_add = add(front_add, tongue)
    return back_add, front_add


JAW_WALL = 1.1              # the cable channel's wall round a lane (two lines and a bit)
JAW_SIDE = 0.5              # room a side round the leads (the sofa panel's CABLE_SIDE)
JAW_MOUTH = 0.9             # the channel's mouth, narrower than a lead (WIRE_OD 1.1): pushed in past the jaws
JAW_Z = (44.0, HEAD_Z0 - 2.0)   # where the channels run up the bore: from where the leads are at rest (40) to
                            # under the top spigot, whose bore the head's leads leave by


def seam_jaws(filled):
    """The cable channel (stage 25c, scb-4zi; Adam 12 Dec, after the sofa panel's
    stem_cable_cut: "circular but with a gap ... jaws over the front that are
    narrower"): jaws on the existing lanes (LEAD_AT), cast in the back half
    against the bore's back wall, whole up the bore (a vertical wall prints
    upright with no overhang). The data's five leads in a round channel with
    its mouth towards the bore's middle (+x), the power's two and the rocker's
    two in a stadium pair, its mouth towards the middle (-x): each leads
    JAW_SIDE clear and a mouth of JAW_MOUTH, so they are pushed in sideways
    past the jaws, rocker's first. Returns the solid, bore frame, clipped to
    the stem (filled), to join the back half's rib."""
    z0, z1 = JAW_Z
    h = z1 - z0 + 2.0
    zc = (z0 + z1) / 2

    def cyl(x, y, r):
        return Cylinder(r, h).moved(Pos(x, y, zc))

    def box(xa, xb, ya, yb):
        return seam_box(xa, xb, ya, yb, z0 - 1.0, z1 + 1.0)
    out = None
    dx, dy = LEAD_AT["data"]
    ri = bundle_d(5) / 2 + 0.2 + JAW_SIDE
    ro = ri + JAW_WALL
    d = cyl(dx, dy, ro) - cyl(dx, dy, ri) - box(dx, dx + ro + 1.0, dy - JAW_MOUTH / 2, dy + JAW_MOUTH / 2)
    d += box(dx - 0.6, dx + 0.6, -12.0, dy - ro + 0.6)                 # its web to the wall
    out = d
    r_w = P.WIRE_OD / 2 + JAW_SIDE
    pair = []
    for lane in ("power", "rocker"):
        lx, ly = LEAD_AT[lane]
        pair.append((lx, ly + 0.6, ly - 0.6))
    def stadium(r, grow=0.0):
        sh = None
        for lx, ya, yb in pair:
            q = cyl(lx, ya, r + grow) + cyl(lx, yb, r + grow) + box(lx - r - grow, lx + r + grow, yb, ya)
            sh = q if sh is None else sh + q
        return sh
    p = stadium(r_w + JAW_WALL) - stadium(r_w)
    px, py = LEAD_AT["power"]
    p -= box(px - r_w - JAW_WALL - 1.0, px, py - JAW_MOUTH / 2, py + JAW_MOUTH / 2)
    rx, ry = LEAD_AT["rocker"]
    p += box(rx - 0.8, rx + 0.8, -12.0, ry - 0.6 - r_w - JAW_WALL + 0.6)  # the rocker's web to the wall
    p += box(px - 0.8, px + 0.8, -12.0, py - 0.6 - r_w - JAW_WALL + 0.6)  # the power's
    out += p
    # the jaws start in mid-air: their underside is a cone, 34 degrees (the most a layer allows; flatter than 45, so a chamfer's thin edge lasts under 3 layers), rising from the bore's wall inwards (every
    # point is held by one nearer the wall, so no island, as a plane across would leave at each mouth's lip)
    zb = z0 - 1.0
    cone = revolve(make_face(Polyline((0, 0, zb - 1.0), (8.0, 0, zb - 1.0), (8.0, 0, zb - 0.35), (0, 0, zb + 5.1),
                                      close=True)), Axis.Z, 360)
    out -= cone
    out &= box(-30.0, 30.0, -30.0, SEAM_FLOOR_TOP)         # no higher than the groove's floor: the tongue's tip is 0.4 over it
    return mitred(out, z0 - 1.0) & filled


def split_halves(s):
    """The whole stem s split along the seam (stem_halves): (front, back), with
    the seam's ribs, tongue, snaps and the cable channel."""
    z_lo = PLATE_TOP - 1
    filled = s + bore_path(P.CABLE_BORE / 2)
    back_add, front_add = seam_features()
    f = P.SEAM_FIT / 2
    ys = P.SEAM_Y
    front_sp = mitred(seam_box(-30, 30, ys + f, ys + 30, z_lo, 300), z_lo)
    back_sp = mitred(seam_box(-30, 30, ys - 30, ys - f, z_lo, 300), z_lo)
    front = (s & front_sp) + (mitred(front_add, z_lo) & filled)
    back = (s & back_sp) + (mitred(back_add, z_lo) & filled) + seam_jaws(filled)
    return front, back


@fresh_shape
def stem_halves():
    """The stem in two halves, front and back, split along the seam plane
    y = SEAM_Y (stage 25b, scb-4zi; Adam 13 Dec: a seam on the sides, ribs
    inside the bore, the neck's outside stays 18.6): [front (H1), back (H2)].
    The ribs, tongue, groove, snap arms and hooks follow the bore round its
    bend at the tilt plane (mitred). Both print upright on the pole's foot
    (scb-0fb3), as the whole stem did."""
    if P.STEM_FOOT != "today":                 # scb-ft4s
        from cad_stem_options import option_halves
        return option_halves(P.STEM_FOOT)
    s = stem_plain(True)[0]
    front, back = split_halves(s)
    # The socket's key slot (x 10.7 to 12.5, y -2.2 to 2.2, up to z_slot) comes within 0.7 of the seam, a wall
    # thinner than a print line pair. Opening it to the seam left its flat ceiling held on two adjacent sides
    # only, a cantilever when H2 prints alone (scb-7bfa). So the slot stays closed, as in the whole stem, and
    # its end wall takes the seam's gap up to 0.1 short of H1's face, 0.8 thick. Only this wall, so the
    # key's fit is untouched.
    z_slot = PLATE_TOP + P.STEM_SPIGOT_L + 0.5 - 0.01
    r = P.SPIGOT_R + P.FIT
    f, ys = P.SEAM_FIT / 2, P.SEAM_Y
    wall = seam_box(r - 0.4, r + 1.7, ys - f - 0.2, ys - f + 0.1, PLATE_TOP - 1, z_slot) & s
    back += wall
    return [named(front, "Stem front half (H1)", "white"), named(back, "Stem back half (H2)", "white")]


def seam_checks():
    """The stem halves' seam snaps (scb-nsxb), each hook on its own, never a sum: the halves apart
    at home; each hook's overlap with its tongue's ledge, less the front half's float (the gap
    between tongue and arm) and SEAM_PRINT_ERR, at least HOOK_HELD; the slit under each arm at
    least SEAM_SLIT_MIN; each arm's room to bend inwards, its strain going in and the notch's
    room round the hook."""
    from cad_common import vol
    fails, notes = [], []
    front, back = stem_halves()
    v = vol(front & back)
    notes.append(f"stem halves: {v:.3f} mm3 shared at home")
    if v > 0.01:
        fails.append(f"stem halves overlap {v:.2f} mm3 at home")
    pe = P.SEAM_PRINT_ERR

    def reach(shape, sx):
        """The |x| span of shape (None when empty)."""
        if shape is None or vol(shape) < 1e-6:
            return None
        bb = shape.bounding_box()
        a, b = sx * bb.min.X, sx * bb.max.X
        return min(a, b), max(a, b)
    worst = None
    for sx in (-1, 1):
        for za in SEAM_ARM_AT:
            zt = za + SEAM_ARM_L
            where = f"{'+' if sx > 0 else '-'}x arm at z {za:g}"
            hook = reach(back & seam_box(sx * (SEAM_ARM_X[1] + 0.05), sx * (SEAM_TONGUE_X[1] + 0.2), 1.3, 3.0, zt - 3.05, zt + 0.05), sx)
            ledge = reach(front & seam_box(sx * (SEAM_ARM_X[1] - 0.2), sx * (SEAM_TONGUE_X[1] + 0.2), 0.7, 1.4, zt - 3.0, zt), sx)
            arm = reach(back & seam_box(sx * (SEAM_ARM_X[0] - 0.4), sx * (SEAM_ARM_X[1] + 0.05), 1.0, 2.8, za + 1.0, za + 4.0), sx)
            notch = reach(front & seam_box(sx * (SEAM_ARM_X[1] + 0.05), sx * 7.0, 1.5, 3.0, zt - 3.0, zt - 0.5), sx)
            if None in (hook, ledge, arm, notch):
                fails.append(f"seam snap, {where}: hook, ledge, arm or notch not found")
                continue
            over = hook[1] - ledge[0]
            play = ledge[0] - arm[1]
            held = over - play - pe
            worst = held if worst is None else min(worst, held)
            if held < P.HOOK_HELD - 1e-6:
                fails.append(f"seam snap, {where}: its hook holds {held:.2f} after {play:.2f} of play and {pe:g} of "
                             f"print error ({over:.2f} overlap), need {P.HOOK_HELD:g}")
            beside = notch[0] - hook[1] - play
            if beside < pe - 1e-6:
                fails.append(f"seam snap, {where}: the notch is {beside:.2f} clear of its hook after the play (need {pe:g})")
            slit = SEAM_ARM_Y[0] - SEAM_FLOOR_TOP
            under = vol(back & seam_box(sx * SEAM_ARM_X[0], sx * SEAM_ARM_X[1], SEAM_FLOOR_TOP + 0.01,
                                        SEAM_ARM_Y[0] - 0.01, za, za + SEAM_ARM_L))
            if slit < P.SEAM_SLIT_MIN - 1e-6 or under > 0.01:
                fails.append(f"seam snap, {where}: {slit:.2f} of slit under the arm ({under:.2f} mm3 in it), need {P.SEAM_SLIT_MIN:g}")
            bend = over + pe
            in_way = vol(back & seam_box(sx * (SEAM_ARM_X[0] - bend), sx * SEAM_ARM_X[0], SEAM_ARM_Y[0], SEAM_ARM_Y[1],
                                         za, za + SEAM_ARM_L))
            if in_way > 0.01:
                fails.append(f"seam snap, {where}: {in_way:.2f} mm3 in the way of its {bend:.2f} bend inwards")
            strain = 1.5 * (SEAM_ARM_X[1] - SEAM_ARM_X[0]) * bend / (SEAM_ARM_L - P.HOOK_W) ** 2
            if strain > P.SNAP_STRAIN_MAX:
                fails.append(f"seam snap, {where}: strain {100 * strain:.2f}% going in (limit {100 * P.SNAP_STRAIN_MAX:.1f}%)")
    notes.append(f"stem seam snaps: eight hooks each judged alone; the weakest holds {worst:.2f} (need {P.HOOK_HELD:g}); "
                 f"slit {SEAM_ARM_Y[0] - SEAM_FLOOR_TOP:.2f} under each arm (need {P.SEAM_SLIT_MIN:g})")
    return fails, notes
