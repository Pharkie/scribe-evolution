"""Scribe Evolution enclosure — groups."""
from __future__ import annotations

import params as P
import math
from build123d import Axis, Box, Cylinder, Plane, Pos, Rot, extrude, fillet
from cad_arrows import arrow_checks
from cad_base import (
    CORBEL_ANGLES, base, lip_rs, lip_top, lip_wall_least, oval, plate_cavity, plate_outline,
    plate_wall_least, port_cut, port_gap_x, port_openings, ring_summary, taper_ab, taper_fit,
)
from cad_caps import POCKET_D, cap, pocket_rects, pockets
from cad_checks import (
    ballast_checks, base_snap_checks, board_hold_checks, cap_flat_ceilings, cap_gap_gate, corbel_checks,
    lead_checks, led_checks, plate_back_checks, plate_hook_checks, ring_checks, socket_checks, stab_checks,
    stem_joint_checks, switch_turn_checks, tip_check,
)
from cad_common import (
    BOARD_TOP, BOARD_Z, CAP_U, PLATE_BOT, PLATE_TOP, POLE_TOP, RIM_Z, cap_frame, clearance, dome_h, near,
    vol,
)
from cad_head import head
from cad_head_checks import head_checks
from cad_joints import bore_blocked, bore_passes, bundle_d, rocker_bore_options
from cad_lid import LID_FLOOR_PLAIN_GAP, arc_band, base_lid_arms, base_lid_hooks, lid
from cad_pcb import PCB, pcb_box, pcb_parts, pin_field, ref_pcb
from cad_plate import (
    plate, plate_hook_at, plate_hook_sizes, plate_margins, snap_strain, stem_hook_span, stop_ribs,
)
from cad_stem import foot_wall, stem, stem_plain, stem_top_gap
from cad_stem_halves import seam_checks
from cad_stem_joints import foot_on_plate, seat_root
from cad_stem_play import stem_held_checks, stem_joint_parts, stem_keyed_checks
from cad_switches import bk_moving, switch_dummies
from cad_wiring import LEAD_ROUTES


def stack_checks():
    fails, notes = [], []
    # stack-up
    sw_bottom = PLATE_TOP - P.MX_BELOW - P.MX_PINS - P.MX_SOLDER
    notes += [f"rim (hard stop) z {RIM_Z:.2f}; cap underside at rest z {CAP_U:.2f}",
              f"switch plate z {PLATE_BOT:.2f} to {PLATE_TOP:.2f}; MX housing to z {PLATE_TOP - P.MX_BELOW:.2f}, "
              f"pins and solder to z {sw_bottom:.2f}",
              f"board z {BOARD_Z:.2f} to {BOARD_TOP:.2f} (the real RevA, {len(PCB['parts'])} parts); tallest part "
              f"(J12) top z {pcb_box('J12')[5]:.2f}",
              f"cap: outer edge z {CAP_U + P.CAP_SKIRT:.2f}, inner top z {POLE_TOP:.2f}; pocket {POCKET_D:.2f} deep",
              f"travel to the rim {P.REST_GAP:.2f}; actuation {P.MX_ACTUATION[0]} +- {P.MX_ACTUATION[1]}",
              f"Baby Kangaroo: top face z {PLATE_TOP + P.BK_FACE_Z:.2f}, collar top {PLATE_TOP + P.BK_COLLAR_Z:.2f} "
              f"({P.CAP_SEAT - P.BK_COLLAR_Z:.2f} under the cap's underside at rest), stem tip "
              f"{PLATE_TOP + P.BK_TIP_Z:.2f} ({P.CAP_SEAT + P.STEM_DEPTH - P.BK_TIP_Z:.2f} short of the socket's floor)"]
    if P.CAP_SEAT < P.BK_COLLAR_Z:
        fails.append(f"switch: the cap's underside {P.CAP_SEAT:.2f} is below the collar top {P.BK_COLLAR_Z:.2f}")
    r_i, r_t = lip_rs()
    z0, ab0, (sa, sb), tau, z_top = taper_fit()
    wl, wd = lip_wall_least()
    cav = min(plate_cavity())
    notes.append(f"lip: inside r {r_i:.2f} (the plate's cavity {cav:.2f}), straight up; outside the flank's taper "
                 f"carried on from the rim (slope {sa:.3f}, {sb:.3f} a mm along x, y, easing over {tau:.2f}) to "
                 f"{taper_ab(z_top)[0]:.2f} x {taper_ab(z_top)[1]:.2f} at z {z_top:.2f}; thinnest wall {wl:.2f} at "
                 f"{wd} degrees; caps out to r {P.BTN_R_OUT:.2f}, {P.LIP_GAP:.2f} inside it")
    if wl < P.LIP_WALL_MIN - 0.01:
        fails.append(f"lip: its wall is {wl:.2f} at {wd} degrees (need {P.LIP_WALL_MIN})")
    if abs(r_i - cav) > 0.02:
        fails.append(f"lip: its inside r {r_i:.2f} is not the plate's cavity {cav:.2f}")
    if P.REST_GAP < sum(P.MX_ACTUATION) + 0.3:
        fails.append(f"rim stops the cap at {P.REST_GAP} before a late switch actuates ({sum(P.MX_ACTUATION)} + 0.3)")
    top, ref = max((s.bounding_box().max.Z, r) for r, _, s in pcb_parts())
    if top > PLATE_BOT - 0.5:
        fails.append(f"board: {ref}'s top {top:.2f} within 0.5 of the plate's underside {PLATE_BOT:.2f}")
    return fails, notes


def board_export_checks():
    """Gate the analytic PCB and pin reliefs against the current STEP export."""
    fails = []
    board = PCB["board"]
    for name, actual, expected in (
        ("left", board["x"][0], -P.PCB_R), ("right", board["x"][1], P.PCB_R),
        ("front", board["y"][0], -P.PCB_R), ("flat", board["y"][1], P.PCB_FLAT),
        ("thickness", board["t"], P.PCB_T),
    ):
        if abs(actual - expected) > 0.05 + 1e-9:
            fails.append(f"board {name}: STEP {actual:g}, model {expected:g} (tolerance 0.05)")
    for part in PCB["parts"]:
        if part["under"] >= 0:
            continue
        ref = part["ref"]
        if -part["under"] > P.PCB_UNDER_MAX:
            fails.append(f"{ref}: pins reach {-part['under']:g} below PCB (limit {P.PCB_UNDER_MAX:g})")
        if ref not in P.PCB_PIN_FIELDS or "pin_box" not in part:
            fails.append(f"{ref}: missing PCB_PIN_FIELDS entry or exported pin_box")
            continue
        x0, y0, x1, y1, r = P.PCB_PIN_FIELDS[ref]
        left, bottom, right, top = part["pin_box"]
        # pin_field rounds the rectangle of pad centres by the pad radius.
        dx, dy = max(0, x0 - left, right - x1), max(0, y0 - bottom, top - y1)
        if math.hypot(dx, dy) > r + 1e-6:
            fails.append(f"{ref}: STEP pin bounds {part['pin_box']} exceed PCB_PIN_FIELDS")
    return fails, ["board: checked RevA outline, thickness, pin depths and pin bounds against STEP export"]


def board_pin_checks():
    fails, notes = [], []
    # the board's pins clear the lid by PIN_CLEAR, under every connector (stage
    # 6: the board is 1.15 lower, and the old check knew no pins' places)
    ld = lid()[0]
    notes.append(f"board pins to the lid: {BOARD_Z - P.PCB_UNDER_MAX - (P.LID_FLOOR - P.LID_RELIEF):.2f} "
                 f"over the relief, {LID_FLOOR_PLAIN_GAP():.2f} where the floor is not let down")
    for n, f in P.PCB_PIN_FIELDS.items():
        col = pin_field(f, 0.0, BOARD_Z - P.PCB_UNDER_MAX - P.PIN_CLEAR, P.PIN_CLEAR + P.PCB_UNDER_MAX)
        if vol(col & ld) > 0.001:
            fails.append(f"pins: {n}'s pins come within {P.PIN_CLEAR} of the lid ({vol(col & ld):.2f} mm3)")
    return fails, notes


def cap_pocket_checks():
    fails, notes = [], []
    # the cap is thick enough over each socket and the pocket
    o = P.STAB_OFFSET_2U
    for x in (0, o):
        r = math.hypot(x, P.SW_R) + (P.STAB_BOSS_D if x else P.STEM_BOSS_D) / 2
        roof = P.CAP_SKIRT + dome_h(r) - P.STEM_DEPTH
        if roof < P.CAP_ROOF:
            fails.append(f"cap roof over the socket at r {r:.1f} is {roof:.2f}, need {P.CAP_ROOF}")
    # the pocket stays inside the cap: CAP_INNER_WALL to the inner edge, and
    # clear of the split edges (the nearest point of each rectangle, in the frame)
    for u0, u1, v0, v1 in pocket_rects():
        r_in = math.hypot(0.0 if u0 <= 0 <= u1 else min(abs(u0), abs(u1)), v0)
        if r_in - P.BTN_R_IN < P.CAP_INNER_WALL - 1e-6:
            fails.append(f"pocket comes {r_in - P.BTN_R_IN:.2f} from the cap's inner edge, need {P.CAP_INNER_WALL}")
        for u, v in ((u0, v0), (u1, v0), (u0, v1), (u1, v1)):
            a = math.radians(P.SW_ANGLE + P.KEY_TURN - P.SPLIT_TURN) + math.atan2(-u, v)
            r = math.hypot(u, v)
            for edge in (r * math.sin(a), r * math.cos(a)):     # distance to the cap's two splits
                if edge - P.BTN_SPLIT_GAP / 2 < 2.0:
                    fails.append(f"pocket corner ({u:.1f}, {v:.1f}) comes {edge - P.BTN_SPLIT_GAP / 2:.2f} from a split edge")
    notes.append("pocket closed: " + ", ".join(f"{math.hypot(0.0 if u0 <= 0 <= u1 else min(abs(u0), abs(u1)), v0) - P.BTN_R_IN:.2f}"
                                             for u0, u1, v0, v1 in pocket_rects()) + " from the inner edge")
    # the roof over each pocket: up its outer corners' hips, from the mouth
    # to the flat top, where the dome is lowest
    roof, r_po = 99.0, 0.0
    for u, v, a, b, a1, b1, d in pockets():
        for i in range(21):
            f = i / 20
            w = d * f
            r = math.hypot(abs(u) + a + (a1 - a) * f, v + b + (b1 - b) * f)
            if P.CAP_SKIRT + dome_h(r) - w < roof:
                roof, r_po = P.CAP_SKIRT + dome_h(r) - w, r
    notes.append(f"thinnest cap roof: over a pocket's outer corner (r {r_po:.1f}) {roof:.2f}")
    if roof < P.CAP_ROOF:
        fails.append(f"cap roof over a pocket's outer corner is {roof:.2f}, need {P.CAP_ROOF}")
    rs = ring_summary()
    notes.append(f"LED ring (scb-4f1): the channel runs from {rs['right']:.1f} degrees round the front to "
                 f"{rs['left']:.1f} (polar), {rs['lit_deg']:.1f} of 360 degrees ({100 * rs['lit_deg'] / 360:.0f}%), "
                 f"{rs['length']:.0f} long along the LEDs' face of {rs['full']:.0f} all round: {rs['n']} LEDs at "
                 f"{P.LED_PITCH:g}; the gap at the ports is {rs['gap_deg']:.1f} degrees, x {port_gap_x()[0]:.2f} to "
                 f"{port_gap_x()[1]:.2f}, the room of {rs['gap_leds']:.1f} LEDs")
    for what, ok, note in bore_passes():
        notes.append(note)
        if not ok:
            fails.append(f"the openings into the base (the switch plate's hole) and the head (its sleeve), both the "
                         f"bore's {P.CABLE_BORE} round, do not pass {what}")
    opts, bore, wall = rocker_bore_options()
    notes.append("the rocker's leads the other ways (scb-d5u): " + "; ".join(
        f"{w}: {left:.2f} left against {need:.2f}" + (" (passes)" if left >= need else " (does not pass)")
        for w, left, need in opts) + f". The housing would pass a bore of {bore:.2f}, leaving the neck "
        f"{wall:.2f} of wall (NECK_WALL {P.NECK_WALL:g}); at rest the bore holds "
        f"{5 + 2 + P.ROCKER_LEADS} leads ({bundle_d(5 + 2 + P.ROCKER_LEADS):.2f} round) beside the strip's housing")
    # the plate past every key cutout (stage 5: the first test print broke at a
    # stabiliser opening's far corner, 0.13 from the plate's edge)
    for k, (least, mx) in enumerate(plate_margins()):
        notes.append(f"plate past key {k + 1}'s cutouts: {least:.2f} at the least (a stabiliser's far corner), "
                     f"{mx:.2f} past the MX hole")
        if least < P.PLATE_MARGIN_MIN - 1e-6:
            fails.append(f"plate margin: key {k + 1}'s cutouts come {least:.2f} from the plate's edge "
                         f"(need {P.PLATE_MARGIN_MIN})")
    pa, pb = plate_outline()
    w, wz, wd = plate_wall_least()
    notes.append(f"plate {2 * pa:.2f} x {2 * pb:.2f}; the base's inside above it {2 * (pa + P.PLATE_EDGE_FIT):.2f} x "
                 f"{2 * (pb + P.PLATE_EDGE_FIT):.2f}, straight up to the rim; thinnest wall there {w:.2f} "
                 f"(z {wz}, {wd} degrees)")
    if w < P.PLATE_WALL - 0.01:
        fails.append(f"the base wall beside the plate is {w:.2f} at z {wz}, {wd} degrees (need {P.PLATE_WALL})")
    s = snap_strain()
    notes.append(f"the stem's snap strain going in {100 * s:.2f}% at its hook's near end, "
                 f"{stem_hook_span()[0]:.1f} from the root (limit {100 * P.SNAP_STRAIN_MAX:.1f}%)")
    if s > P.SNAP_STRAIN_MAX:
        fails.append(f"snap strain {s:.4f} over {P.SNAP_STRAIN_MAX}")
    if P.SNAP_BACK < P.SNAP_HOOK + 0.1:
        fails.append(f"a snap arm bends {P.SNAP_HOOK + 0.1:.1f} going in, into a gap {P.SNAP_BACK} behind it")
    # the one hook (stage 21, scb-fa4): what is left of its overlap after the part's float,
    # 0.1 of print error and the preload, and the room behind its arm
    over = P.HOOK_PROUD - P.HOOK_FIT
    held = over - P.HOOK_PRELOAD - P.HOOK_FLOAT - 0.1
    notes.append(f"the one hook (HOOK_*): {P.HOOK_PROUD:g} proud, {P.HOOK_W:g} wide at a {P.HOOK_ARM:g} arm's tip, "
                 f"{P.HOOK_LEAD:g} degree lead-in, {P.HOOK_BACK:g} degree back face; it overlaps its catch {over:.1f} "
                 f"with the arm straight, {over - P.HOOK_PRELOAD:.1f} home, {held:.2f} after {P.HOOK_FLOAT:g} of float "
                 f"and 0.1 of print error (need {P.HOOK_HELD:g}); {P.HOOK_ROOM:g} behind its arm, which bends "
                 f"{over + 0.1:.1f} going in")
    if held < P.HOOK_HELD - 1e-9 or P.HOOK_ROOM < over + 0.1 + 0.5 - 1e-9:
        fails.append(f"the one hook: {held:.2f} of overlap left after the float, print error and preload (need "
                     f"{P.HOOK_HELD}), or {P.HOOK_ROOM} behind its arm for {over + 0.1:.1f} of bend and 0.5 open")
    return fails, notes


def stem_overlap_checks():
    fails, notes = [], []
    # each spigot seats in its socket: nothing of one inside the other
    # (stage 2's hooks sat 0.7 below their groove; seen to fail before the fix)
    # Since scb-ft4s the stem's crush ribs bite STEM_RIB_BITE into each socket and its hooks bear on their
    # grooves STEM_PRELOAD early, by design: so the same limit is asked of the stem drawn without
    # those two, and what they bite is told apart from it.
    st = stem()[0]
    bare = stem_plain(True, ribs=False, preload=False)[0]
    hp = head()
    bites = []
    for other, what in ((hp[0], "the head body"), (hp[1], "the head lid"), (plate()[0], "the switch plate")):
        v = vol(bare & other)
        if v > 0.01:
            fails.append(f"the stem and {what} overlap {v:.2f} mm3: a spigot cannot seat")
        bites.append(f"{what} {vol(st & other):.2f}")
    notes.append("the stem home, its ribs and sprung hooks aside, is clear of every part; with them it bites "
                 + ", ".join(bites) + " mm3")
    return fails, notes


def stem_clearance_checks():
    fails, notes = [], []
    st = stem()[0]
    # the stem is solid under its tilted top all round the spigot's foot, so
    # the spigot and the head's floor sit on it (scb-j1e: the front of the
    # top was the head flare loft's flat end, up to 0.9 under the plane)
    v = stem_top_gap(st)
    notes.append(f"the stem under its tilted top, round the spigot: {v:.3f} mm3 missing")
    if v > 0.01:
        fails.append(f"the stem's tilted top is not flat round the spigot: {v:.2f} mm3 missing under it")
    # the foot's wall over its socket (scb-ah0: the flare is squeezed down
    # onto it), and the caps at rest clear the real stem, not just the pole
    w = foot_wall()
    where = f"on the plate, the stem's end down into it to z {seat_root() - P.STEM_SPIGOT_L:.2f}"
    notes.append(f"the stem's foot: pole to z {POLE_TOP:.2f}, flare {P.STEM_FLARE_H:g} to the neck at z "
                 f"{POLE_TOP + P.STEM_FLARE_H:.2f}; socket {P.STEM_SPIGOT_L:.1f} deep, {where}; least wall {w:.2f}")
    if w < P.SLEEVE_WALL - 1e-6:
        fails.append(f"the stem's foot is {w:.2f} thick over its socket (need {P.SLEEVE_WALL})")
    by = [st, foot_on_plate()]                                # its foot is the plate's
    cs0 = min(clearance(cap(k), s) for k in range(4) for s in by)
    notes.append(f"caps at rest to the stem and its foot: {cs0:.2f} at the least")
    if cs0 < P.CAP_CLEAR - 1e-6:
        fails.append(f"a cap at rest comes {cs0:.2f} from the stem (need {P.CAP_CLEAR})")
    # Check each manufactured half, including the jaws, in both meshes.
    for index, half in enumerate(stem(split=True), 1):
        for pf, what in ((True, "print"), (False, "viewer")):
            n, blocked = bore_blocked(half, pf, lanes=True)
            name = f"stem_h{index} {what} mesh"
            notes.append(f"{name}: {n - len(blocked)} of {n} wire and LED lane rays pass")
            for p0, hit in blocked[:3]:
                fails.append(f"{name}: bore ray from {p0} meets a triangle at {hit}")
    return fails, notes


def travel_checks():
    fails, notes = [], []
    # each cap clears its neighbours, the pole and the lip all through its
    # travel, and never runs into the base (the plate's stop rib stops it at REST_GAP)
    cs = [cap(k) for k in range(4)]
    pole = Cylinder(P.POLE_R, POLE_TOP - PLATE_TOP).moved(Pos(0, 0, (POLE_TOP + PLATE_TOP) / 2))
    lip_ = base()[0] & Box(200, 200, 20).moved(Pos(0, 0, RIM_Z + 10.01))  # the lip above the rim
    b = base()[0]
    least = {}
    b_top = b & Box(200, 200, 16).moved(Pos(0, 0, RIM_Z))                # the base near the caps
    for t in (0.0, 0.75, 1.5, 2.25, P.REST_GAP - 0.01):
        moved = cs[0].moved(Pos(0, 0, -t))
        for other, what in ((cs[1], "cap 2"), (cs[3], "cap 4"), (pole, "the pole"), (lip_, "the lip")):
            d = clearance(moved, other)
            least[what] = min(least.get(what, 99.0), d)
            if d < P.CAP_CLEAR - 1e-6:
                fails.append(f"cap 1 pressed {t:.1f} comes {d:.2f} from {what} (need {P.CAP_CLEAR})")
        if vol(moved & b_top) > 0.001:
            fails.append(f"cap 1 pressed {t:.1f} runs into the base shell ({vol(moved & b_top):.2f} mm3)")
        hous = switch_dummies(press=t, stems=False)
        for hpart in hous[:2]:
            if vol(moved & hpart) > 0.001:
                fails.append(f"cap 1 pressed {t:.1f} hits {hpart.label}")
            d = clearance(moved, hpart)
            least[hpart.label.split(" (")[0] + " housing"] = min(least.get(hpart.label.split(" (")[0] + " housing", 99.0), d)
        # the collar and cross go down with the cap: nothing of the cap inside
        # them, with the collar's 7.9 either way (stage 9: not recorded which)
        for turn in (0.0, 90.0):
            mv = bk_moving(t, turn).moved(Pos(0, P.SW_R, PLATE_TOP)).moved(cap_frame(0))
            if vol(moved & mv) > 0.001:
                fails.append(f"cap 1 pressed {t:.1f} runs into switch 1's collar or cross (collar turned {turn:g})")
    # the stop rib (stage 11): the cap lands on it at REST_GAP, not before,
    # with a real bearing, and it keeps CAP_CLEAR from every housing on the plate
    ribs = stop_ribs()
    v_before = vol(cs[0].moved(Pos(0, 0, -(P.REST_GAP - 0.01))) & ribs)
    land = cs[0].moved(Pos(0, 0, -(P.REST_GAP + 0.2))) & ribs
    bearing = vol(land) / 0.2
    pieces = sorted(vol(s) / 0.2 for s in land.solids())
    all_min, piece_min = P.STOP_RIB_BEAR
    notes.append(f"stop rib: cap 1 lands on it at {P.REST_GAP:g} with {bearing:.0f} mm2 of bearing, "
                 f"in {len(pieces)} pieces of {', '.join(f'{p_:.1f}' for p_ in pieces)} (touching {v_before:.3f} mm3 before)")
    if v_before > 0.001:
        fails.append(f"stop rib: cap 1 hits it before full travel ({v_before:.2f} mm3)")
    if bearing < all_min or len(pieces) != 3 or pieces[0] < piece_min:
        fails.append(f"stop rib: cap 1 lands on {bearing:.0f} mm2 of it, its pieces {[round(p_, 1) for p_ in pieces]} "
                     f"(need {all_min:g}, and three pieces of {piece_min:g}: its middle and both ends)")
    for d_ in switch_dummies(stems=False):
        g = clearance(ribs, d_)
        least["the stop rib to " + d_.label.split(" (")[0]] = g
        need = P.CAP_CLEAR
        if "stabiliser" in d_.label:                         # as long and as wide as Gateron allows, and shifted
            _, left, play = P.STOP_RIB_STAB
            need = left + P.STAB_TOL[0] + P.STAB_TOL[1] / 2 + play
        if g < need - 1e-6:
            fails.append(f"stop rib: it comes {g:.2f} from {d_.label} (need {need:.2f})")
    notes.append("least gap over the travel (0 to 3, 5 steps): " +", ".join(f"{w} {d:.2f}" for w, d in least.items()))
    return fails, notes


def below_plate_checks():
    fails, notes = [], []
    b = base()[0]
    # nothing below the plate hits the base, the board or the plate's neighbours
    # (scb-1k8: against the real RevA, every part where it is; each pair only
    # where their boxes meet, so 139 parts stay quick)
    pcb = ref_pcb()
    for d_ in switch_dummies(stems=False):
        if vol(d_ & b) > 0.01:
            fails.append(f"{d_.label} hits the base shell ({vol(d_ & b):.1f} mm3)")
        for p_ in pcb:
            if near(d_, p_) and vol(d_ & p_) > 0.01:
                fails.append(f"{d_.label} hits {p_.label} ({vol(d_ & p_):.1f} mm3)")
    for p_ in pcb:
        if near(p_, b) and vol(p_ & b) > 0.01:
            fails.append(f"{p_.label} hits the base shell ({vol(p_ & b):.2f} mm3)")
    pl = plate()[0]
    for p_ in pcb:
        if near(p_, pl) and vol(p_ & pl) > 0.01:
            fails.append(f"{p_.label} hits the switch plate")
    ld_ = lid()[0]
    v = vol((ld_ - base_lid_hooks()) & b)          # stage 19: the hooks press the catches by design (base_snap_checks)
    notes.append(f"the lid inside the base, its hooks aside: {v:.3f} mm3 of one in the other")
    if v > 0.01:
        fails.append(f"the lid and the base overlap {v:.2f} mm3 (its lip, arms or the base's catches)")
    return fails, notes


def jack_plug_checks(wall):
    """Independent estimate of the seated plug, beyond the socket body."""
    x0, face_y, z0, x1, _, z1 = pcb_box("J12")
    diameter, length = P.JACK_PLUG
    # The rear face bounds give an estimated axis; the plug extends along -Y.
    plug = Cylinder(diameter / 2, length).moved(Rot(90, 0, 0)).moved(
        Pos((x0 + x1) / 2, face_y - length / 2, (z0 + z1) / 2))
    gap = clearance(plug, wall)
    description = f"DC plug overmould ({diameter:g} x {length:g} mm, estimated)"
    notes = [f"{description} minimum wall gap {gap:.3f}"]
    fails = []
    if gap < P.PORT_CLEAR - 1e-4:
        fails.append(f"{description} wall gap {gap:.3f} below {P.PORT_CLEAR}")
    return fails, notes


def insertion_checks():
    fails, notes = [], []
    b = base()[0]
    # the board goes in from below on the lid (scb-1k8): each part swept up
    # from 30 under its place meets nothing of the base, J12's nose included
    # (it sits in the wall, which leans in over it)
    lb = base_lid_arms()                           # stage 19: the snaps' arms, where the magnets' bosses were
    for r_, body_, s in pcb_parts():
        # the part and its footprint drawn 30 down (a turned part keeps its own
        # outline; an electrolytic's base covers its can)
        sweep = s + extrude(s.faces().sort_by(Axis.Z)[0], 30, dir=(0, 0, -1))
        if near(sweep, b) and vol(sweep & b) > 0.01:
            fails.append(f"board: {r_} cannot go in from below, it meets the base ({vol(sweep & b):.2f} mm3)")
        if near(s, lb, 1.0) and clearance(s, lb) < 1.0:
            fails.append(f"board: {r_} comes {clearance(s, lb):.2f} from a snap arm of the lid (need 1.0)")
    gb = min(clearance(ref_pcb()[0], lb), 99)
    notes.append(f"the lid's snap arms to the board: {gb:.2f}")
    if gb < 1.0:
        fails.append(f"a snap arm of the lid comes {gb:.2f} from the board (need 1.0)")
    for name, profile in port_openings().items():
        xc, w, z0, _, run, radius = profile
        cut = port_cut(*profile)
        top = cut.bounding_box().max.Z
        notes.append(f"{name} opening: {w:.1f} wide at x {xc:.2f}, z {z0:.2f} to {top:.2f}, "
                     f"side blends R{radius:g}, bridge {w - 2 * run:.2f}")
        if top >= PLATE_BOT:
            fails.append(f"{name} roof exposes the plate")
        if name == "USB-C":
            pw, ph, pr = P.USB_PLUG
            _, _, lo, _, _, hi = pcb_box("J1")
            plug = Box(pw, 18, ph)
            plug = fillet(plug.edges().filter_by(Axis.Y), pr).moved(Pos(xc, -50, (lo + hi) / 2))
        else:
            x0, _, lo, x1, _, hi = pcb_box("J12")
            plug = Box(x1 - x0, 18, hi - lo).moved(Pos(xc, -50, (lo + hi) / 2))
        gap = clearance(plug, b)
        notes.append(f"{name} minimum wall gap {gap:.3f}")
        if gap < P.PORT_CLEAR - 1e-4:
            fails.append(f"{name} wall gap {gap:.3f} below {P.PORT_CLEAR}")
    plug_fails, plug_notes = jack_plug_checks(b)
    fails.extend(plug_fails)
    notes.extend(plug_notes)
    return fails, notes


def drop_checks():
    fails, notes = [], []
    b = base()[0]
    # the plate drops in square from above the lip to its seat (stage 5
    # found it 90.3 along y through a rim opening of 89.0). Stage 21: less its
    # notches outside the snap arms, where the lintels pass through it (its
    # hooks bend past them: plate_hook_checks)
    c_top = lip_top(lip_rs()[0])
    drop = extrude(Plane.XY.offset(PLATE_BOT + 0.01) * oval(*plate_outline()), c_top + 2 - PLATE_BOT)
    a_out = plate_hook_sizes()[1]
    for ang in CORBEL_ANGLES:
        ends = [root for a_, sd, mid, tip, root, post in plate_hook_at() if a_ == ang]
        drop -= arc_band(min(ends), max(ends), a_out, 60.0, PLATE_BOT, c_top + 3)
    v = vol(drop & b)
    notes.append(f"the plate's outline, less its notches outside the snap arms, swept from its seat up past the "
                 f"lip meets the base: {v:.2f} mm3")
    if v > 0.01:
        fails.append(f"the plate cannot drop in square: its outline swept up from its seat meets the base ({v:.1f} mm3)")
    return fails, notes


def check_groups(fast=False):
    """Each callable names its inputs, including the builders of its shapes."""
    yield stack_checks
    yield board_export_checks
    yield board_pin_checks
    yield board_hold_checks
    yield cap_pocket_checks
    yield stem_overlap_checks
    yield head_checks
    yield stem_clearance_checks
    yield check_corbels
    yield check_led
    yield check_ring
    yield check_ballast
    yield check_base_snap
    yield check_plate_hook
    yield check_stem_joint
    yield check_stem_halves
    yield seam_checks
    yield check_leads
    yield check_fast_arrows if fast else check_arrows
    if not fast:
        yield check_switch_turn
        yield check_plate_back
        yield stab_checks
        yield travel_checks
        yield cap_gap_gate
        yield cap_flat_ceilings
        yield socket_checks
        yield below_plate_checks
        yield insertion_checks
        yield tip_check
        yield drop_checks


def check_corbels():
    return corbel_checks(base()[0], lid()[0])


def check_led():
    return led_checks(stem()[0], base()[0], plate()[0], lid()[0])


def check_ring():
    return ring_checks(base()[0])


def check_ballast():
    return ballast_checks(base()[0], lid()[0])


def check_base_snap():
    return base_snap_checks(base()[0], lid()[0])


def check_plate_hook():
    return plate_hook_checks(base()[0], plate()[0])


def check_stem_joint():
    return stem_joint_checks(base()[0], lid()[0], plate()[0], stem()[0])


def check_stem_halves():
    """Each half of the stem is held at the foot and the head, and the stem cannot go home off its
    key (scb-ft4s, scb-j382): on the split halves, as they print, never the whole stem."""
    parts = stem_joint_parts()
    fails, notes = stem_held_checks(parts, head()[0])
    f2, n2, _ = stem_keyed_checks(parts)
    return fails + f2, notes + n2


def check_leads():
    return lead_checks(base()[0], plate()[0], stem()[0], lid()[0]) if LEAD_ROUTES else ([], [])


def check_arrows():
    return arrow_checks(False)


def check_fast_arrows():
    return arrow_checks(True)


def check_switch_turn():
    return switch_turn_checks(base()[0], plate()[0], lid()[0])


def check_plate_back():
    return plate_back_checks(base()[0], plate()[0])
