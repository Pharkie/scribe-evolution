"""Scribe Evolution enclosure — plate."""
from __future__ import annotations

import params as P
import math
from build123d import (
    Axis, Box, Cone, Cylinder, Line, Plane, Polyline, Pos, Rot, ThreePointArc, Wire, extrude, make_face,
    revolve,
)
from cad_arrows import cut_arrows
from cad_base import CORBEL_ANGLES, ell_r, oval, plate_cavity, plate_outline, strip_path
from cad_cache import fresh_shape
from cad_common import PLATE_BOT, PLATE_TOP, RIM_Z, WALL, cap_frame, ell_ab, named


# ---------------------------------------------------------------- the switch plate
def stab_hole(x, y, t, z0):
    """The sofa's Gateron stabiliser cutout (main opening, wire slot, wedge
    notches), each edge MX_HOLE_FIT / 2 out. Local frame, y + away from the wire."""
    F = P.MX_HOLE_FIT
    sw, sr = P.STAB_SLOT
    lw, l0, l1 = P.STAB_LUG
    c = Box(P.STAB_W + F, P.STAB_N + P.STAB_S + F, t).moved(Pos(x, y + (P.STAB_N - P.STAB_S) / 2, z0 + t / 2))
    c += Box(sw + F, sr - P.STAB_S + F / 2, t).moved(Pos(x, y - (sr + P.STAB_S) / 2 - F / 4, z0 + t / 2))
    c += Box(lw + F, l1 - l0 + F, t).moved(Pos(x, y + (l0 + l1) / 2, z0 + t / 2))
    return c


def key_cutouts(k, t, z0):
    """One key's MX hole, two stabiliser cutouts and the wire's slot, world frame."""
    F = P.MX_HOLE_FIT
    o = P.STAB_OFFSET_2U
    S = P.MX_SWITCH_FIT                    # the switch hole's own fit (8 Dec test print)
    c = Box(P.MX_HOLE + S, P.MX_HOLE + S, t).moved(Pos(0, P.SW_R, z0 + t / 2))
    for s in (-1, 1):
        c += stab_hole(s * o, P.SW_R, t, z0)
    c += Box(2 * o, P.STAB_CHANNEL + F, t).moved(Pos(0, P.SW_R, z0 + t / 2))
    return c.moved(cap_frame(k))


def plate_collar(z0, socket=False):
    """Joint F only (scb-ln4). Keep the underside flat for printing and the
    switches on their original 1.5 web. The foot still seats on the plate
    outside the collar. Offset its 45 degree entry by FIT normal to the
    slope, continuing past the bed and into the socket to avoid a ledge."""
    h = P.PLATE_COLLAR_H
    rim = P.SPIGOT_R + P.PLATE_COLLAR_LAND + h
    # A sharp corner here just moves the bending notch out to the plate.
    # The blend centre is one radius above the plate and one off the slope.
    blend = P.PLATE_COLLAR_BLEND
    toe = rim + (math.sqrt(2) - 1) * blend
    if socket:
        # Clear even the toe with a straight, printable 45 degree roof.
        rim = toe + math.sqrt(2) * P.FIT
        h = rim - P.SPIGOT_R
        return Cone(rim + P.FIT, P.SPIGOT_R, h + P.FIT).moved(Pos(0, 0, z0 + (h - P.FIT) / 2))

    def at(t):
        return (toe - blend * math.sin(t), 0, z0 + blend * (1 - math.cos(t)))

    top = (rim - h, 0, z0 + h)
    axis = (0, 0, z0)
    profile = Wire([Line(axis, at(0)), ThreePointArc(at(0), at(math.pi / 8), at(math.pi / 4)),
                    Line(at(math.pi / 4), top), Line(top, (0, 0, z0 + h)), Line((0, 0, z0 + h), axis)])
    return revolve(make_face(profile), Axis.Z)


def plate_margins():
    """For each key: the least plate between its cutouts (MX hole, both
    stabilisers' openings and the wire's slot) and the plate's edge, and the
    least past the MX hole alone."""
    edge = (Plane.XY.offset(PLATE_TOP) * oval(*plate_outline())).wires()[0]
    S = P.MX_SWITCH_FIT
    out = []
    for k in range(4):
        mx = Box(P.MX_HOLE + S, P.MX_HOLE + S, 1.0).moved(Pos(0, P.SW_R, PLATE_TOP)).moved(cap_frame(k))
        # (distance to an edge, a wire: no solid to lie inside, so plain distance_to is exact; scb-vg28)
        out.append((key_cutouts(k, 1.0, PLATE_TOP - 0.5).distance_to(edge), mx.distance_to(edge)))
    return out


def beam(a, t, height, y, n=600):
    """A snap arm as a cantilever, t thick, height(s) tall s from its root,
    bent y at a from its root by a load there (stage 21, scb-fa4): (its
    stiffness there N/mm, the force N, the most strain along it). E SNAP_E.
    The load is where the catch bears going in: the hook's near end, as the
    hook runs along the arm and the catch covers it, so the hook's near end
    must clear the catch first."""
    ds = a / n
    ss = [(i + 0.5) * ds for i in range(n)]
    c = sum((a - s) ** 2 / (P.SNAP_E * height(s) * t ** 3 / 12) * ds for s in ss)
    k = 1 / c
    f = k * y
    return k, f, max(6 * f * (a - s) / (P.SNAP_E * height(s) * t * t) for s in [0.0] + ss)


def slide(deg, mu=None, back=False):
    """The force along the push, per N the arm presses square to its face, on
    a face deg from the push (stage 21): pushing past it, (tan + mu) / (1 - mu
    tan); with back, the push it gives back when the arm springs home over it,
    (tan - mu) / (1 + mu tan). Square (90) never slides: None."""
    mu = P.SNAP_MU if mu is None else mu
    t = math.tan(math.radians(deg))
    if back:
        return (t - mu) / (1 + mu * t)
    return None if mu * t >= 1 else (t + mu) / (1 - mu * t)


def stem_hook_span():
    """The stem's hook along its arm (stage 21): (its near end, its far end)
    from the arm's root, flush with the tip (until stage 21 its middle was 1.2
    back, its near end 6.2 out)."""
    return P.SNAP_ARC - P.STEM_HOOK_W, P.SNAP_ARC


def snap_strain():
    """Most strain in a stem snap arm going in, with the socket printed 0.1
    tight: beam() bent SNAP_HOOK - FIT + 0.1 at the hook's near end, the arm
    taller towards its root (its 45 degree underside). Until stage 21 this
    was 1.5 t y / L^2 over SNAP_ARC, the arm's whole length, which said 1.79%
    where its hook's near end, 6.2 out, made it 2.00% (scb-fa4); the hook is
    flush with the tip now."""
    return beam(stem_hook_span()[0], P.SNAP_T, lambda s: P.SNAP_H + P.SNAP_ARC - s,
                P.SNAP_HOOK - P.FIT + 0.1)[2]


def stop_ribs():
    """The hard stop (stage 11): an arc of rib on the plate under each cap's
    outer edge, up to the rim's height, which the caps no longer reach inside
    the lip. Its ends stay STOP_RIB[2] from each split's line, clear of the
    plate's snap arms (stage 21; until then its screws)."""
    w, inset, end = P.STOP_RIB
    r_o = P.BTN_R_OUT - inset
    h = RIM_Z - PLATE_TOP
    ring = Cylinder(r_o, h).moved(Pos(0, 0, PLATE_TOP + h / 2)) - Cylinder(r_o - w, h + 2).moved(Pos(0, 0, PLATE_TOP + h / 2))
    for ang in (0, 90):
        ring -= Box(2 * end, 200, h + 2).moved(Rot(0, 0, ang + P.SPLIT_TURN)).moved(Pos(0, 0, PLATE_TOP + h / 2))
    return ring


def tongue_angles():
    """The plate's two back tongues (scb-gz3): either side of the back split."""
    back = 270.0 + P.SPLIT_TURN
    return back - P.PLATE_TONGUE_SPREAD, back + P.PLATE_TONGUE_SPREAD


def plate_tongues(grow=0.0, below=0.0):
    """The tongues on the plate's back edge, from 1.0 inside it out PLATE_TONGUE
    past it, from its underside up PLATE_TONGUE's thickness; grown by grow
    all round and by below more underneath (the slots: plate_slots)."""
    w, reach, t = P.PLATE_TONGUE
    out = None
    for ang in tongue_angles():
        r = ell_r(plate_outline(), math.radians(ang))
        r0, r1 = r - 1.0, r + reach + grow
        z0 = PLATE_BOT - grow - below
        b = Box(r1 - r0, w + 2 * grow, t + 2 * grow + below).moved(
            Pos((r0 + r1) / 2, 0, z0 + (t + 2 * grow + below) / 2)).moved(Rot(0, 0, ang))
        out = b if out is None else out + b
    return out


def plate_slots():
    """The base wall's slots for the plate's tongues: FIT round each tongue,
    PLATE_TONGUE_DROP under it. Their ceilings are flat, held at both ends and
    at the back (a bridge, 6.4 x 0.9)."""
    return plate_tongues(P.FIT, P.PLATE_TONGUE_DROP - P.FIT)


def plate_tongues_fitted():
    """scb-q3s: the slots point apart, but both tongues enter straight
    back. Ease only each outboard tip 45 degrees in plan (scb-zhb6).
    Keep the root, height and original rectangular slots unchanged."""
    w, reach, t = P.PLATE_TONGUE
    lead = reach / 2
    tongues = plate_tongues()
    for side, angle in zip((-1, 1), tongue_angles()):
        tip = ell_r(plate_outline(), math.radians(angle)) + reach
        corner = make_face(Polyline((tip - lead, side * w / 2), (tip + lead, side * (w / 2 - 2 * lead)),
                                    (tip + lead, side * (w / 2 + lead)), (tip - lead, side * (w / 2 + lead)),
                                    close=True))
        cut = extrude(Plane.XY.offset(PLATE_BOT - 1) * corner, t + 2)
        tongues -= cut.moved(Rot(0, 0, angle))
    return tongues


def plate_hinge():
    """Pivot and basis shared by the solid checks and the viewer."""
    back = 270.0 + P.SPLIT_TURN
    a = tongue_angles()[0]
    r = ell_r(plate_cavity(), math.radians(a)) * math.cos(math.radians(P.PLATE_TONGUE_SPREAD))
    return Pos(r * math.cos(math.radians(back)), r * math.sin(math.radians(back)), PLATE_BOT), Rot(0, 0, back + 90)


def plate_tilt_location(deg):
    c, ax = plate_hinge()
    return c * ax * Rot(deg, 0, 0) * ax.inverse() * c.inverse()


def plate_tilt(part, deg):
    """part turned deg about the line the plate tilts in on (scb-gz3): along
    the back, where the tongues' roots meet the base wall, at the plate's
    underside; positive lifts the front."""
    return part.moved(plate_tilt_location(deg))


def plate_hook_sizes():
    """The plate's snaps (stage 21, scb-aeh): (r_c, the base's catches' face,
    PLATE_CATCH_R; a_out, the arms' outer face, HOOK_FIT inside it; z_h, the
    hooks' square tops; z_c, the lintels' undersides, PLATE_LINTEL_Z,
    HOOK_FIT over them)."""
    z_c = P.PLATE_LINTEL_Z
    return P.PLATE_CATCH_R, P.PLATE_CATCH_R - P.HOOK_FIT, z_c - P.HOOK_FIT, z_c


def plate_hook_at():
    """Each of the plate's six snaps (stage 21): (its corbel's split, degrees;
    its side, -1 or 1; then radians round the axis, along the arm's outer
    face: the hook's middle, the arm's tip, towards the split, its root, its
    post's far end). Two at each corbel, tip to tip either side of the split,
    PLATE_HOOK_GAP of the base's cheek between their windows; each hook HOOK_W
    flush with its tip."""
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    u = 1.0 / a_out
    out = []
    for ang in CORBEL_ANGLES:
        s0 = math.radians(ang)
        for sd in (-1, 1):
            mid = s0 + sd * (P.PLATE_HOOK_GAP / 2 + P.FIT + P.HOOK_W / 2) * u
            tip = mid - sd * P.HOOK_W / 2 * u
            root = tip + sd * P.HOOK_ARM * u
            out.append((ang, sd, mid, tip, root, root + sd * P.HOOK_POST * u))
    return out


def plate_hook(mid):
    """One of the plate's hooks at polar angle mid: the one hook on the arm's
    outer face, its top square (HOOK_BACK 90 for the plate), its lead-in
    below, as the plate goes down."""
    from cad_head_lid import hook_profile
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    prof = hook_profile(a_out, -z_h, back=90.0)
    prof = [prof[0]] + prof[2:]                   # square: no corner on the arm's face
    hk = extrude(make_face(Polyline(*[(r, 0, -y) for r, y in prof], close=True)), amount=P.HOOK_W / 2,
                 both=True, dir=(0, 1, 0))
    return hk.moved(Rot(0, 0, math.degrees(mid)))


def plate_arms(hooks=True):
    """The plate's six snap arms (stage 21, scb-aeh): each the one hook's arm,
    HOOK_T thick, its outer face HOOK_FIT inside the catch's, standing on the
    bed (the plate's underside) to PLATE_ARM_TOP, HOOK_ARM from its root to
    its tip, and on HOOK_POST past its root on the plate."""
    from cad_lid import arc_band
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    out = None
    for ang, sd, mid, tip, root, post in plate_hook_at():
        arm = arc_band(post, tip, a_out - P.HOOK_T, a_out, PLATE_BOT, P.PLATE_ARM_TOP)
        if hooks:
            arm += plate_hook(mid)
        out = arm if out is None else out + arm
    return out


def plate_hooks_only():
    """The plate's six hooks alone, off their arms (stage 21)."""
    return plate_arms() - plate_arms(hooks=False)


def plate_arm_slots():
    """The plate cut away round each corbel's two arms (stage 21): from root
    to root across the split, HOOK_ROOM inside the arms and out past the
    plate's edge, through the plate."""
    from cad_lid import arc_band
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    out = None
    for ang in CORBEL_ANGLES:
        ends = [root for a_, sd, mid, tip, root, post in plate_hook_at() if a_ == ang]
        sl = arc_band(min(ends), max(ends), a_out - P.HOOK_T - P.HOOK_ROOM, 60.0, PLATE_BOT - 1, PLATE_TOP + 1)
        out = sl if out is None else out + sl
    return out


def plate_catch_span(ang):
    """A plate catch's half-width round its split, radians at PLATE_CATCH_R."""
    return (P.PLATE_HOOK_GAP / 2 + 2 * P.FIT + P.HOOK_W + P.PLATE_CHEEK) / P.PLATE_CATCH_R


def plate_catches():
    """The base's catches for the plate's hooks (stage 21, scb-aeh): at each
    corbel's split a block on the wall's inside, from PLATE_CATCH_R out to
    the wall, up PLATE_LINTEL over the lintels' underside z_c; in it a window
    for each hook, FIT round it along the wall, under its lintel: a bridge
    between the cheeks. Each block leaves the strip's way in (strip_path, to
    1.0 over the plate's underside) and rises from the wall at 45 degrees,
    so none of it starts in mid-air; at the sides it stands on the wall's
    top under the plate, at the front (where the wall under the plate is
    further out) on its 45 degree underside."""
    from cad_lid import arc_band, wall_r
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    top = z_c + P.PLATE_LINTEL
    z_s = PLATE_BOT + 1.0                       # the strip's way in, to here
    out = None
    for ang in CORBEL_ANGLES:
        s0, hw = math.radians(ang), plate_catch_span(ang)
        phis = [s0 + k * hw / 4 for k in range(-4, 5)]
        R = max(ell_r(plate_cavity(), f) for f in phis) + 0.5
        blk = arc_band(s0 - hw, s0 + hw, r_c, R, PLATE_BOT, top)
        # the wall under the plate, or the strip's way in past it, whichever is further out
        w_b = max(max(wall_r(PLATE_BOT - 0.3, f), ell_r(ell_ab(z_s), f) - (WALL - 0.3)) for f in phis) + 0.05
        if w_b > r_c:
            H = w_b - r_c + 1.0
            blk -= Cylinder(w_b, z_s - PLATE_BOT + 2).moved(Pos(0, 0, (z_s + PLATE_BOT - 2) / 2))
            blk -= Cone(w_b, w_b - H, H).moved(Pos(0, 0, z_s + H / 2))
        for a_, sd, mid, tip, root, post in plate_hook_at():
            if a_ == ang:
                d = (P.HOOK_W / 2 + P.FIT) / a_out
                blk -= arc_band(mid - d, mid + d, r_c - 1.0, R - 0.5, PLATE_BOT - 1, z_c)
        out = blk if out is None else out + blk
    return out - strip_path()


@fresh_shape
def plate(with_arrows=True):
    """The switch plate; without arrows, none cut in (joint F's test piece
    cuts its own, so C's is not on it)."""
    if P.STEM_FOOT != "today":                 # scb-ft4s
        from cad_stem_options import option_plate
        return [named(option_plate(P.STEM_FOOT, with_arrows), "Switch plate with stem foot", "plate")]
    from cad_joints import spigot
    p = plate_with(spigot(PLATE_TOP, P.STEM_SPIGOT_L, back=P.STEM_RELEASE[0], collar=True))
    if with_arrows:
        p = cut_arrows(p, "plate")                 # stage 23 (scb-6cl): C's and F's
    return [named(p, "Switch plate with stem spigot", "plate")]


def plate_with(joint):
    """The switch plate without arrows, joint (the stem's side of it) on top."""
    p = extrude(Plane.XY.offset(PLATE_BOT) * oval(*plate_outline()), P.PLATE_CLIP_T)
    p += plate_tongues_fitted()
    p -= Cylinder(P.CABLE_BORE / 2, 10).moved(Pos(0, 0, PLATE_TOP))
    for k in range(4):
        p -= key_cutouts(k, 4, PLATE_BOT - 1)
    p += joint
    p += stop_ribs()
    return p - plate_arm_slots() + plate_arms()    # stage 21 (scb-aeh): its snaps, where its screws were
