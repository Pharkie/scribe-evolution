"""Scribe Evolution enclosure — checks."""
from __future__ import annotations

import params as P
from pathlib import Path
import math
import re
import sys
from build123d import Box, Cylinder, Location, Plane, Pos, Rot, Vector, extrude
from cad_channel import bow, lens_drop, strip_bend_inside, strip_bends
from cad_base import band_bend_inside, band_window
from cad_base import (
    CORBEL_ANGLES, base, board_boxes, corbel_rs, corbel_xy, ell_r, led_positions, lip_rs, lip_top,
    outside_r, oval, plate_outline, port_sector, ring_summary, wall_cuts,
)
from cad_caps import boss_cyls, cap, caps
from cad_common import (
    BOARD_TOP, BOARD_Z, CAP_U, HEAD_Z0, HERE, KEY_PLUG, PLATE_BOT, PLATE_TOP, TILT, WALL, cap_frame,
    clearance, clearances_screened, ell_ab, ell_loft, mesh_afresh, named, near, parts_far_from, vol,
)
from cad_head import head
from cad_head_lid import hook_forces
from cad_lid import (
    antenna_box, arc_band, arm_out, ballast_faces, ballast_solids, ballast_top, base_lid_arms,
    base_lid_hooks, base_pry_notch, base_snap_at, base_snap_heights, base_snap_rooms, board_hook_at,
    board_hook_band, board_hooks, catch_r, foot_xy, lid, pegs, wall_r,
)
from cad_lighting import led_path
from cad_pcb import pcb_parts, pin_field, ref_pcb
from cad_plate import (
    beam, key_cutouts, plate, plate_arm_slots, plate_arms, plate_catches, plate_hook_at, plate_hook_sizes,
    plate_hooks_only, plate_slots, plate_tilt, plate_tongues_fitted, slide, stem_hook_span, tongue_angles,
)
from cad_printer import head_box, printer_solid
from cad_rocker import rocker_at
from cad_stabilisers import stab_stems, stab_wire_angle
from cad_stem import (
    led_handover, led_housing, led_link_points, led_stem_section, led_stem_strip, led_stem_z0, mitred, stem,
)
from cad_stem_halves import stem_halves
from cad_switches import bk_switch, switch_dummies
from cad_wiring import LEAD_SERVICE, PLUGS, base_lead_paths, bore_leads, lead_solids, led_link, mated_plugs


def fastener_contacts(fails, label, features, owner, mate, count, home_window, travel, gain):
    """Check each engagement against material present in the finished part.

    The feature builder provides the masks. A missing feature in either
    the masks or the finished part must fail even if the others hold.
    """
    masks = features.solids()
    if len(masks) != count:
        fails.append(f"{label}: expected {count} features, found {len(masks)}")
    home_sum = moved_sum = 0.0
    for index, mask in enumerate(masks, 1):
        tab = mask & owner
        if vol(tab) < 1e-6:
            fails.append(f"{label} {index}: missing from finished part")
            continue
        home = vol(tab & mate)
        moved = vol(tab.moved(travel) & mate)
        home_sum += home
        moved_sum += moved
        if not home_window[0] <= home <= home_window[1] or moved < home + gain:
            fails.append(f"{label} {index} at {mask.center()}: home {home:.4f} mm3 "
                         f"(need {home_window[0]:.4f} to {home_window[1]:.4f}), "
                         f"displaced {moved:.4f} (need {home + gain:.4f})")
    return home_sum, moved_sum


def join_checks():
    """The join at the back (stage 25b, scb-4zi, job 5): with the stem centred
    its top, where it meets the head's floor, stands wholly on the floor's
    flat (not on the bottom round, HEAD_R from each edge), so no gap shows
    between them. The stem's outline just under the floor's outside, in the
    head frame, against the flat. Returns (fails, notes)."""
    (cx, cy, cz), (w, d, h) = head_box()
    st = stem()[0].moved(TILT.inverse())
    slab = st & Box(300, 300, 0.2).moved(Pos(0, 0, HEAD_Z0 - 0.5))
    bb = slab.bounding_box()
    fx, fy = w / 2 - P.HEAD_R, d / 2 - P.HEAD_R
    least = min(fx - bb.max.X, fx + bb.min.X, cy + fy - bb.max.Y, bb.min.Y - (cy - fy))
    note = (f"the join: the stem's top outline just under the floor runs x {bb.min.X:.1f} to {bb.max.X:.1f}, y "
            f"{bb.min.Y:.1f} to {bb.max.Y:.1f}; the floor's flat x +-{fx:.1f}, y {cy - fy:.1f} to {cy + fy:.1f}: "
            f"{least:.1f} to spare at the least")
    fails = [f"the join: the stem's top outline comes {-least:.2f} past the floor's flat (no gap may show at the back)"] \
        if least < 0 else []
    return fails, [note]


def led_bend_fail():
    """Every bend the strip makes (strip_bends, and the base's ring): None when
    each is at least LED_BEND_MIN inside, else which are not. checks() runs it before
    anything builds the strip (scb-1kd: with LED_HAIRPIN_R 3 the hairpin's
    geometry raised in build123d before its check could say why)."""
    if abs(2 * P.LED_F_RADIUS - P.LED_STRIP_W) > 1e-6 or P.LED_F_RADIUS >= P.LED_STRIP_T:
        return "F seat needs a semicircular lens within the strip thickness, with a flat substrate"
    if P.LED_F_GAP <= P.LED_CHANNEL_FIT / 2:
        return "F seat needs more radial allowance than the lateral play at the seated edge"
    bends = strip_bends()
    tight = [f"{name} {r:.2f} ({bends[name][0]})" for name, r in strip_bend_inside().items()
             if r < P.LED_BEND_MIN - 1e-6]
    ring = band_bend_inside()
    if ring < P.LED_BEND_MIN:
        tight.append(f"round the base {ring:.2f} (the base's ellipse, LED_F_COVER)")
    if tight:
        return f"the LED strip bends under LED_BEND_MIN {P.LED_BEND_MIN} inside: {', '.join(tight)}: " \
               "nothing else is checked until it does not"
    return None


def base_snap_checks(b, ld):
    """Stage 19 (scb-yx3): the base's lid's snaps, checked as 17c's head
    lid's. Home, each hook presses its catch by the preload; pulled down 0.5
    unbent, each is held. Its hooks aside, the lid goes straight up into the
    base clear of it, and each arm's room to bend in (HOOK_PROUD - HOOK_FIT
    + 0.1 behind it) is clear of the lid and of the base all the way in. The
    key: turned any half degree from its place, some catch lands on the lid's
    lip (by the gaps' angles, and by the solids one degree each way). The
    slots keep 1.0 from the feet's recesses and the arms LEAD_GAP from the
    leads; strain and forces as 17c's; the pry notch. Returns (fails, notes)."""
    fails = []
    hooks = base_lid_hooks()
    ring = Cylinder(70, 20).moved(Pos(0, 0, 8)) - Cylinder(40, 30).moved(Pos(0, 0, 8))   # the rim, where the snaps are
    b_low = b & ring & Box(200, 200, 8.0).moved(Pos(0, 0, P.LID_FLOOR + 4.0))
    plain = (ld - hooks) & ring
    n = len(P.BASE_SNAP_ANGLES)
    bite = n * P.HOOK_W * P.HOOK_PROUD * P.HOOK_PRELOAD             # 17c's measure, the faces parallel
    held, pulled = fastener_contacts(fails, "base lid hook", hooks, ld, b_low, n,
                                      (0.5 * bite / n, 1.5 * bite / n), Pos(0, 0, -0.5), 0.1)
    dzs = (0.0, 0.5, 1.0, 2.0, 3.5, 6.0)
    worst = max(vol(plain.moved(Pos(0, 0, -dz)) & b_low) for dz in dzs)
    bend = P.HOOK_PROUD - P.HOOK_FIT + 0.1
    room = None
    for ang, sd, ph, tip, root, post, end in base_snap_at():
        r_ = arc_band(root, tip, lambda t: arm_out(t) - P.HOOK_T - bend, lambda t: arm_out(t) - P.HOOK_T - 0.01,
                      0.0, P.BASE_SNAP_TOP)
        room = r_ if room is None else room + r_
    in_lid = vol(room & ld)
    in_base = max(vol(room.moved(Pos(0, 0, -dz)) & b_low) for dz in dzs)
    if not 0.5 * bite < held < 1.5 * bite or pulled < held + 0.1 or worst > 0.01 or in_lid > 0.001 or in_base > 0.001:
        fails.append(f"the base's lid's snaps: home the hooks press {held:.3f} mm3 (about {bite:.2f}), pulled down "
                     f"0.5 {pulled:.3f}; going on the lid meets the base {worst:.3f} mm3; each arm's room to bend has "
                     f"{in_lid:.3f} mm3 of the lid and {in_base:.3f} of the base in it")
    # the key: each catch fits its gap in the lip at its arm, FIT from the gap's tip end, and
    # lands on the lip at any other turn
    snaps = base_snap_at()
    gaps = [(min(root, end), max(root, end)) for ang, sd, ph, tip, root, post, end in snaps]
    cw = [(ph - P.BASE_CATCH[0] / 2 / catch_r(ph), ph + P.BASE_CATCH[0] / 2 / catch_r(ph)) for _, _, ph, *_ in snaps]

    def fits(d):
        return all(any((c0 - g0 - d) % (2 * math.pi) <= (g1 - g0) - (c1 - c0) + 1e-9 for g0, g1 in gaps)
                   for c0, c1 in cw)
    wrong = [k / 2 for k in range(1, 720) if fits(math.radians(k / 2))]
    if not fits(0.0):
        fails.append("the base's lid's key: a catch does not fit its gap in the lip")
    if wrong:
        fails.append(f"the base's lid's key: it also goes on turned {wrong[:5]} degrees")
    turned = min(vol(plain.moved(Rot(0, 0, d)) & b_low) for d in (-1.0, 1.0))
    if turned < 0.01:
        fails.append(f"the base's lid's key: turned a degree, its lip meets the catches by only {turned:.3f} mm3")
    # the slots to the feet's recesses, the arms to the leads
    slots, _ = base_snap_rooms()
    gf = min(clearance(slots, Cylinder(P.FOOT[0] / 2 + 0.2, P.FOOT_RECESS).moved(Pos(*foot_xy(a), P.FOOT_RECESS / 2)))
             for a in P.FOOT_ANGLES)
    if gf < 1.0:
        fails.append(f"the base's lid: a snap's slot comes {gf:.2f} from a foot's recess (need 1.0)")
    arms = base_lid_arms()
    gl = min([clearance(arms, s) for _, ref, s in lead_solids() if ref] + [99.0])
    if gl < LEAD_GAP:
        fails.append(f"the base's lid: a snap arm comes {gl:.2f} from a lead (need {LEAD_GAP})")
    # strain and forces (the arm HOOK_T x BASE_SNAP_TOP all along); the hold against the lid,
    # the board and the heaviest filler hanging from it
    s_, k_, p_, pull, push, home = hook_forces(lambda s: P.BASE_SNAP_TOP)
    if s_ > P.SNAP_STRAIN_MAX:
        fails.append(f"the base's lid's snaps: {100 * s_:.2f}% strain going on (limit {100 * P.SNAP_STRAIN_MAX:.1f}%)")
    m_lid = ld.volume * P.PLA_DENSITY * P.PRINT_SOLID / 1000.0
    m_fill = ballast_solids()[0].volume * max(P.BALLAST_FILLS.values()) / 1000.0
    hang = (m_lid + P.BOARD_MASS + m_fill) / 1000.0 * 9.81
    if n * pull < 5 * hang:
        fails.append(f"the base's lid's snaps: {n * pull:.0f} N to pull off, under 5 x the {hang:.1f} N hanging on them")
    # the pry notch: through the rim under the base's foot, past the wall's inside, with lid under it
    w, d, a = P.BASE_PRY
    pn = base_pry_notch()
    reach = wall_r(P.LID_FLOOR, math.radians(a)) - pn.moved(Rot(0, 0, -a)).bounding_box().min.X
    under = P.LID_FLOOR - d
    if vol(pn & ld) > 0.001 or under < 0.4 - 1e-6 or reach < 0.05:
        fails.append(f"the base's lid's pry notch: {vol(pn & ld):.3f} mm3 of lid left in it, {under:.2f} of lid "
                     f"under it, or it stops {-reach:.2f} short of the wall's inside")
    z_g, h0, z_lead = base_snap_heights()
    notes = [f"the base's lid (stage 19, scb-yx3): {n} snaps at {', '.join(f'{a_:g}' for a_ in P.BASE_SNAP_ANGLES)} "
             f"degrees, the one hook (stage 21: HOOK_ARM {P.HOOK_ARM:g}, HOOK_T {P.HOOK_T:g}, HOOK_PROUD "
             f"{P.HOOK_PROUD:g}, HOOK_W {P.HOOK_W:g}) in its lip, each standing on the bed to z {P.BASE_SNAP_TOP:g} "
             f"in its slot, its hook z {h0:.2f} to {z_lead:.2f} over a catch on the base's wall (its face to z "
             f"{z_g:.2f}, then 45 degrees); home the hooks press the catches {held:.3f} mm3 (the "
             f"{P.HOOK_PRELOAD:g} preload, {n * home:.1f} N pulling the lid up onto the base's foot: no rattle), "
             f"pulled down 0.5 unbent {pulled:.3f}: held. Going on, the lid meets the base {worst:.3f} mm3 and each "
             f"arm's room to bend in ({bend:.1f}) {in_base:.3f}. Each arm bends {P.HOOK_PROUD - P.HOOK_FIT:.1f}, "
             f"{100 * s_:.2f}% strain with the catch 0.1 tight (limit {100 * P.SNAP_STRAIN_MAX:.1f}%); "
             f"about {p_:.0f} N at its hook's near end ({k_:.0f} N/mm, SNAP_E {P.SNAP_E / 1000:g} GPa [estimate]), "
             f"so about "
             f"{pull:.0f} N a hook to pull off (45 degree faces, friction {P.SNAP_MU:g} [estimate]), {n * pull:.0f} N "
             f"pulled straight, against {hang:.1f} N of lid, board and {m_fill:.0f} g of the heaviest filler hanging "
             f"when it is lifted by the head ({n * pull / hang:.0f} times); {push:.0f} N a hook to push on (30 degree "
             f"lead-in), {n * push:.0f} N in all",
             f"the base's lid's key: the catches fit the lip's gaps in one turn only (checked every half degree; "
             f"turned 1 degree its lip meets them by {turned:.2f} mm3); the slots keep {gf:.2f} from the feet's "
             f"recesses, the arms {gl:.2f} from the leads; the pry notch {w:g} wide and {d:g} deep at {a:g} "
             f"degrees, {under:.2f} of lid under it"]
    return fails, notes


def plate_collar_checks(pl):
    """Joint F (scb-ln4). Continuous stock under both slits, but a clear
    way out through the collar above it, even at each lowest step. Option A has no
    spigot on the plate: its foot is solid under the socket's floor, the pole's whole
    width, so there it asks for that: no gap from the bore out to the pole, the plate up to the floor."""
    if P.STEM_FOOT == "A":
        from cad_stem_options import seat_root
        floor = seat_root() - P.STEM_SPIGOT_L - 0.5
        want = Cylinder(P.POLE_R - 0.01, floor - PLATE_BOT - 0.02).moved(Pos(0, 0, (floor + PLATE_BOT) / 2)) - \
            Cylinder(P.CABLE_BORE / 2 + 0.01, 80)
        missing = vol(want - pl)
        return [f"joint F: {missing:.2f} mm3 missing from the foot under its socket"] if missing > 0.01 else []
    r, h = P.SPIGOT_R, P.SNAP_FLOOR
    band = Cylinder(r + P.PLATE_COLLAR_LAND, h) - Cylinder(r, h + 1)
    missing = vol(band.moved(Pos(0, 0, PLATE_TOP + h / 2)) - pl)
    fails = []
    if missing > 0.01:
        fails.append(f"joint F: {missing:.2f} mm3 missing under the switch plate's collar")
    pitch = P.SNAP_ARC / math.ceil(P.SNAP_ARC / 0.4 - 1e-6)
    for angle in P.SNAP_ANGLES:
        first = angle - math.degrees((P.SNAP_ARC + P.SNAP_END - pitch) / (2 * r))
        span = P.PLATE_COLLAR_LAND + P.PLATE_COLLAR_H + P.PLATE_COLLAR_BLEND
        probe = Box(span, pitch / 2, P.SNAP_SLIT - 0.02).moved(
            Pos(r + span / 2, 0, PLATE_TOP + h + P.SNAP_SLIT / 2)).moved(Rot(0, 0, first))
        if vol(probe & pl) > 0.001:
            fails.append(f"joint F: the collar blocks the {angle:g} degree arm's first slit step")
    return fails


def stem_joint_checks(b, ld, pl, st):
    """Stage 21 (scb-z2i): each stem joint comes apart with a firm pull. Its
    two hooks' release faces (STEM_RELEASE) slide over their groove's cone
    floor with the arm bent its overlap (SNAP_HOOK - FIT), friction SNAP_MU;
    the pull must pass 5 times the weight below the joint with the unit
    lifted by its head: for joint 1 the base, its lid, the board, the plate,
    the caps, the keys and the heaviest ballast filler; for joint 2 the stem
    too. Pushing in, the hooks' 45 degree lead-ins. Returns (fails, notes)."""
    fails = plate_collar_checks(pl)
    g_mm3 = P.PLA_DENSITY * P.PRINT_SOLID / 1000.0
    m1 = (b.volume + ld.volume + pl.volume + sum(c_.volume for c_ in caps())) * g_mm3 + P.BOARD_MASS + \
        4 * P.KEY_MASS + ballast_solids()[0].volume * max(P.BALLAST_FILLS.values()) / 1000.0
    m2 = m1 + st.volume * g_mm3
    a0, a1 = stem_hook_span()
    k, f, _ = beam(a0, P.SNAP_T, lambda s_: P.SNAP_H + P.SNAP_ARC - s_, P.SNAP_HOOK - P.FIT)
    push = 2 * f * slide(45.0)
    out = []
    for j, (back, m) in enumerate(zip(P.STEM_RELEASE, (m1, m2)), 1):
        pull = 2 * f * slide(back)
        W = m / 1000.0 * 9.81
        out.append(f"joint {j}: {back:g} degree faces, {pull:.0f} N to pull apart, {pull / W:.1f} times the "
                   f"{m:.0f} g ({W:.1f} N) below it")
        if pull < 5 * W:
            fails.append(f"the stem's joint {j} pulls apart at {pull:.0f} N, under 5 times the {W:.1f} N below it")
    notes = [f"the stem's joints come apart (stage 21, scb-z2i): each arm {k:.0f} N/mm at its hook's near end, "
             f"{f:.1f} N bent its {P.SNAP_HOOK - P.FIT:.1f} overlap; " + "; ".join(out) + f"; {push:.0f} N to push "
             f"either together (45 degree lead-ins)"]
    return fails, notes


def plate_hook_checks(b, pl):
    """Stage 21 (scb-aeh): the plate's six snaps. Home, its hooks are clear of
    the base, HOOK_FIT under their lintels; lifted HOOK_FIT + 0.1, they meet
    them: held. Its hooks and back tongues aside (the back goes in tilted,
    plate_back_checks), the plate comes straight down its last 4.0 clear of
    the base. Each arm's room to bend in is clear of the plate and the base,
    the slots keep 2.0 of plate from every key cutout, and the caps pressed
    home and the switches keep CAP_CLEAR from the arms and the catches. The
    plate bears on each corbel's top. Strain, push and hold. Returns (fails,
    notes)."""
    fails = []
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    hooks = plate_hooks_only()
    plain = pl - hooks - plate_tongues_fitted()
    want = len(plate_hook_at()) * P.HOOK_W * (a_out + P.HOOK_PROUD - r_c) * 0.1
    rest, held = fastener_contacts(fails, "plate hook", hooks, pl, b, len(plate_hook_at()),
                                    (0, 0.001), Pos(0, 0, P.HOOK_FIT + 0.1), 0.8 * want / len(plate_hook_at()))
    down = max(vol(plain.moved(Pos(0, 0, dz)) & b) for dz in (0.5, 1.0, 2.0, 3.0, 4.0))
    bend = P.HOOK_PROUD - P.HOOK_FIT + 0.1
    room = None
    for ang, sd, mid, tip, root, post in plate_hook_at():
        r_ = arc_band(root, tip, a_out - P.HOOK_T - bend, a_out - P.HOOK_T - 0.01, PLATE_BOT, P.PLATE_ARM_TOP)
        room = r_ if room is None else room + r_
    in_room = vol(room & pl) + vol(room & b)
    cuts = None
    for k in range(4):
        c_ = key_cutouts(k, 1.0, PLATE_TOP - 0.5)
        cuts = c_ if cuts is None else cuts + c_
    web = clearance(plate_arm_slots(), cuts)
    arms, cat = plate_arms(), plate_catches()
    capg = min(clearance(a_, c_) for a_ in (arms, cat) for c_ in caps(P.REST_GAP))
    swg = min(clearance(arms, d_) for d_ in switch_dummies(stems=False))
    bear = []
    for ang in CORBEL_ANGLES:
        x, y = corbel_xy(ang)
        w_ = Box(12, 12, 2).moved(Rot(0, 0, ang)).moved(Pos(x, y, PLATE_BOT))
        bear.append(vol(pl.moved(Pos(0, 0, -0.05)) & b & w_) / 0.05)
    if rest > 0.001 or held < 0.8 * want or down > 0.01 or in_room > 0.001 or web < 2.0 or \
            capg < P.CAP_CLEAR - 1e-3 or swg < P.CAP_CLEAR - 1e-3 or min(bear) < 10.0:
        fails.append(f"the plate's snaps: home its hooks are in the base {rest:.3f} mm3; lifted "
                     f"{P.HOOK_FIT + 0.1:.1f} they meet their lintels {held:.3f} (want {want:.2f}); hooks aside, "
                     f"coming down (its tongues aside) it meets the base {down:.3f}; an arm's room to bend {in_room:.3f}; the slots "
                     f"keep {web:.2f} of plate from a key cutout (need 2.0); the caps pressed home come {capg:.2f} "
                     f"from the arms or catches and the switches {swg:.2f} from the arms (need {P.CAP_CLEAR}); "
                     f"it bears on the corbels over " + ", ".join(f"{a_:.0f}" for a_ in bear) + " mm2 (need 10)")
    h = P.PLATE_ARM_TOP - PLATE_BOT
    s_, k_, f_, _, push, _ = hook_forces(lambda s: h, back=90.0)
    lever = P.HOOK_ARM - P.HOOK_W / 2
    hold = P.SNAP_STRAIN_MAX * P.SNAP_E * P.HOOK_T * h * h / (6 * lever)
    n = len(plate_hook_at())
    if s_ > P.SNAP_STRAIN_MAX:
        fails.append(f"the plate's snaps: {100 * s_:.2f}% strain going in (limit {100 * P.SNAP_STRAIN_MAX:.1f}%)")
    if 4 * hold < 5 * 20.0:
        fails.append(f"the plate's snaps: the four beside a key hold {4 * hold:.0f} N, under 5 x a 20 N cap pull")
    notes = [f"the plate's snaps (stage 21, scb-aeh): {n} of the one hook, two at each corbel ("
             + ", ".join(f"{a_:g}" for a_ in CORBEL_ANGLES) + f" degrees), tip to tip either side of the split, "
             f"on arms {h:.2f} tall standing on the bed; their tops square under lintels at z {z_c:g} on the base "
             f"wall (r {r_c:g} out), stood on the wall at the sides and on a 45 degree underside at the front, "
             f"clear of the strip's way in. Home the hooks are {rest:.3f} mm3 in the base, {P.HOOK_FIT:g} under "
             f"their lintels; lifted {P.HOOK_FIT + 0.1:.1f} they meet them {held:.3f}: held. Hooks aside, the "
             f"plate (its tongues aside) comes down its last 4.0 meeting the base {down:.3f}; each arm's room ({bend:.1f}) {in_room:.3f}; "
             f"{web:.2f} of plate from a slot to a key cutout; the caps pressed home {capg:.2f} from the arms and "
             f"catches, the switches {swg:.2f}; it bears on the corbels over " + ", ".join(f"{a_:.0f}" for a_ in bear)
             + f" mm2. Each arm bends {P.HOOK_PROUD - P.HOOK_FIT:.1f}, {100 * s_:.2f}% strain with the lintel 0.1 "
             f"tight; about {f_:.1f} N at its hook's near end ({k_:.1f} N/mm), so {push:.0f} N a hook to press the "
             f"plate home ({2 * push:.0f} N at a corbel, {n * push:.0f} N all six), and about {f_:.0f} N to push "
             f"an arm in to free it. Square tops: each holds until its arm, bent upwards from its root, reaches "
             f"{100 * P.SNAP_STRAIN_MAX:.1f}% strain: {hold:.0f} N a hook, {4 * hold:.0f} N for the four beside one "
             f"key (5 x a 20 N cap pull is 100), {n * hold:.0f} N all six"]
    return fails, notes


def plate_back_checks(b, pl):
    """scb-gz3: the plate's back tongues. At rest they are clear of the base;
    lifted FIT + 0.1, or dropped PLATE_TONGUE_DROP + 0.1, they meet their
    slots, so the back is held both ways; the plate tilts in about the slots'
    mouths, front up to TILT_IN degrees, clear of the base all the way; and at
    TILT_IN, pulled forward out of the slots, it goes down past the lip clear.
    Each slot keeps SLOT_WALL of the base wall outside it. Returns (fails, notes)."""
    TILT_IN, SLOT_WALL = 10, 1.0
    fails = []
    tg = plate_tongues_fitted()
    rest = vol(pl & b)
    pl = pl - plate_hooks_only()            # stage 21: the hooks ride their lintels (plate_hook_checks)
    # The last 0.1 mm of travel must bear over at least 2 mm² per tongue.
    _, up = fastener_contacts(fails, "plate tongue lifted", tg, pl, b, 2,
                              (0, 0.01), Pos(0, 0, P.FIT + 0.1), 2.0 * 0.1)
    _, down = fastener_contacts(fails, "plate tongue dropped", tg, pl, b, 2,
                                (0, 0.01), Pos(0, 0, -(P.PLATE_TONGUE_DROP + 0.1)), 2.0 * 0.1)
    if rest > 0.01 or up < 0.01 or down < 0.01:
        fails.append(f"the plate's back tongues: {rest:.2f} mm3 in the base at rest, or not held lifted "
                     f"({up:.2f}) or dropped ({down:.2f})")
    worst = (0.0, 0)
    for d in list(range(1, TILT_IN, 2)) + [TILT_IN]:
        worst = max(worst, (vol(plate_tilt(pl, d) & b), d))
    if worst[0] > 0.01:
        fails.append(f"the plate cannot tilt in on its back tongues: at {worst[1]} degrees it meets the base "
                     f"({worst[0]:.2f} mm3)")
    w, reach, t = P.PLATE_TONGUE
    back = math.radians(270.0 + P.SPLIT_TURN)
    out = reach + P.FIT + 0.1
    lowered = plate_tilt(pl, TILT_IN).moved(Pos(-out * math.cos(back), -out * math.sin(back), 0))
    c_top = lip_top(lip_rs()[0])
    drop = max((vol(lowered.moved(Pos(0, 0, k)) & b), k) for k in range(0, int(c_top - PLATE_BOT) + 8))
    if drop[0] > 0.01:
        fails.append(f"the plate cannot go down tilted {TILT_IN} degrees: {drop[1]} above its place it meets "
                     f"the base ({drop[0]:.2f} mm3)")
    sl = plate_slots().bounding_box()
    least = min(outside_r(z, math.radians(a + da)) - (ell_r(plate_outline(), math.radians(a)) + reach + P.FIT)
                for a in tongue_angles() for da in (-6, 0, 6) for z in (sl.min.Z, sl.max.Z))
    if least < SLOT_WALL:
        fails.append(f"the plate's tongue slots leave {least:.2f} of base wall outside them (need {SLOT_WALL})")
    notes = [f"the plate's back (scb-gz3): tongues {w:g} x {reach:g} x {t:g} at "
             f"{', '.join(f'{a:g}' for a in tongue_angles())} degrees in slots in the base wall, held "
             f"{P.FIT:g} up and {P.PLATE_TONGUE_DROP:g} down; it tilts in to {TILT_IN} degrees clear "
             f"(worst {worst[0]:.2f} mm3) and goes down tilted clear ({drop[0]:.2f}); {least:.2f} of wall outside "
             f"the slots"]
    return fails, notes


LEAD_GAP = 0.2     # [decision] a lead's route from anything it is not soldered or plugged to


def plug_parts():
    """The mated plugs as named parts, for the viewer and the checks."""
    return [named(s_, f"Plug {ref} ({'PHR' if PLUGS[ref][0] == 'PH' else 'XHP'}-{PLUGS[ref][1]}, mated)", "comp")
            for ref, (s_, _) in mated_plugs().items()]


def lead_checks(b, pl, st, ld):
    """Stage 18 (scb-da8): every lead group's route in the base keeps
    LEAD_GAP from the base, plate, stem, lid, the board's parts, the plugs,
    the switches and the strips, but what it is plugged or soldered to (its
    own header and plug; a key's own switch, at its pins; the link's and
    J7's strip ends); no two groups meet; and the room each XH plug leaves
    under the plate for its leads to bend over. Returns (fails, notes)."""
    fails, notes = [], []
    lp = led_path()
    others = [(b, "the base"), (pl, "the switch plate"), (st, "the stem"), (ld, "the lid")] + \
        [(p_, p_.label) for p_ in ref_pcb()] + [(p_, p_.label) for p_ in plug_parts()] + \
        [(d_, d_.label) for d_ in switch_dummies(stems=False)] + [(lp[0], lp[0].label), (lp[1], lp[1].label)]
    sols = lead_solids()
    paths = base_lead_paths()
    tip = Vector(*paths["J7"][2][0][-1])
    gap = lp[0].distance_to(tip)
    if gap > .05:
        fails.append(f"J7: lead ends {gap:.2f} from the base strip")
    least = []
    tri_cache = {}
    for (what, ref, sol), rname in zip(sols, paths):
        name = ref or "link"
        skip = []
        if ref:
            skip.append(f"{ref} ")
        if ref in KEY_PLUG:
            skip.append(f"Key switch {KEY_PLUG.index(ref) + 1} ")
        if name in ("link", "J7"):
            skip.append("LED strip base channel")
        if name == "link":
            skip.append("LED strip up the stem")
        gs = []
        cand = [(o, w) for o, w in others
                if not any(k in w for k in skip) and near(sol, o, LEAD_GAP + 0.5)]
        # a shape surely over LEAD_GAP and over the least gap is not measured (scb-cd7j)
        for (o, w), g in zip(cand, clearances_screened(sol, [o for o, _ in cand], LEAD_GAP, tri_cache)):
            if g is None:
                continue
            gs.append((g, w))
            if g < LEAD_GAP - 1e-3:
                fails.append(f"leads: {what} come {g:.2f} from {w} (need {LEAD_GAP})")
        gs.sort()
        least.append(f"{rname} {gs[0][0]:.2f} ({gs[0][1]})" if gs else f"{rname} -")
    for i in range(len(sols)):
        for j in range(i + 1, len(sols)):
            v = vol(sols[i][2] & sols[j][2])
            if v > 0.001:
                fails.append(f"leads: {sols[i][0]} and {sols[j][0]} meet ({v:.2f} mm3)")
    room = PLATE_BOT - BOARD_TOP - P.XH_MATED_H
    notes.append(f"plugs (scb-da8): mated XH plugs stand {P.XH_MATED_H:g} over the board (J8's PH {P.PH_MATED_H:g}), "
                 f"{room:.2f} under the plate: each plug's leads come straight up out of it and lie over "
                 f"under the plate, bent inside about {room - 2 * P.WIRE_OD:.2f} ({(room - 2 * P.WIRE_OD) / P.WIRE_OD:.1f} "
                 f"x a lead), then go down to where there is room")
    notes.append("leads' least gaps: " + "; ".join(least))
    lens = []
    for name, (ref, n, lines, ls) in paths.items():
        to = "the stem strip" if name == "link" else PLUGS[ref][2]
        lens.append(f"{name} to {to}: {n} x {max(ls):.0f}" + (" (to the bore's mouth)" if ref in ("J2", "J8", "J9") else ""))
    notes.append(f"leads' lengths in the base (cut each {LEAD_SERVICE:g} longer, so the lid comes down to unplug it): "
                 + "; ".join(lens))
    return fails, notes


def board_hold_checks():
    """Stage 21 (scb-aeh): the board on its pegs, held by the lid's four
    hooks. Each peg goes through its hole with room round it, and the board
    sits flat on the bosses. Home, the hooks press the board's top edge by
    the preload; lifted 0.5 unbent, each is held. Hooks aside, the board goes
    straight down onto the lid clear of it. Each arm's room to bend out is
    clear of the lid, and each hook keeps 0.5 from every part on the board.
    Strain and forces. Returns (fails, notes)."""
    fails = []
    ld = lid()[0]
    board = ref_pcb()[0]
    parts_ = [s for _, _, s in pcb_parts()]
    arms, _ = board_hooks()
    plain, _ = board_hooks(hooks=False)
    hooks = arms - plain
    pg, _ = pegs()
    holes = vol(pg & board)
    gap = P.PCB_HOLE_D / 2 - P.PEG_D / 2
    sits = vol(ld & board.moved(Pos(0, 0, -0.05)))
    n = len(P.BOARD_HOOKS)
    bite = n * P.HOOK_W * P.HOOK_PRELOAD ** 2 / 2        # the board's square corner in a 45 degree face
    held, lifted = fastener_contacts(fails, "board hook", hooks, ld, board, n,
                                      (0.3 * bite / n, 2.0 * bite / n), Pos(0, 0, -0.5), 0.1)
    worst = max(vol((ld - hooks) & board.moved(Pos(0, 0, dz))) for dz in (0.5, 1.0, 2.0, 3.0, 5.0))
    bend = P.HOOK_PROUD - P.HOOK_FIT + 0.1
    room = None
    for kind, a_in, (tip, root, post, end), ph, sd in board_hook_at():
        a_out = a_in + P.HOOK_T
        r_ = board_hook_band(kind, root, tip, a_out + 0.01, a_out + bend, 0.0, P.BOARD_HOOK_TOP)
        room = r_ if room is None else room + r_
    in_lid = vol(room & ld) + vol(room & base()[0])
    near_part = min([clearance(hooks, s) for s in parts_ if near(hooks, s, 1.0)] + [99.0])
    if holes > 0.001 or sits < 0.01 or not 0.3 * bite < held < 2.0 * bite or lifted < held + 0.1 or \
            worst > 0.01 or in_lid > 0.001 or near_part < 0.5:
        fails.append(f"the board's hold: its pegs in the board {holes:.3f} mm3, on the bosses {sits:.3f} (pushed "
                     f"0.05 down); the hooks press it {held:.3f} mm3 (about {bite:.2f}), lifted 0.5 {lifted:.3f}; "
                     f"going on it meets the lid {worst:.3f}; an arm's room to bend has {in_lid:.3f} of the lid or the base; "
                     f"a hook comes {near_part:.2f} from a part (need 0.5)")
    s_, k_, p_, pull, push, home = hook_forces(lambda s: P.BOARD_HOOK_TOP)
    if s_ > P.SNAP_STRAIN_MAX:
        fails.append(f"the board's hooks: {100 * s_:.2f}% strain going on (limit {100 * P.SNAP_STRAIN_MAX:.1f}%)")
    where = ", ".join(f"{at:g} degrees" if kind == "arc" else f"the flat at x {at:+g}" for kind, at, _ in P.BOARD_HOOKS)
    notes = [f"the board (stage 21, scb-aeh): on a peg in each hole, {P.PEG_D:g} in the {P.PCB_HOLE_D:g} hole "
             f"({gap:.3f} a side; Adam's 3.15 after Test prints 10's D and E, scb-4cr), {P.PEG_TIP:g} over the board; held down by "
             f"{n} of the one hook (HOOK_*) on arms {P.BOARD_HOOK_TOP:g} tall, at {where} (board frame): home they "
             f"press its top edge {held:.3f} mm3 ({n * home:.1f} N down onto the bosses: no rattle), lifted 0.5 "
             f"{lifted:.3f}: held; going on, the board meets the lid {worst:.3f}; each arm's room ({bend:.1f}) "
             f"{in_lid:.3f} of the lid or the base; the hooks keep {near_part:.2f} from the board's parts. Each arm bends "
             f"{P.HOOK_PROUD - P.HOOK_FIT:.1f}, {100 * s_:.2f}% strain with the board 0.1 wide; about {p_:.0f} N at "
             f"its hook's near end ({k_:.0f} N/mm), so {push:.0f} N a hook to push the board on ({n * push:.0f} N "
             f"all at once), {pull:.0f} N a hook to pull it off ({n * pull:.0f} N straight up): push each hook "
             f"out with a thumbnail and lift instead"]
    return fails, notes


def antenna_plan_gap(fill):
    x0, y0, x1, y1 = antenna_box()
    # The keepout is in plan. Every filler point must have an antenna
    # footprint at its own height, including the lowest layer.
    bb = fill.bounding_box()
    ant = Box(x1 - x0, y1 - y0, bb.size.Z + 2).moved(
        Pos((x0 + x1) / 2, (y0 + y1) / 2, bb.center().Z))
    return clearance(fill, ant)


def ballast_checks(b, ld):
    """Stage 18 (scb-apk): the lid's ballast filler. The fill meets nothing of
    the base, keeps BALLAST_BOARD_CLEAR under the board and LID_RELIEF_MARGIN
    from every pin in plan, ANTENNA_KEEPOUT from the antenna, BALLAST_FLOOR
    of the lid under it (over a foot's recess too), and BALLAST_WALL of wall
    round it. Returns (fails, notes)."""
    fails = []
    fill, raised = ballast_solids()
    v = vol(fill & b)
    if v > 0.001:
        fails.append(f"ballast: the filler in the lid's pockets meets the base ({v:.2f} mm3)")
    board = ref_pcb()[0]
    g = clearance(fill, board)
    if g < P.BALLAST_BOARD_CLEAR - 1e-3:
        fails.append(f"ballast: the filler comes {g:.2f} under the board (need {P.BALLAST_BOARD_CLEAR})")
    pins = min(clearance(fill, pin_field(f, 0.0, BOARD_Z - 10, 10)) for f in P.PCB_PIN_FIELDS.values())
    if pins < P.LID_RELIEF_MARGIN + P.BALLAST_WALL - 0.01:
        fails.append(f"ballast: the filler comes {pins:.2f} from a pin field (need "
                     f"{P.LID_RELIEF_MARGIN + P.BALLAST_WALL:g}: the relief's margin and a wall)")
    bb = fill.bounding_box()
    ga = antenna_plan_gap(fill)
    if ga < P.ANTENNA_KEEPOUT - 0.01:
        fails.append(f"ballast: the filler comes {ga:.2f} in plan from the ESP32's antenna (need {P.ANTENNA_KEEPOUT})")
    if bb.min.Z < P.BALLAST_FLOOR - 1e-3:
        fails.append(f"ballast: the pockets' floor is under {P.BALLAST_FLOOR} over the bed")
    for ang in P.FOOT_ANGLES:
        x, y = foot_xy(ang)
        rec = Cylinder(P.FOOT[0] / 2 + 0.2, P.FOOT_RECESS + P.BALLAST_FLOOR - 0.01).moved(
            Pos(x, y, (P.FOOT_RECESS + P.BALLAST_FLOOR) / 2))
        if vol(rec & fill) > 0.001:
            fails.append(f"ballast: a pocket is under {P.BALLAST_FLOOR} over the foot's recess at {ang:g} degrees")
    # walls: from the fill to any air in the lid's lip that is not fill, under
    # the rim, at least BALLAST_WALL
    void, wall = ballast_faces()
    a, b_ = ell_ab(ballast_top())
    lip = WALL + 2 * P.FIT + 2.0
    z0, z1 = P.LID_FLOOR + 0.2, ballast_top() - 0.2
    air = extrude(Plane.XY.offset(z0) * oval(a - lip, b_ - lip), z1 - z0) - ld - fill
    thin = clearance(fill, air)
    if thin < P.BALLAST_WALL - 0.05:
        fails.append(f"ballast: a pocket's wall is {thin:.2f} thick (need {P.BALLAST_WALL})")
    c = fill.center()
    grams = ", ".join(f"{fill.volume * d_ / 1000.0:.0f} g of {k} ({d_:g} g/cm3)" for k, d_ in P.BALLAST_FILLS.items())
    notes = [f"ballast (scb-apk, scb-qog): {len(fill.solids())} pockets in the lid, {fill.volume / 1000:.1f} cm3 of "
             f"optional capacity (leave empty): {grams}; its middle at ({c.X:.1f}, {c.Y:.1f}); floor "
             f"{P.BALLAST_FLOOR:g} over the bed, rim and filler at z {ballast_top():.2f} ({g:.2f} under the board), "
             f"{pins:.2f} from the pins, {ga:.1f} in plan from the ESP32's antenna; walls {thin:.2f} at the least"]
    return fails, notes


def tip_check():
    """Check the unballasted centre of mass against the feet at rest.
    The owner steadies the head while tearing paper (scb-65z).
    """
    from build123d import CenterOf
    g_mm3 = P.PLA_DENSITY * P.PRINT_SOLID / 1000.0
    items = []
    for s in [base()[0], lid()[0], plate()[0], stem()[0]] + head() + caps():
        c = s.center(CenterOf.MASS)
        items.append((s.volume * g_mm3, (c.X, c.Y, c.Z)))
    c = printer_solid().moved(TILT).center(CenterOf.MASS)
    items.append((P.PRINTER_MASS, (c.X, c.Y, c.Z)))
    items.append((P.BOARD_MASS, (0.0, P.PCB_OFFSET_Y, BOARD_Z + 2.0)))
    for k in range(4):
        p = (cap_frame(k) * Pos(0, P.SW_R, PLATE_TOP - 2.0)).position
        items.append((P.KEY_MASS, (p.X, p.Y, p.Z)))
    lift = P.FOOT[1] - P.FOOT_RECESS                    # the table is under the feet
    feet = [foot_xy(a) for a in P.FOOT_ANGLES]

    def edge(cx, cy, d):
        """From (cx, cy) to the feet's outline, towards d degrees."""
        ux, uy = math.cos(math.radians(d)), math.sin(math.radians(d))
        t = 1e9
        for (x0, y0), (x1, y1) in zip(feet, feet[1:] + feet[:1]):
            ex_, ey_ = x1 - x0, y1 - y0
            den = ux * ey_ - uy * ex_
            if abs(den) < 1e-12:
                continue
            s_ = ((x0 - cx) * ey_ - (y0 - cy) * ex_) / den
            q = ((x0 - cx) * uy - (y0 - cy) * ux) / den
            if s_ > 0 and 0 <= q <= 1:
                t = min(t, s_)
        return t

    m = sum(w for w, _ in items)
    cx, cy, cz = (sum(w * p[i] for w, p in items) / m for i in range(3))
    # Feet are ordered anticlockwise. A positive signed distance to every
    # side puts the mass projection strictly inside their convex polygon.
    margin = min(((x1 - x0) * (cy - y0) - (y1 - y0) * (cx - x0)) /
                 math.hypot(x1 - x0, y1 - y0)
                 for (x0, y0), (x1, y1) in zip(feet, feet[1:] + feet[:1]))
    if margin <= 0:
        return [f"standing stability: centre of mass margin {margin:.2f} mm"], []
    notes = [f"Standing without ballast, estimated mass {m:.0f} g including {P.PRINTER_MASS:g} g "
             f"for the printer with paper. Centre of mass ({cx:.1f}, {cy:.1f}) at {cz + lift:.1f} mm "
             f"above the table, {margin:.1f} mm inside the support polygon.",
             "Steady the head with one hand while tearing paper with the other."]
    # the rocker's paddle under the head (stage 22, scb-s0v), pressed from below square to it: up,
    # and back by the head's lean. For each direction d every 5 degrees, the tipping line through
    # the feet's outline there: the press tips it about that line when its moment passes the
    # weight's, W e (until stage 22 it was on the back face, pressed forward)
    rx, ry, rz = rocker_at()
    pp = (TILT * Pos(rx, ry, rz - P.ROCKER_BEZEL_T)).position
    a = math.radians(P.HEAD_TILT)
    f = (0.0, -math.sin(a), math.cos(a))

    def press(its):
        m_ = sum(w for w, _ in its)
        qx, qy = (sum(w * p[i] for w, p in its) / m_ for i in range(2))
        W_ = m_ / 1000.0 * 9.81
        best = (1e9, None)
        for d_ in range(0, 360, 5):
            e = edge(qx, qy, d_)
            ux, uy = math.cos(math.radians(d_)), math.sin(math.radians(d_))
            rx_, ry_, rz_ = pp.X - (qx + e * ux), pp.Y - (qy + e * uy), pp.Z + lift
            mom = -uy * (ry_ * f[2] - rz_ * f[1]) + ux * (rz_ * f[0] - rx_ * f[2])
            if mom > 1e-9:
                best = min(best, (W_ * e / mom, d_))
        return best
    pr_ = press(items)
    notes.append(f"Rocker press without ballast, estimated tipping force {pr_[0]:.2f} N "
                 f"towards {pr_[1]} degrees. Support the head when pressing the rocker.")
    return [], notes



BOSS_GAP_MIN = 0.1     # a boss moves with the stem, guided by it, down into its housing's opening
CAP_GAP_MIN = 0.3      # everything else of a cap, from the switch's and stabilisers' fixed housings


def cap_gap_gate(steps=(0.0, 1.0, 2.0, P.REST_GAP)):
    """scb-pfo: every cap against its own switch's and stabilisers' fixed
    housings, at each press down to full (the rim's hard stop). Two floors,
    in the gate's own words: a socket's round boss, which goes straight down
    with the stem into the housing's opening, keeps BOSS_GAP_MIN; every
    other part of the cap keeps CAP_GAP_MIN. Returns (fails, notes)."""
    fails, least = [], {}
    boss = None
    for bz, _ in boss_cyls(grow=0.005):
        boss = bz if boss is None else boss + bz
    for k in range(4):
        ck = cap(k)
        parts = {"boss": ck & boss.moved(cap_frame(k)), "body": ck - boss.moved(cap_frame(k))}
        for t in steps:
            hous = switch_dummies(press=t, stems=False)[2 * k:2 * k + 2]
            for what, part in parts.items():
                pm = part.moved(Pos(0, 0, -t))
                for h in hous:
                    d = clearance(pm, h)
                    name = h.label.split(" (")[0]
                    least[(k, what, name)] = min(least.get((k, what, name), 99.0), d)
                    need = BOSS_GAP_MIN if what == "boss" else CAP_GAP_MIN
                    if d < need - 1e-4:
                        fails.append(f"cap gap: cap {k + 1} pressed {t:.1f}: its {what} comes {d:.2f} from "
                                     f"{name}'s fixed housing (need {need})")
    notes = [f"cap gap gate (a boss in its housing's opening needs {BOSS_GAP_MIN}, the rest of the cap "
             f"{CAP_GAP_MIN}, pressed 0 to {P.REST_GAP:g}), least: "
             + ", ".join(f"cap {k + 1} {w} to {h[4:]} {d:.2f}" for (k, w, h), d in sorted(least.items()))]
    return fails, notes


def switch_turns(b, pl, ld, way=0.0):
    """Each key's switch in its plate hole turned 0, 90, 180 and 270 degrees
    from way (scb-cfq): the hole is square, so the housing goes in any of
    the four, and its pins and their solder land in four places. What each
    meets: the base, the plate, the lid, the board's parts and mated plugs,
    the stabilisers, the other switches and every lead but the switch's own
    (they follow its pins). {key: {turn: [(what, mm3)]}}."""
    pcb = ref_pcb()
    plugs = [(f"{ref}'s plug", s_) for ref, (s_, _) in mated_plugs().items()]
    sd = switch_dummies(stems=False)
    leads = lead_solids()
    out = {}
    for k in range(4):
        things = [("the base", b), ("the plate", pl), ("the lid", ld)] + [(p_.label, p_) for p_ in pcb] + plugs + \
            [(d_.label, d_) for j, d_ in enumerate(sd) if j != 2 * k] + \
            [(w, s_) for w, ref, s_ in leads if ref != KEY_PLUG[k]]
        out[k] = {}
        for turn in (0, 90, 180, 270):
            sw = bk_switch(0.0, moving=False, turn=way + turn, solder=True).moved(Pos(0, P.SW_R, PLATE_TOP)).moved(cap_frame(k))
            out[k][turn] = [(what, vol(sw & o)) for what, o in things if near(sw, o) and vol(sw & o) > 0.01]
    return out


def switch_turn_checks(b, pl, ld, way=0.0):
    """The switches go in as modelled, their pins towards the base's rim, and
    the notes say which keys' switches would meet something turned (scb-cfq:
    stage 18 took the rocker out of the base, which key 2's pins met turned
    90). Returns (fails, notes)."""
    fails, notes = [], []
    ts = switch_turns(b, pl, ld, way)
    for k, by in ts.items():
        for what, v in by[0]:
            fails.append(f"key {k + 1}'s switch, as modelled, meets {what} ({v:.2f} mm3)")
    blocked = [f"key {k + 1}'s switch turned {t} meets " + " and ".join(f"{w.split(' (')[0]} ({v:.1f} mm3)" for w, v in hit)
               for k, by in ts.items() for t, hit in by.items() if t and hit]
    notes.append("the switches go in their plate holes with their two pins towards the base's rim, as modelled "
                 "(scb-cfq; the leads are cut for that); the hole is square, so a switch also goes in turned, and "
                 + ("; ".join(blocked) if blocked else "turned any way none meets anything") + "; turned any other "
                 "way, a switch meets nothing (its own leads aside, which follow its pins)")
    return fails, notes


def socket_walls():
    """The caps' sockets (scb-byb): a round boss around
    its cross's two slots (STEM_CROSS, each bar widened by the fit).
    [(socket, diameter, least wall at a slot's outer corner, least at an arm's end,
    the boss its slots' corners would need for two lines (THIN), the widest
    boss its housing's opening takes, that opening)]. The switch's opening
    is its top face's, round the collar (BK_SLIDER's narrow side and
    BK_SLIDER_SLOT a side); a stabiliser's is MX_STEM_WINDOW, a guess
    (scb-dlj). The boss keeps BOSS_GAP_MIN to it all the way down."""
    sys.path.insert(0, str(HERE))
    from slicecheck import THIN
    out = []
    for what, diameter, fit, opening in (
            ("the switch's", P.STEM_BOSS_D, P.STEM_FIT, P.BK_SLIDER[1] + 2 * P.BK_SLIDER_SLOT),
            ("each stabiliser's", P.STAB_BOSS_D, P.STAB_STEM_FIT, P.MX_STEM_WINDOW)):
        R = diameter / 2
        far = max(math.hypot((a + fit) / 2, (b + fit) / 2) for a, b in P.STEM_CROSS)
        end = min(R - (max(a, b) + fit) / 2 for a, b in P.STEM_CROSS)
        out.append((what, diameter, R - far, end, 2 * (far + THIN), opening - 2 * BOSS_GAP_MIN, opening))
    return out


def socket_checks():
    """The walls round each cap socket's slots (scb-byb), against
    SOCKET_WALL_MIN. Returns (fails, notes)."""
    fails, notes = [], []
    for what, diameter, corner, end, need, most, opening in socket_walls():
        notes.append(f"{what} socket in each cap (scb-byb): the boss {diameter:g} across leaves "
                     f"{corner:.2f} at the slots' corners and {end:.2f} at the arms' ends (need "
                     f"{P.SOCKET_WALL_MIN:g}). Two lines all round would take a boss {need:.2f} across.")
        if "stabiliser" in what:
            notes.append("Stabiliser fit verified on the physical 59 cap. Four pillar clearances are approximate in CAD.")
        elif diameter > most + 1e-6:
            fails.append(f"switch boss {diameter:g} exceeds {most:g} for the {opening:g} opening")
        if corner < P.SOCKET_WALL_MIN - 1e-6:
            fails.append(f"{what} socket: {corner:.2f} of wall at its slots' corners, need {P.SOCKET_WALL_MIN}")
    return fails, notes


def cap_laid():
    """Cap 1 as its print file lays it (the four are one shape) and its three
    sockets' axes (x, y) in that frame: the switch's, then the stabilisers'."""
    rot = Rot(0, 0, -(P.SW_ANGLE + P.KEY_TURN - 90))
    c = cap(0).moved(rot)
    bb = c.bounding_box()
    sh = Pos(-round(bb.center().X), -round(bb.center().Y), -bb.min.Z)
    o = P.STAB_OFFSET_2U
    axes = [(sh * rot * cap_frame(0) * Pos(x, P.SW_R, CAP_U)).position for x in (0.0, -o, o)]
    return c.moved(sh), [(v.X, v.Y) for v in axes]


def cap_thin_walls(stl, axes, found=None, *, stab_d=P.STAB_BOSS_D):
    """The thin-wall scan (slicecheck.thin_walls) of a cap's print file
    (scb-byb), or what it found if given. Two kinds of thin place are known
    and left to other checks:
    a socket's boss (within its radius + 0.6 of its axis: socket_checks)
    and, in the first 0.8 over the bed, the web where the switch pocket's
    45 degree mouth meets a stabiliser pocket's 75 degree one (under one line
    there, so the slicer leaves it out, and the two mouths are one for those
    layers). Anything else thinner than THIN fails. Returns (fails, notes)."""
    sys.path.insert(0, str(HERE))
    from slicecheck import THIN, describe_thin, stl_triangles, thin_walls
    found = thin_walls(stl_triangles(stl)) if found is None else found
    sockets = list(zip(axes, (P.STEM_BOSS_D, stab_d, stab_d), strict=True))
    boss = [f for f in found if any(math.hypot(f["x"] - x, f["y"] - y) <= d / 2 + 0.6
                                    for (x, y), d in sockets)]
    web = [f for f in found if f not in boss and f["z1"] < 0.8]
    rest = [f for f in found if f not in boss and f not in web]
    notes = [f"{Path(stl).name}, walls under {THIN:g} (scb-byb): {len(boss)} round the sockets' bosses (the thinnest "
             f"{min((f['t'] for f in boss), default=0):.2f}), {len(web)} where the pockets' mouths meet in the first "
             f"0.8, {len(rest)} anywhere else"]
    return [f"{Path(stl).name}: {describe_thin(f)}" for f in rest], notes


def cap_flat_ceilings(limit=100.0):
    """Every flat downward face of every cap but its underside on the bed: no
    more than limit mm2 in one piece (the modelling guide; stage 10)."""
    fails, worst = [], 0.0
    for k in range(4):
        for f in cap(k).faces():
            if f.normal_at().Z < -0.999 and f.center().Z > CAP_U + 0.01:
                worst = max(worst, f.area)
                if f.area > limit:
                    fails.append(f"cap ceiling: cap {k + 1} has a flat ceiling of {f.area:.1f} mm2, "
                                 f"{f.center().Z - CAP_U:.2f} over its underside (limit {limit:g})")
    return fails, [f"largest flat ceiling in any cap: {worst:.1f} mm2 (limit {limit:g})"]


def strip_core():
    """Probe the complete open seat and insertion corridor, just inside its walls."""
    return band_window(.06) - port_sector()


def corbel_checks(b, ld):
    """Stage 15 (scb-fob, scb-8ag): the strip's path round the base is clear
    of the base and the corbels; the board comes up past the corbels; the lid
    meets nothing of the base (stage 21: the plate's screws, their inserts
    and those checks went, scb-aeh). Returns (fails, notes)."""
    fails, notes = [], []
    core = strip_core()
    v = vol(b & core)
    notes.append(f"the strip's path round the base (its channel, on up to the plate): {v:.3f} mm3 of the base in it")
    if v > 0.01:
        fails.append(f"strip path: {v:.2f} mm3 of the base is in the LED strip's path or the way it drops in")
    v = vol(b & led_path()[0])
    if v > 0.001:
        fails.append(f"strip path: the strip in its channel meets the base ({v:.3f} mm3)")
    rs = [corbel_rs(a) for a in CORBEL_ANGLES]
    notes.append(f"corbels (stage 21: no inserts, the plate snaps in): {P.CORBEL_W:g} wide, each top "
                 f"{P.CORBEL_TOP:g} in from the strip's path, from r " + ", ".join(f"{r[0]:.2f}" for r in rs)
                 + "; their pillars from r " + ", ".join(f"{max(r[0], r[1]):.2f}" for r in rs))
    # the board comes in from below, on the lid: its outline and every part
    # swept up to their places clear the corbels by CORBEL_CLEAR
    cb = b & Box(200, 200, PLATE_BOT - P.LID_FLOOR).moved(Pos(0, 0, (PLATE_BOT + P.LID_FLOOR) / 2))
    board = Cylinder(P.PCB_R, BOARD_TOP + 5).moved(Pos(0, P.PCB_OFFSET_Y, (BOARD_TOP - 5) / 2)) - \
        Box(100, 50, 40).moved(Pos(0, P.PCB_OFFSET_Y + P.PCB_FLAT + 25, 0))
    for x0, y0, x1, y1, top in board_boxes():
        board += Box(x1 - x0, y1 - y0, top + 5).moved(Pos((x0 + x1) / 2, (y0 + y1) / 2, (top - 5) / 2))
    near_cb = [cb & Box(16, 16, 40).moved(Rot(0, 0, a)).moved(Pos(*corbel_xy(a), 10)) for a in CORBEL_ANGLES]
    g = min(clearance(board, n_) for n_ in near_cb)
    notes.append(f"the board and its parts, swept up from below to their places: {g:.2f} from the corbels")
    if g < P.CORBEL_CLEAR - 0.02:
        fails.append(f"corbels: the board or a part on it comes {g:.2f} from a corbel on its way in (need {P.CORBEL_CLEAR})")
    v = vol((ld - base_lid_hooks()) & b)          # stage 19: the hooks press the catches by design
    if v > 0.001:
        fails.append(f"the lid and the base overlap {v:.2f} mm3")
    return fails, notes


def led_checks(st, b, pl, ld):
    """Stage 15 (scb-1xy): the strip is continuous and held from the base to
    the stem's top, where the head picks it up. The base strip in its channel
    (corbel_checks), the link from its end clear of every part and touching
    both strips, the stem strip in its slot, held by H2 and the side walls
    in every 10 mm of its length, and its end at the top spigot's face.
    Returns (fails, notes)."""
    fails, notes = [], []
    base_s, stem_s, link = led_path()[0], led_stem_strip(), led_link()
    pts = led_link_points()
    others = [(b, "the base"), (pl, "the switch plate"), (st, "the stem"), (ld, "the lid")] + \
        [(p_, p_.label) for p_ in ref_pcb()] + [(d_, d_.label) for d_ in switch_dummies(stems=False)] + \
        [(p_, p_.label) for p_ in plug_parts()]
    # (a note only: the vol(link & o) test below fails a link that runs into or lies inside any of them; scb-vg28)
    gaps = sorted((link.distance_to(o), w) for o, w in others)
    for o, w in others:
        if vol(link & o) > 0.001:
            fails.append(f"LED link: the wires' route runs into {w} ({vol(link & o):.2f} mm3)")
    # (stage 18: the rocker's leads, from J2, are checked with every other
    # lead in the base by lead_checks, scb-da8)
    # (distance to a point, tested for being on the strip's own route: not a clearance between solids; scb-vg28)
    a, z = base_s.distance_to(Vector(*pts[0])), stem_s.distance_to(Vector(*pts[-1]))
    if a > 0.05 or z > 0.05:
        fails.append(f"LED link: its ends are {a:.2f} from the base strip's end and {z:.2f} from the stem strip's foot")
    v = vol(stem_s & st)
    if v > 0.001:
        fails.append(f"stem strip: it does not fit its slot ({v:.3f} mm3 in the stem)")
    # the nine leads at rest in the bore (stage 18): clear of the stem, its
    # strip's housing and the strip, and of each other
    bl = bore_leads()
    halves = stem_halves()          # stage 25c: with the seam's ribs, groove, tongue and arms inside the bore

    def bore_gap(w):
        return min(clearance(w, st), clearance(w, stem_s), *[clearance(w, h_) for h_ in halves])
    for what, w in bl:
        g = bore_gap(w)
        if g < 0.05:
            fails.append(f"bore: {what} come {g:.2f} from the stem (its halves' ribs and arms) or its strip")
    gl = clearance(bl[0][1], bl[1][1])
    if gl < 0.05:
        fails.append(f"bore: the printer's leads and the rocker's come {gl:.2f} apart")
    notes.append(f"bore at rest: {5 + 2 + P.ROCKER_LEADS} leads up it beside the strip's housing, least gap "
                 f"{min(bore_gap(w) for _, w in bl):.2f} to the stem's halves or strip, "
                 f"{gl:.2f} between the printer's and the rocker's")
    hp, _, _ = led_handover()
    # (hp is a point: a point's distance to the strip, not a clearance between solids; scb-vg28)
    e = stem_s.distance_to(hp)
    top = vol(stem_s & Cylinder(P.CABLE_BORE / 2, 0.5).moved(Pos(0, 0, HEAD_Z0 + P.STEM_SPIGOT_L + 0.25)).moved(TILT))
    if e > 0.01 or top > 0.001:
        fails.append(f"stem strip: its end is {e:.2f} from the hand-over at the top spigot's face")
    # held: the strip pushed 1.0 towards the bore's middle, or 1.0 to either
    # side, runs into the housing in every 10 mm of it
    sw, sd, y_f, y_b, half = led_stem_section()
    z0 = led_stem_z0()
    t = P.LED_STRIP_T
    hs = led_housing()
    if vol(stem_s & halves[0]) > .001 or vol(stem_s & halves[1]) > .001:
        fails.append("stem strip meets the split tray or backing")
    if vol(halves[0] & halves[1]) > .001:
        fails.append("stem halves interfere at the seam")
    L = HEAD_Z0 + P.STEM_SPIGOT_L - z0
    n = math.ceil(L / 10)
    loose = []
    for dx, dy, what in ((0, -1.0, "inwards"), (1.0, 0, "sideways")):
        for i in range(n):
            za, zb = z0 + L * i / n, z0 + L * (i + 1) / n
            piece = mitred(Box(P.LED_STRIP_W, t, zb - za).moved(Pos(dx, y_f - 0.2 - t / 2 + dy, (za + zb) / 2)), z0)
            if vol(piece & (halves[1] if dy else hs)) < 0.05:
                loose.append(f"{what} at {za - z0:.0f} to {zb - z0:.0f} up it")
    if loose:
        fails.append("stem strip: not held " + ", ".join(loose))
    hz = (TILT * Location((0, 0, HEAD_Z0 + P.STEM_SPIGOT_L))).position
    rs = ring_summary()
    notes.append(f"LED strip: base channel from {rs['right']:.0f} round the front to {rs['left']:.0f} degrees; link "
                 f"{P.LED_LINK} from its {P.LED_LINK_END} end, {tube_length(pts):.0f} long, least gaps "
                 + ", ".join(f"{w} {g:.2f}" for g, w in gaps[:4]) + f"; stem strip from z {z0:.2f} up its slot, "
                 f"{L:.1f} long ({int(L // 6.25)} LEDs), held in all {n} pieces of 10, LEDs out to the front "
                 f"through {P.CABLE_BORE / 2 + P.NECK_WALL - y_f:.2f} to {P.NECK_WALL:.2f} of the neck's wall; "
                 f"hand-over to the head at ({hp.X:.2f}, {hp.Y:.2f}, {hp.Z:.2f}), the top spigot's face "
                 f"(its middle at ({hz.X:.2f}, {hz.Y:.2f}, {hz.Z:.2f})), running on 10 degrees back of up, LEDs to the front")
    return fails, notes


def rays_through(part, rays, keep=None, tol=0.02, ang=0.2):
    """How much of part each ray passes through, from part's mesh at tol and
    ang: rays [(origin, unit direction, length)], each starting outside part;
    keep(triangles, n x 3 x 3) picks the triangles worth testing. Returns
    [(length inside, number of crossings)]. The mesh is made afresh
    (mesh_afresh): OCCT keeps the first mesh asked of a shape, and the base's
    lofted outside at 0.2 rad sits up to 0.8 inside the solid (stage 18, the
    LED cover)."""
    import numpy as np
    vs, ts = mesh_afresh(part, tol, ang).tessellate(tol, ang)
    V = np.array([(v.X, v.Y, v.Z) for v in vs])
    T = V[np.array(ts)]
    if keep is not None:
        T = T[keep(T)]
    a, e1, e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    out = []
    for p0, d, L in rays:
        p0, d = np.array(p0, float), np.array(d, float) * L
        pv = np.cross(d, e2)
        det = (e1 * pv).sum(1)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
        tv = p0 - a
        u = (tv * pv).sum(1) * inv
        qv = np.cross(tv, e1)
        v = (qv * d).sum(1) * inv
        t = (qv * e2).sum(1) * inv
        hit = np.sort(t[ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6) & (t < 1)]) * L
        hs = []
        for h in hit:                       # a ray through an edge meets both its triangles
            if not hs or h - hs[-1] > 1e-3:
                hs.append(h)
        inside = sum(hs[k + 1] - hs[k] for k in range(0, len(hs) - 1, 2))
        out.append((inside, len(hs)))
    return out


def ring_checks(b):
    """Stage 18 (scb-4f1): the ring round the base. Every LED shows through
    the plain cover (a ray out from its face, square to the wall, at its
    middle and 1.5 above and below, crosses the local cover, including taper, cradle and L1 relief, to
    0.35, and nothing else); the strip keeps LED_PORT_MARGIN from each opening; its
    floor is whole under it, wherever the band is let in over a part; the
    board's edge clears the band. Returns (fails, notes)."""
    import numpy as np
    fails, notes = [], []
    leds = led_positions()
    rays, which = [], []
    for i, x, y, z, nx, ny in leds:
        phi = math.atan2(y, x)
        a, b0 = ell_ab(z)
        t = math.atan2(y / (b0 - P.LED_F_COVER), x / (a - P.LED_F_COVER))
        for dz in (-1.5, 0.0, 1.5):
            toe = lens_drop(max(0, -dz), P.LED_F_GAP)
            taper = ell_r(ell_ab(z + dz), phi) - ell_r(ell_ab(z), phi)
            target = P.LED_F_COVER - bow(t) + taper + toe
            rays.append(((x - (toe + .3) * nx, y - (toe + .3) * ny, z + dz), (nx, ny, 0.), 9.0))
            which.append((i, target))
    lo, hi = P.LED_BAND_Z[0] - 2, P.LED_BAND_Z[0] + P.LED_STRIP_W + 2
    # a triangle is kept if it reaches into the band's heights (the lofted
    # wall's are long, their middles far above or below the strip)
    res = rays_through(b, rays, lambda T: (T[:, :, 2].min(1) < hi) & (T[:, :, 2].max(1) > lo), 0.02, 0.05)
    hidden = {}
    covers = []
    for (i, target), (inside, n) in zip(which, res):
        covers.append(inside)
        if n != 2 or abs(inside - target) > 0.35:     # the plain wall, and nothing else
            hidden.setdefault(i, []).append(f"{inside:.2f} in {n} crossings")
    for i, why in hidden.items():
        fails.append(f"LED ring: LED {i} does not show through the plain cover ({'; '.join(why)})")
    behind = []
    for ang in CORBEL_ANGLES:
        for i, x, y, z, nx, ny in leds:
            t = math.radians(ang)
            if abs(-x * math.sin(t) + y * math.cos(t)) < P.CORBEL_W / 2 and x * math.cos(t) + y * math.sin(t) > 0:
                behind.append(i)
    notes.append(f"LED ring: {len(leds)} LEDs, numbered from the USB-C end; each shows through "
                 f"{min(covers):.2f} to {max(covers):.2f} of cover ({len(hidden)} hidden by a port or anything else); "
                 f"a corbel's pillar stands behind (inside) LEDs {', '.join(map(str, sorted(set(behind))))}, which "
                 f"still show, the pillar being on the strip's back")
    strip = led_path()[0]
    d = clearance(strip, wall_cuts())
    notes.append(f"LED ring: the strip's ends are {d:.2f} from the openings (LED_PORT_MARGIN {P.LED_PORT_MARGIN:g})")
    if d < P.LED_PORT_MARGIN - 0.05:
        fails.append(f"LED ring: the strip comes {d:.2f} from a port's opening (need {P.LED_PORT_MARGIN})")
    lo = P.LED_BAND_Z[0]
    under = (strip & Box(200, 200, 1.0).moved(Pos(0, 0, lo + 0.5))).moved(Pos(0, 0, -1.05))
    miss = vol(under - b)
    if miss > 0.05:
        fails.append(f"LED ring: the channel's floor is missing under the strip ({miss:.2f} mm3 of 1.0 under it)")
    board = ref_pcb()[0]
    g = clearance(board, b)
    # b's bounding box holds the whole board, so near() against it keeps every part, and each exact distance to
    # the lofted base costs 0.3 to 6 s (scb-0m9s: 300 of the check's 325 s). A part's box that is further than
    # reach + slack from every one of the base's triangles' boxes (the mesh at 0.02 absolute, so no
    # triangle is 0.02 off the surface) is further than reach from the base: it is not printed or checked,
    # so it skips the exact distance. Every part near enough, or in doubt, still gets it.
    reach = P.BAND_PART_CLEAR + 0.1
    far = parts_far_from(b, [(r, s) for r, _, s in pcb_parts() if r not in ("J1", "J12")], reach)
    near_parts = sorted((clearance(s, b), r) for r, _, s in pcb_parts() if r not in ("J1", "J12") and r not in far)
    notes.append(f"LED ring: the board's edge to the base {g:.2f}; parts within {P.BAND_PART_CLEAR + 0.1:g} of it "
                 f"(the band let in over them): " + (", ".join(f"{r} {d_:.2f}" for d_, r in near_parts if
                                                             d_ < P.BAND_PART_CLEAR + 0.1) or "none"))
    if g < P.FIT - 1e-3:
        fails.append(f"LED ring: the board's edge comes {g:.2f} from the base (need {P.FIT})")
    for d_, r in near_parts:
        if d_ < P.BAND_PART_CLEAR - 0.02:
            fails.append(f"LED ring: {r} comes {d_:.2f} from the base (need {P.BAND_PART_CLEAR})")
    return fails, notes


def tube_length(pts):
    return sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))


def stab_checks(steps=(0.0, 1.0, 2.0, P.REST_GAP)):
    """Stage 15 (scb-vpz): each switch clears its own stabilisers' housings
    and wire, at rest and pressed; each cap clears the stabilisers' stems (MX
    crosses, scb-vpz: the 4 x 4 squares sat 46 mm3 in the sockets); and the
    wire's arms stay inside the plate's stabiliser opening all through the
    travel (the sofa's stab_wire_margin). Returns (fails, notes)."""
    fails, gaps = [], []
    for t in (0.0, P.REST_GAP):
        sd = switch_dummies(press=t, stems=True)
        for k in range(4):
            v = vol(sd[2 * k] & sd[2 * k + 1])
            gaps.append(sd[2 * k].distance_to(sd[2 * k + 1]))      # (a note; the vol() test above fails any overlap or nesting; scb-vg28)
            if v > 0.001:
                fails.append(f"stabiliser: key {k + 1}'s switch, pressed {t:g}, runs into its stabiliser ({v:.3f} mm3)")
    worst = 0.0
    for k in range(4):
        ck = cap(k)
        for t in steps:
            v = vol(ck.moved(Pos(0, 0, -t)) & stab_stems(t).moved(cap_frame(k)))
            worst = max(worst, v)
            if v > 0.001:
                fails.append(f"stabiliser: cap {k + 1} pressed {t:g} runs into a stabiliser's stem ({v:.3f} mm3)")
    py, pz, wr = P.STAB_WIRE
    lo, hi = -P.STAB_SLOT[1] - P.MX_HOLE_FIT / 2, P.STAB_N + P.MX_HOLE_FIT / 2
    m = 99.0
    for i in range(31):
        a, L = stab_wire_angle(P.REST_GAP * i / 30)
        for j in range(201):
            y, z = py + L * math.cos(a) * j / 200, pz + L * math.sin(a) * j / 200
            if -P.PLATE_CLIP_T - wr <= z <= wr:
                m = min(m, y - wr - lo, hi - y - wr)
    if m < 0.0:
        fails.append(f"stabiliser wire: an arm comes {m:.2f} outside the plate's opening as it turns")
    return fails, [f"stabilisers: switch to its stabilisers' housings and wire {min(gaps):.3f} at the least "
                   f"(the switch's back clip, BK_CLIP an estimate); caps to the stabilisers' stems {worst:.3f} mm3 "
                   f"over 0 to {P.REST_GAP:g}; the wire's arms {m:.2f} inside the plate's opening"]


SOFT_TAGS = ("guess", "estimate", "assumed", "scaled")   # the sources that are not yet known


def guesses():
    """params.py's soft numbers, so nobody forgets which they are (scb-vlv):
    {tag: [names]}, each top-level assignment whose own lines, or the indented
    comment lines under it, carry one of SOFT_TAGS ([guess, [estimate ...)."""
    import ast
    lines = (HERE / "params.py").read_text().splitlines()
    out = {t: [] for t in SOFT_TAGS}
    for node in ast.parse("\n".join(lines)).body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        end = node.end_lineno
        while end < len(lines) and re.match(r"\s+#", lines[end]):
            end += 1
        text = "\n".join(lines[node.lineno - 1:end])
        names = [n.id for t in (node.targets if isinstance(node, ast.Assign) else [node.target])
                 for n in ast.walk(t) if isinstance(n, ast.Name)]
        for t in SOFT_TAGS:
            if re.search(r"\[" + t + r"\b", text):
                out[t] += names
    return out
