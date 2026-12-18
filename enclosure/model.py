"""Scribe Evolution enclosure: the base with its MX buttons and lid, the stem,
and the head round the CSN-A4L printer, on the original's curves.

    ~/.claude/bin/heavy scribe build enclosure/py enclosure/model.py
    ... enclosure/py enclosure/model.py --fast         (skips the travel, clash and deviation checks)
    ... enclosure/py enclosure/model.py --only test    (just the test prints)
(enclosure/py runs one persistent environment from requirements.txt: scb-ctpv)

enclosure/requirements.txt pins build123d (0.14.0 since 9 Dec 2026; upgrading
is the owner's call) and the deviation check's packages: trimesh needs networkx
and lxml to read the Fusion 3MF meshes it compares against, and rtree to cast
rays at them.

Writes enclosure/out/assembly.glb and viewer.json for Plynth, and the print
files in enclosure/out/ (the button test also in out/test/). The reference bodies are extracted first
by enclosure/refs.py into enclosure/out/ref/ (gitignored: Adam's Fusion bodies
and Urban Circles' meshes).

Frame: z = 0 is the table, the base's axis is z, +y is towards the board's
flat and the head's printer opening (the front); -y is the back wall, with
USB-C and the barrel jack (stage 18: the rocker left the base for the head).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from build123d import (Axis, Box, Circle, Color, Compound, Cylinder, Ellipse, Face, GeomType, Location, Part, Plane, Vector,
                       Polyline, Pos, Rot, Spline, Line, Wire, ThreePointArc, export_gltf, export_stl,
                       fillet, import_step, import_stl, loft, make_face, revolve, Mesher, extrude,
                       Cone, Rectangle, RectangleRounded, FilletPolyline, sweep)

sys.path.insert(0, str(Path(__file__).parent))
import params as P  # noqa: E402

# Public facade for the drawing, jig and plate scripts.
from cad_arrows import ARROWS_MEET, arrow_axes, arrow_checks, arrow_cut, arrows, cut_arrows
from cad_base import (
    CORBEL_ANGLES, above_dome, band_reliefs, base, base_shell, board_boxes, corbel_rs, corbel_xy, corbels,
    ell_r, led_band, led_channel_length, led_face_pts, led_positions, lid_lip_room, lip_rs, lip_top,
    lip_wall_least, outside_r, oval, plate_cavity, plate_outline, plate_wall_least, port_cut, port_gap_x,
    port_openings, port_sector, ring_summary, strip_path, taper_ab, taper_fit, wall_cuts, wall_zs,
)
from cad_cache import cache_key, checked, fresh_shape
from cad_caps import (
    POCKET_D, bk_half, boss_cyls, cap, cap_profile_face, caps, pocket_rects, pocket_solid, pockets,
)
from cad_checks import (
    BOSS_GAP_MIN, CAP_GAP_MIN, LEAD_GAP, SOFT_TAGS, ballast_checks, base_snap_checks, board_hold_checks,
    cap_flat_ceilings, cap_gap_gate, cap_laid, cap_thin_walls, corbel_checks, guesses, join_checks,
    lead_checks, led_bend_fail, led_checks, plate_back_checks, plate_collar_checks, plate_hook_checks,
    plug_parts, rays_through, ring_checks, socket_checks, socket_walls, stab_checks, stem_joint_checks,
    strip_core, switch_turn_checks, switch_turns, tip_check, tube_length,
)
from cad_common import (
    BOARD_TOP, BOARD_Z, CAP_U, COLOURS, HEAD_Z0, HERE, KEY_PLUG, LED_W_THICK, OUT, PLATE_BOT, PLATE_TOP,
    POLE_TOP, PRESSED_U, PRINT, REF, RIM_Z, SHAPES, TILT, WALL, _BBOX, box_of, cached, cap_frame, clearance,
    dome_h, ell_ab, ell_loft, key_angle, laid, laid_shift, mesh_afresh, named, near, parts_far_from, vol,
)
from cad_deviation import deviation, deviations
from cad_exports import (
    SliceChecks, mesh_triangles, print_file_true, print_parts, prune_prints, write_prints,
    write_test_print, written_tests,
)
from cad_groups import (
    below_plate_checks, board_pin_checks, cap_pocket_checks, check_arrows, check_ballast, check_base_snap,
    check_corbels, check_fast_arrows, check_groups, check_leads, check_led, check_plate_back,
    check_plate_hook, check_ring, check_stem_joint, check_switch_turn, drop_checks, insertion_checks,
    stack_checks, stem_clearance_checks, stem_overlap_checks, travel_checks,
)
from cad_head import (
    HEAD_ASSEMBLY, above, below, bracket_seats, hairpin_guide, head, head_channel, head_inner, head_inside,
    head_local, head_opening, head_outer, head_seam, led_floor_gap, led_lip, led_prof, led_ring, led_stem_y,
    led_y, led_z_twist, sleeve_solid, socket_rim, socket_side_cut,
)
from cad_head_checks import frange, hand_reach, head_checks, rocker_checks
from cad_head_lid import (
    head_lid_local, hook_forces, hook_profile, lid_arms, lid_crush_ribs, lid_hook, lid_hook_y0, lid_hooks,
    lid_snap_at, lid_snap_forces, lid_snap_sizes, pry_notch, snap_ribs,
)
from cad_joints import (
    bore_blocked, bore_pass, bore_passes, bundle_d, groove_floor, rocker_bore_options, socket_cut, spigot,
)
from cad_lid import (
    LID_FLOOR_PLAIN_GAP, _BALLAST, antenna_box, arc_band, arc_face, arm_back, arm_out, ballast_faces,
    ballast_solids, ballast_top, base_catches, base_hook, base_lid_arms, base_lid_hooks, base_pry_notch,
    base_snap_at, base_snap_heights, base_snap_rooms, board_hook, board_hook_at, board_hook_band,
    board_hook_rooms, board_hooks, boss, catch_r, closing_gaps, foot_xy, lid, lid_floor_and_lip,
    lid_hardware, lid_part_shell, lid_shell, lid_whole_shell, peg, pegs, pin_face, pin_gaps, wall_r,
)
from cad_lighting import head_strip_local, led_path, strip_arc, strip_run_local
from cad_manifest import (
    BLACK, CLASH_OK, NOT_GATED, OPEN, PART_PRINTS, RETIRED, TEAL, TEST_HELD, TEST_PLATES, TEST_PRINTS, test_group,
    waiting_checks,
)
from cad_pcb import (
    PCB, PCB_LOOK_MASK, PCB_LOOK_SILK, PCB_LOOK_SILK_BOTTOM, PCB_LOOK_SILK_GAP, PCB_LOOK_STEP, _PCB_PARTS,
    pcb_box, pcb_look_board, pcb_look_geometry, pcb_look_part, pcb_parts, pcb_xy, pin_field, ref_mesh,
    ref_pcb, ref_pcb_look,
)
from cad_plate import (
    beam, key_cutouts, plate, plate_arm_slots, plate_arms, plate_catch_span, plate_catches, plate_collar,
    plate_hinge, plate_hook, plate_hook_at, plate_hook_sizes, plate_hooks_only, plate_margins, plate_slots,
    plate_tilt, plate_tilt_location, plate_tongues, plate_tongues_fitted, slide, snap_strain, stab_hole,
    stem_hook_span, stop_ribs, tongue_angles,
)
from cad_printer import (
    PRINTER_KEYS, bracket, head_box, head_port, printer_parts, printer_solid, ref_printer, screw_axes,
    screwdriver_look, screwdriver_paths,
)
from cad_rocker import (
    head_rocker, head_rocker_cuts, head_rocker_parts, rocker_at, rocker_dims, rocker_finger,
    head_assembly, lead_cut_list, rocker_handover, rocker_lead_lengths, rocker_lead_path, rocker_leads_local, rocker_light, rocker_plug,
    rocker_pod,
)
from cad_runner import _CHECK_TIMES, _checks, checks, tick, timed
from cad_samples import (
    HOWTO_VIEW, TEST_LABELS, TEST_LAID, TEST_MATED, TEST_UNLABELLED, _make_samples, _samples, base_lid_test,
    biggest, board_test, flare_r, head_lid_test, howto_view, joint_coupons, lay, loc_np, mark, mark_on,
    peg_ladder, plate_meshes, plate_test, seam_test, socket_ladder, test_board_mark_xy, test_howtos,
    test_label, test_label_checks, test_led_channel, test_print, tilted, write_test_pairs,
)
from cad_stabilisers import stab_housings, stab_stems, stab_wire, stab_wire_angle, stabiliser_look
from cad_stem import (
    bore_path, foot_wall, head_flare_z, in_led_housing, led_bend_z, led_handover, led_housing,
    led_link_points, led_link_points_stage15, led_stem_section, led_stem_strip, led_stem_z0, mitred,
    ring_end, socket_roof_apex, stem, stem_plain, stem_profile_pts, stem_top_gap,
)
from cad_stem_halves import (
    JAW_MOUTH, JAW_SIDE, JAW_WALL, JAW_Z, SEAM_ARM_AT, SEAM_ARM_L, SEAM_ARM_X, SEAM_ARM_Y, SEAM_FLOOR_TOP,
    SEAM_HOOK_H, SEAM_HOOK_Y0, SEAM_NOTCH_Y, SEAM_POST_L, SEAM_SLOT_X, SEAM_TIP_Y, SEAM_TONGUE_X, seam_box,
    seam_features, seam_hook, seam_jaws, seam_xz, seam_z0, stem_halves,
)
from cad_switches import (
    BK_LOOK, bk_moving, bk_parts, bk_section, bk_switch, key_press_motion, switch_dummies, switch_look,
)
from cad_wiring import (
    BORE_REST_Z, LEAD_AT, LEAD_ROUTES, LEAD_SERVICE, PLUGS, base_lead_paths, bore_leads, head_leads,
    head_leads_local, key_pins, lead_paths, lead_solids, led_link, mated_plugs, rocker_leads,
    rocker_leads_points, tube,
)


# One explicit switch, set only by .github/workflows/enclosure.yml (scb-n0yl): the runner has none of
# the files kept outside git. Without it a missing file still stops the build, as before.
CI = os.environ.get("SCRIBE_CI") == "1"


# ---------------------------------------------------------------- build
def assembly(press=0.0, test_pieces=None):
    groups = []

    def grp(name, kids):
        kids = [k for k in kids if k is not None]
        if kids:
            groups.append(Compound(children=kids, label=name))
    (cx, cy, cz), (w, d, h) = head_box()
    # the UC stem turned to face as ours, its top plane on ours; the UC head as
    # refs.py leaves it: its mesh already leans HEAD_TILT back, and refs.py lifts
    # its underside onto our tilted top plane (scb-qee: TILT here leaned it twice)
    if CI:
        print("skipped on CI (SCRIBE_CI=1): the Urban Circles reference meshes, which live outside git")
    else:
        grp("References", [ref_mesh("Ref stem (Urban Circles)", "stem.stl",
                                    Pos(0, 0, HEAD_Z0 - P.UC_TOP_Z) * Rot(0, 0, 180)),
                           ref_mesh("Ref head (Urban Circles)", "head.stl")])
    grp("Printer CSN-A4L", ref_printer())
    if CI:
        print("skipped on CI (SCRIBE_CI=1): the PCB RevA look group, whose STEP is the board layout, kept out of this public repo")
    else:
        grp("PCB RevA", ref_pcb_look())
    grp("Base", base() + lid() + plate() + lid_hardware())
    sd = switch_dummies(press=press)
    grp("Keys", [Compound(children=caps(press), label="Key caps"),
                 Compound(children=[switch_look(s_.label, cap_frame(k) * Pos(0, P.SW_R, PLATE_TOP), press,
                                                stem_label=f"Key {k + 1} stem and collar")
                                    for k, s_ in enumerate(sd[0::2])], label="Key switches"),
                 Compound(children=[stabiliser_look(k, s_.label, press) for k, s_ in enumerate(sd[1::2])],
                          label="Key stabilisers")])
    if test_pieces:
        groups.append(test_group(test_pieces))
    grp("Stem", stem(split=True))
    rk, rl, plug = head_rocker_parts()
    grp("Head", head() + [rk])
    grp("LED path", led_path())
    grp("Cables", [head_leads(), rl] + [named(sol, what, "comp") for what, ref, sol in lead_solids() if ref]
        + [named(w, what, "comp") for what, w in bore_leads()])
    grp("Plugs", plug_parts() + [plug])
    # stage 17c: the screwdriver at the printer's right screw, through the open back
    grp("Assembly aids", [named(screwdriver_look(1).moved(TILT), "Screwdriver PH1 at the right screw", "tool")])
    return Compound(children=groups, label="Scribe Evolution")


BUILDERS = {"test": None, "key_section": None, "bore_section": None, "prints": None, "drawing": None, "base": base, "lid": lid, "plate": plate, "buttons": lambda: caps() + switch_dummies(),
            "stem": stem, "head": head}


DRAWINGS = [{"file": "drawing_switch.svg", "title": "Baby Kangaroo switch (MX)"},
            {"file": "drawing_printer.svg", "title": "CSN-A4L printer: what to measure"},
            {"file": "drawing_stabiliser.svg", "title": "2U stabiliser opening and cap sockets"}]


def write_drawing(folder=OUT):
    """The switch's drawing sheet (stage 9), for Plynth's Drawings panel."""
    import drawing
    path = folder / DRAWINGS[0]["file"]
    path.write_text(drawing.sheet(bk_switch(), P.CAP_SEAT - P.BK_COLLAR_Z,
                                  P.CAP_SEAT + P.STEM_DEPTH - P.BK_TIP_Z))
    (folder / DRAWINGS[1]["file"]).write_text(drawing.printer_sheet())   # stage 13
    (folder / DRAWINGS[2]["file"]).write_text(drawing.stabiliser_sheet())
    return path


def sc_fail(sc, skip=()):
    """The build's message when slicecheck fails: which print files, and why
    (scb-bni.3: a bare "a print file needs support" named none of them)."""
    bad = [ln.split()[1] for ln in sc.splitlines() if ln.startswith("BAD ") and ln.split()[1] not in skip]
    return "slicecheck: these print files would print onto nothing: " + ", ".join(bad)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=sorted(BUILDERS))
    ap.add_argument("--fast", action="store_true", help="skip the slow geometric checks")
    a = ap.parse_args()
    fails, notes = checks(fast=a.fast, reuse=bool(a.only))
    for n in notes:
        print("  ", n)
    print("   the head goes together:")
    for k, step in enumerate(head_assembly()):
        print(f"     {k + 1}. {step}")
    for f in [f for f in fails if f.split(":")[0] in OPEN]:
        print(f"OPEN ({OPEN[f.split(':')[0]]}): {f}")
    failed = {f.split(":")[0] for f in fails}
    fails = [f for f in fails if f.split(":")[0] not in OPEN] + waiting_checks(failed, full=not a.fast)
    for f in fails:
        print("CHECK FAILED:", f)
    for k, why in RETIRED.items():
        print(f"RETIRED ({k}): {why}")
    said = {"guess": "still a guess", "estimate": "still an estimate", "assumed": "assumed, not checked",
            "scaled": "scaled, not measured"}
    for tag, names in guesses().items():
        print(f"{said[tag]}:", ", ".join(names))
    if fails:
        sys.exit(1)
    OUT.mkdir(exist_ok=True)
    if a.only == "test":
        T = OUT / "test"
        pieces, sc, tfails = write_test_print(T)
        print(sc)
        if tfails:
            sys.exit("\n".join(tfails))
        for n in prune_prints(T, written_tests(pieces)):
            print(f"   removed {T.name}/{n}: the build no longer makes it")
        export_gltf(Compound(children=[test_group(pieces)], label="Test prints"), str(T / "assembly.glb"), binary=True)
        viewer = {"title": "Scribe Evolution test prints", "floor_z": 0, "storage_prefix": "scribe-button-test",
                  "prints": TEST_PRINTS, "plates": TEST_PLATES}
        (T / "viewer.json").write_text(json.dumps(viewer, indent=1))
        sheets, hfails, hnotes = test_howtos(T, pieces)          # stage 23 (scb-1ov): from the plates
        for n in hnotes:
            print("  ", n)
        if hfails:
            sys.exit("\n".join("CHECK FAILED: " + f for f in hfails))
        (T / "viewer.json").write_text(json.dumps({**viewer, "drawings": sheets}, indent=1))
        print("wrote the test print, its how-tos and its viewer in", T)
        write_test_pairs(OUT / "test_pairs")
        print("wrote the test pairs, mated and pulled apart, in", OUT / "test_pairs")
        if "BAD" in sc:
            sys.exit(sc_fail(sc))
        return
    if a.only == "drawing":
        print("wrote", write_drawing())
        return
    if a.only == "prints":
        _, sc, pfails = write_prints()
        print(sc)
        if pfails:
            sys.exit("\n".join(pfails))
        if "BAD" in sc:
            sys.exit(sc_fail(sc))
        return
    if a.only == "bore_section":
        # the stem, its strip and the nine leads at rest up its bore (stage 18);
        # plynth shot --section z=80 looks down the neck
        kids = [stem()[0], named(led_stem_strip(), "LED strip up the stem", "led")] + \
            [named(w, what, "comp" if what.startswith("Printer") else "switch") for what, w in bore_leads()]
        T = OUT / "bore_section"
        T.mkdir(parents=True, exist_ok=True)
        export_gltf(Compound(children=kids, label="Bore section"), str(T / "assembly.glb"), binary=True)
        (T / "viewer.json").write_text(json.dumps({"title": "The stem's bore and its leads", "floor_z": 0,
                                                   "storage_prefix": "scribe-bore-section"}))
        print("wrote", T)
        return
    if a.only == "key_section":
        # key 1's parts turned so its line (switch and both stabilisers) runs
        # along x at y = SW_R; plynth shot --section y=SW_R cuts along it
        inv = cap_frame(0).inverse()
        sd = switch_dummies()
        kids = [named(p.moved(inv), p.label, c) for p, c in
                ((base()[0], "white"), (plate()[0], "plate"), (sd[0], "switch"), (sd[1], "stab"),
                 (caps()[0], "cap"))]
        kids += [named(p.moved(inv), p.label, "pcb" if "board" in p.label else "comp") for p in ref_pcb()]
        T = OUT / "key_section"
        T.mkdir(parents=True, exist_ok=True)
        export_gltf(Compound(children=kids, label="Key 1 section"), str(T / "assembly.glb"), binary=True)
        (T / "viewer.json").write_text(json.dumps({"title": "Key 1, along its line", "floor_z": 0,
                                                   "storage_prefix": "scribe-key-section"}))
        print("wrote", T, f"(cut at y={P.SW_R})")
        return
    if a.only:
        export_gltf(Compound(children=BUILDERS[a.only](), label=a.only), str(OUT / f"{a.only}.glb"), binary=True)
        print("wrote", OUT / f"{a.only}.glb")
        _, sc, pfails = write_prints(only=a.only)
        print(sc)
        if pfails:
            sys.exit("\n".join(pfails))
        if "BAD" in sc:
            sys.exit(sc_fail(sc))
        return
    pieces, sc, tfails = write_test_print()
    parts, psc, pfails = write_prints()
    sc += "\n" + psc
    print(sc)
    if tfails + pfails:
        sys.exit("\n".join(tfails + pfails))
    for n in prune_prints(OUT, written_tests(pieces) | set(parts)):
        print(f"   removed {n}: the build no longer makes it")
    export_gltf(assembly(test_pieces=pieces), str(OUT / "assembly.glb"), binary=True)
    # Every print file is gated: a part may go in NOT_GATED only with its known
    # findings, while a fix waits for the owner (empty since scb-0md).
    bad =[ln.split()[1] for ln in sc.splitlines() if ln.startswith("BAD ")]
    # NOT_GATED covers a file's known findings only: a large overhang (scb-bni.3)
    # in any file, gated or not, fails the build (scb-bni.2 re-gated the base)
    cur = None
    for ln in sc.splitlines():
        if ln.startswith(("BAD ", "ok ")):
            cur = ln.split()[1]
        elif "large overhang" in ln and cur in NOT_GATED:
            sys.exit(f"slicecheck: {cur} has a large overhang, which NOT_GATED does not cover: {ln.strip()}")
    for f in bad:
        if f in NOT_GATED:
            print(f"NOT GATED: {f} {NOT_GATED[f]}")
    if [f for f in bad if f not in NOT_GATED]:
        sys.exit(sc_fail(sc, NOT_GATED))
    if CI and not a.fast:
        print("skipped on CI (SCRIBE_CI=1): the deviation checks against the Fusion 3MFs, which live outside git")
    elif not a.fast:
        for k, v in deviations().items():
            print(f"   deviation from the original, {k}: {v[0]:.2f} mm at {v[1]}")
    viewer = {"title": "Scribe Evolution enclosure", "floor_z": -(P.FOOT[1] - P.FOOT_RECESS),   # on its feet
              "hidden": ["Ref stem (Urban Circles)", "Screwdriver PH1 at the right screw"],
              "storage_prefix": "scribe-enclosure",
              # the model faces +y (params.py HEAD_BOX), Plynth's Front looks from -y:
              # turn it so the view cube's Front shows the paper slot (scb-dch)
              "rotate_z": 180,
              # A closer view of the paper slot with the full base in frame (scb-cem).
              "home": {"view": [0.65, -1.2, 0.95]},
              # *** TEST PRINTS ARE A KIND (Adam, 10 Dec 2026), as on SofaPanel: one
              # eye at the top of Plynth's Browser hides or shows them all, and they
              # start hidden so the page opens on the model. Every test print's
              # name is "Test ... (as printed)".
              "kinds": [{"name": "Test prints", "match": r"^Test .+ \(as printed\)$", "badge": "TEST",
                         "hidden": True}],
              # the switch's clear top housing and metal pins (Adam, 9 Dec); Plynth
              # keeps the glb's 0.3 alpha for a clear part (at most 0.45)
              "finishes": [["^Top housing$", "clear"], ["^Pins$", "metal"],
                           ["^Printer brackets", "clear"], ["^Printer mounting screws", "metal"],
                           ["^Feet ", "clear"]],
              # overlaps by design, which Plynth lists as expected and does not count
              # (stage 16, scb-sjd)
              "clash_ok": CLASH_OK,
              "prints": TEST_PRINTS + PART_PRINTS,
              "plates": TEST_PLATES,
              "drawings": DRAWINGS,
              "motions": [key_press_motion(k) for k in range(4)]}
    (OUT / "viewer.json").write_text(json.dumps(viewer, indent=1))
    sheets, hfails, hnotes = test_howtos(OUT, pieces)            # stage 23 (scb-1ov): from the plates
    for n in hnotes:
        print("  ", n)
    if hfails:
        sys.exit("\n".join("CHECK FAILED: " + f for f in hfails))
    viewer["drawings"] = DRAWINGS + sheets
    (OUT / "viewer.json").write_text(json.dumps(viewer, indent=1))
    print("wrote", OUT / "assembly.glb", "and viewer.json;", write_drawing())


if __name__ == "__main__":
    main()
