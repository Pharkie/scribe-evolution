"""Scribe Evolution enclosure — manifest."""
from __future__ import annotations

import params as P
import json
import re
import subprocess
from build123d import Compound, Pos
from cad_common import STEM_WIRING_NOTE, named


# Checks that fail today and wait for the owner (stage 5): each is printed as
# OPEN with its reason instead of stopping the build. Take a key out once he
# has chosen, so the check gates again.
OPEN = {}


# Checks taken out with what they checked: printed on every build so nobody
# looks for them (stage 18).
RETIRED = {
    "rocker clash": "scb-d5u: the rocker left the base (it fits nowhere there against the real RevA); its "
                    "pad, opening, clash check and panel test went with it. Its numbers stay in params.py for "
                    "the head (scb-c8g); its leads go up the bore (bore_passes)",
    "lid magnets": "scb-yx3 (stage 19): the base's lid snaps on; its six magnets, their bosses, sockets, "
                   "pockets, polarity marks, the base's print pause, their checks (the key by bosses, the "
                   "pause's layer) and Test prints 7 went with them. base_snap_checks keys the lid now",
}

# Test pieces taken out with what they tested (Test prints 7, the magnet joints,
# in stage 19) need no list: prune_prints deletes every print file the build
# no longer writes (scb-bli).


# (scb-0md, 9 Dec 2026: base.stl was here from stage 4 for its two back-wall
# openings' flat tops; their 45 degree roofs print, and it is gated again)
NOT_GATED = {
}


# The stem's halves stand about 120 tall on 70 (H1) and 118 mm2 (H2): this brim, round the outside only,
# makes it 692 and 935 (scb-qt32). Plynth writes it into each plate's 3MF, for that part alone.
STEM_BRIM = {"brim_type": "outer_only", "brim_width": f"{P.STEM_BRIM:g}"}

# The halves' own plate: Plynth's packing leaves 6 between parts and does not count a brim, so two brims
# would meet, or run under another part.
PART_PLATES = [{"name": "Stem halves", "filament": {"material": "PLA", "colour": "white"},
                "note": f"Tall and narrow, so each stands in an {P.STEM_BRIM:g} mm brim. Peel the brims off before "
                        "clipping the halves together.",
                "parts": [{"print": "stem_h1", "x": 98, "y": 128, "rot": 0},
                          {"print": "stem_h2", "x": 158, "y": 128, "rot": 0}]},
               {"name": "Switch plate", "filament": {"material": "PLA", "colour": "white"},
                "note": "The stem's foot is on it, so it goes with the stem halves. Alone, since a change to the stem's "
                        "foot needs only these two plates again.",
                "parts": [{"print": "switch_plate", "x": 128, "y": 128, "rot": 0}]},
               # the X1C draws its own lines along the front of the bed, y 1 to 12, before every print, and more
               # when it calibrates the flow; Plynth's packing put the base and the lid over them
               {"name": "Base, head and keys", "filament": {"material": "PLA", "colour": "white"},
                "note": "Everything but the stem and the switch plate. Kept clear of the front of the bed, where the "
                        "printer draws its own lines before it starts.",
                "parts": [{"print": n, "x": x, "y": y, "rot": r} for n, x, y, r in (
                    ("base", 55, 83, 0), ("lid", 167.5, 71, 0), ("cap_1", 240.5, 48, 90), ("cap_2", 240.5, 118, 90),
                    ("head_body", 46, 196.5, 90), ("head_lid", 140, 162, 0), ("cap_3", 130, 212, 0), ("cap_4", 210, 212, 0))]}]

PART_PRINTS = [
    {"name": "base", "label": "Base shell", "file": "base.3mf", "plate": "Base, head and keys",
     "filament": {"material": "PLA", "colour": "white"},
     "note": "Bottom down, the collar up; no supports and no pause (stage 19: the magnets went). The lid snaps "
             "up into it over the four catches at its foot, and the switch plate down onto the three at its "
             "corbels"},
    {"name": "stem_h1", "label": "Stem, front half (H1)", "file": "stem_h1.3mf", "plate": "Stem halves",
     "filament": {"material": "PLA", "colour": "white"},
     "settings": STEM_BRIM,
     "note": "Upright on its bottom end, the seam face vertical, an 8 mm brim round the outside; the tilted top up. Lay the "
             "LED strip in H1 with lenses towards the front shell and the flat back towards H2"},
    {"name": "stem_h2", "label": "Stem, back half (H2)", "file": "stem_h2.3mf", "plate": "Stem halves",
     "filament": {"material": "PLA", "colour": "white"},
     "settings": STEM_BRIM,
     "note": "Upright on its bottom end, the seam face vertical, an 8 mm brim round the outside; the tilted top up. "
             + STEM_WIRING_NOTE + " Check the seam is clear before clipping H1 onto H2."},
    {"name": "lid", "label": "Lid", "file": "lid.3mf", "plate": "Base, head and keys",
     "filament": {"material": "PLA", "colour": "white"},
     "note": "Underside down, the board's bosses and pegs up, its eight snap arms standing on the bed in their "
             "slots; no supports. Six bumper feet in its recesses. Press the board down onto the pegs until its "
             "four hooks click over its edge (push each out with a thumbnail to lift it off). It goes on one way "
             "round only and snaps up into the base. To remove it, pull by hand or look along the seam "
             "below the USB-C and barrel jack, between the two rear feet. Slip the edge of a coin into the "
             "shallow 12 mm wide notch there and gently lever the lid down. Leave the ballast pockets empty."},
    {"name": "head_body", "label": "Head body", "file": "head_body.3mf", "plate": "Base, head and keys",
     "filament": {"material": "PLA", "colour": "white"},
     "note": "Front down, the printer's port on the bed and the open back up; no supports. The rocker clips "
             "into the pod under its floor from below. The lid snaps into its back. Steady the head with one hand while tearing paper with the other."},
    {"name": "head_lid", "label": "Head lid", "file": "head_lid.3mf", "plate": "Base, head and keys",
     "filament": {"material": "PLA", "colour": "white"},
     "note": "Outer face down, its four snap arms up; no supports. It snaps into the head body's back; a "
             "coin in the notch under its bottom edge levers it out"},
    {"name": "switch_plate", "label": "Switch plate", "file": "switch_plate.3mf", "plate": "Switch plate",
     "filament": {"material": "PLA", "colour": "white"},
     "note": "Bottom down, the stem's sloped foot and the stop ribs up, its six snap arms standing on the bed in their "
             "slots; no supports. Four switches and eight stabilisers clip in from above. Look down into the base "
             "and turn the arrow on top of the front support to 12 o'clock. Point the plate's arrow the same "
             "way. Tilt the plate in back first, slide both tongues into their slots, then press down at each "
             "of the three catches until it clicks. To take it out, caps off: push each arm in with a fingernail, the "
             "front catch's first, lifting that side, then tilt it up and draw it forward"},
] + [{"name": f"cap_{k}", "label": f"Key cap {k}", "file": f"cap_{k}.3mf", "plate": "Base, head and keys",
      "filament": {"material": "PLA", "colour": "white"},
      "note": "Underside down, dome up (the four caps are the same shape)"} for k in range(1, 5)]


# Test pieces modelled but not printable yet: no print file, no plate, not in
# the slicecheck. Take the key out once the owner has decided.
TEST_HELD = {
}


def waiting_checks(failed, full):
    """OPEN, NOT_GATED and TEST_HELD each wait on something, named by its
    bead (scb-vlv: the tip's reason went on citing scb-wa6 after it closed).
    Each bead they cite must still be open, read with bd from BEADS_DIR, and
    in a full build each OPEN key's check must still fail, or it comes out of
    OPEN. failed: the keys of the checks that failed. [failure, ...]"""
    import os
    cites = {}
    for where, d in (("OPEN", OPEN), ("NOT_GATED", NOT_GATED), ("TEST_HELD", TEST_HELD)):
        for k, why in d.items():
            for b in re.findall(r"\bscb-[a-z0-9]+(?:\.[0-9]+)*", str(why)):
                cites.setdefault(b, []).append(f"{where} {k!r}")
    out = []
    if cites:
        if not os.environ.get("BEADS_DIR"):
            return [f"beads: BEADS_DIR is not set, so {', '.join(sorted(cites))} cannot be read"]
        r = subprocess.run(["bd", "show", *sorted(cites), "--json"], capture_output=True, text=True)
        if r.returncode:
            return [f"beads: bd show {' '.join(sorted(cites))} failed: {r.stderr.strip()[:300]}"]
        for b in json.loads(r.stdout):
            if b["status"] == "closed":
                out.append(f"beads: {', '.join(cites[b['id']])} cites {b['id']}, which is closed; "
                           "say what it waits on now")
    if full:
        out += [f"OPEN: {k!r}'s check passes now; take it out of OPEN" for k in OPEN if k not in failed]
    return out


# the owner's teal green ELEGOO Matte PLA (reel r7a68e1ea, AMS slot 3), for the
# stage 10 button test, so it is told apart from the earlier white prints
TEAL = {"material": "PLA", "colour": "Teal green", "hex": "#00897B"}

# Printed on Test prints 3 (9 Dec) and passed: the switch plate piece (14.30
# hole), the rocker panel (retired in stage 18 with the rocker's move to the
# head) and the LED channel. Test prints 4, the socket fit ladder, answered the
# fit: 0.25 (Adam, 9 Dec). The plate piece's, the channel's and the ladder's
# print files are still written and slicechecked, but they are on no plate.
# Test prints 5 passed too (Adam, 9 Dec, 16:50, scb-bni.1): "the key cap works
# and the centeredness is absolutely rock solid".
TEST_PRINTS = [
    {"name": "test_cap", "label": "Button test: cap 1, centred", "file": "test_cap.3mf",
     "test": True, "plate": "Test prints 5", "filament": TEAL,
     "note": "Underside down, dome up, as the real caps. The switch in the cap's middle, a stabiliser "
             "either side (stage 11). Socket fit 0.25 on the switch and both stabilisers. Try it on "
             "Test prints 3's switch plate piece with the switch and stabilisers fitted"},
]


TEST_PLATES = [{"name": "Test prints 5", "filament": TEAL,
                "note": "Cap 1, centred, at socket fit 0.25: does it sit square and press evenly on the "
                        "switch and both stabilisers? Passed (Adam, 9 Dec): it works, and sits rock solid"}]


# the owner's black ELEGOO PLA+ (reel r5146944b, AMS slot 4), for Test prints 6
BLACK = {"material": "PLA+", "colour": "Black", "hex": "#1A1A1A"}

# Test prints 6 (scb-sjo, the stem's two snap joints) passed (Adam, 9 Dec): both clicked, held,
# did not wobble or twist, and went in one way round. Test prints 9 (stage 17c, scb-2aw; stage
# 19, scb-yx3) was each lid's snap as one hook cut from its part, and joint 2's head piece printed
# on its side: the joint passed, both lids' hooks failed (Adam, 9 Dec, scb-fa4: "one way it kind
# of catches the other way it slides until it catches again"). Their pieces are made afresh for
# Test prints 10 (stage 21): the lids' with the one hook, tested whole; the joints' with their
# release faces (scb-z2i)

# Test prints 10 (stage 21): each lid's snaps whole (scb-fa4), then the board's and the key
# plate's (scb-aeh), and both stem joints as they come apart (scb-z2i)
TEST_PRINTS += [{"name": n, "label": lab, "file": f"{n}.3mf", "test": True, "plate": "Test prints 10",
                 "filament": BLACK, "note": note} for n, lab, note in (
    ("test_head_lid", "A1: the head's lid",
     "Outer face down, as the lid, its four arms up; A1 on its inside. No rocker opening: the rocker moves "
     "to the head's underside (scb-s0v)"),
    ("test_head_lid_frame", "A2: the head body's back, round the opening",
     "Front down, as the head body: it stands on its cut edge, the back's rounds up; A2 on the bottom "
     "right rib's inner face, seen from behind. Put the lid's arms into the opening, A1 by A2, and push "
     "it in square until all four click and it sits flush on the ribs' ends. A coin in the notch under "
     "its bottom edge levers it out"),
    ("test_base_lid_rim", "B1: the base's lid, its rim",
     "Underside down, as the lid: its four arms stand on the bed in their slots; B1 on its floor"),
    ("test_base_lid_band", "B2: the base's foot",
     "Bottom down, as the base: its four catches rise from the bed inside the wall; B2 on its top. Set "
     "B1 by B2 and push the rim up into it until all four click and it sits tight on the foot. "
     "Pull apart by hand or use a coin in the shallow notch in B1 at the seam. Looking down from B2 "
     "with the B marks at 12 o’clock, find it halfway between 4 and 5 o’clock"),
    ("test_plate", "C1: the switch plate, whole",
     "Bottom down, as the plate: its six snap arms stand on the bed in their slots, two at each corbel; "
     "C1 on its top at the front, by the arrow"),
    ("test_plate_band", "C2: the base's band round the plate",
     "Bottom down, as the base: three catches on its wall, the two tongue slots at the back; C2 on a tab "
     "outside it at the front. The C2 tab stands in for the full base's arrow. Set C1 and C2 at "
     "12 o'clock. Tilt the plate in back first, its tongues into the slots, then "
     "press it down at "
     "each catch until both its hooks click under their lintels. To take it out: push each arm in with a "
     "fingernail between it and the wall, the front catch's first, lifting that side; then tilt it up and "
     "draw it forward"),
    ("test_board_jig", "D1: the lid's floor under the board",
     "Underside down, as the lid: its four hooks' arms stand on the bed in their slots; D1 on its floor, "
     "under the board. Set the real RevA board on the pegs, its flat to the flat's two hooks, and press "
     "it down until all four hooks click over its edge and it sits on the bosses. To take it off: push "
     "each hook out with a thumbnail and lift that side"),
    ) + tuple((f"test_pegs_{round(d_ * 100)}", f"E{i_ + 1}: the {d_:.2f} peg bar",
               f"Underside down, as the lid; {d_:.2f} and E{i_ + 1} on its top. Press the real board's H1 and H2 holes "
               f"(the two nearest its flat, 64.1 apart) down over both pegs: the size to keep goes "
               f"on with a firm push, stays put and comes off by hand") for i_, d_ in enumerate(P.PEG_LADDER)) + (
    )]
TEST_PRINTS += [{"name": n, "label": lab, "file": f"{n}.3mf", "test": True, "plate": "Stem joints",
                 "filament": {"material": "PLA", "colour": "white"}, "note": note, **more} for n, lab, note, more in (
    ("test_stem_plate", "F1: joint F, the key plate's disc with the stem's foot",
     "F1 prints bottom down, as the key plate.", {}),
    ("test_stem_foot_front", "F2: joint F, the stem's bottom end, front half",
     "F2 and F3 print upright with a brim, as the stem.", {"settings": STEM_BRIM}),
    ("test_stem_foot_back", "F3: joint F, the stem's bottom end, back half",
     "Clip F2 onto F3 along the seam, two clicks. Push them down into F1 together, the key in its slot, until both "
     "hooks click. Try to pull the halves apart at the bottom, and to turn them. Then pull the joint apart, "
     "firmly: the hooks' 45 degree release faces let go.", {"settings": STEM_BRIM}),
    ("test_stem_head_front", "G1: joint G, the stem's top, front half",
     "G1 and G2 print upright with a brim, as the stem.", {"settings": STEM_BRIM}),
    ("test_stem_head_back", "G2: joint G, the stem's top, back half",
     "Clip G1 onto G2 along the seam, two clicks.", {"settings": STEM_BRIM}),
    ("test_stem_sleeve", "G3: joint G, the head's sleeve",
     "G3 prints on its side, as the head body. Push the stem's top up into it, the key in its slot, until both "
     "hooks click. Try to turn it. Then pull them apart, firmly: the hooks' 35 degree release faces let go.", {}),
    )]
# placed by hand: Plynth's packing does not count a brim (PART_PLATES)
TEST_PLATES += [{"name": "Stem joints", "filament": {"material": "PLA", "colour": "white"},
                 "note": "F and G, the stem's two joints, cut from its two halves (scb-ft4s). Do the halves stay "
                         "shut at the foot and at the head, and does each joint sit without turning or rocking?",
                 "parts": [{"print": n, "x": x, "y": y, "rot": 0} for n, x, y in (
                     ("test_stem_plate", 40, 170), ("test_stem_foot_front", 92, 170), ("test_stem_foot_back", 136, 170),
                     ("test_stem_sleeve", 40, 100), ("test_stem_head_front", 92, 100), ("test_stem_head_back", 136, 100))]}]
TEST_PRINTS += [{"name": n, "label": lab, "file": f"{n}.3mf", "test": True, "plate": "Test prints 11",
                 "filament": BLACK, "settings": STEM_BRIM, "note": note} for n, lab, note in (
    ("test_seam_front", "H1: the stem's front half, a length",
     "Upright on its cut end, the seam face vertical, a brim; H1 up its right side. The tongue and the notches "
     "over each hook are on this half; fit the strip with lenses towards the shell and the flat back towards H2."),
    ("test_seam_back", "H2: the stem's back half, a length",
     "Upright on its cut end, the seam face vertical, a brim; H2 up its right side. Its two snap arms stand "
     "in the groove. " + STEM_WIRING_NOTE + " Hold H1 over H2, H1 by H2, the tongue over the groove, and push H1 onto H2 along the "
     "seam until both arms click, one after the other; then pull them apart, firmly: the hooks' 45 degree "
     "faces let go."),
    )]
TEST_PLATES += [{"name": "Test prints 11", "filament": BLACK,
                 "note": "Stage 25c. H, the stem's two halves (scb-4zi): a length of each, printed upright as the "
                         "real halves are. Does H1 push onto H2 with two clicks, sit without rattle or "
                         "twist, hold when pulled, and come apart with a firm pull without breaking an arm? "
                         "And did both print: the arms (1.2 thick, 12 long, standing free), the tongue (1.6) "
                         "and the notches over the hooks?",
                 "parts": [{"print": "test_seam_front", "x": 108, "y": 128, "rot": 0},
                           {"print": "test_seam_back", "x": 148, "y": 128, "rot": 0}]}]
TEST_PLATES += [{"name": "Test prints 10", "filament": BLACK,
                 "note": "Stage 21. A and B, each lid's snaps whole (Test prints 9's lone hooks slid off, "
                         "scb-fa4): does each lid push on with four clicks, sit without rattling, hold when "
                         "pulled, and release without breaking (B by hand or with a coin)? C, the switch plate whole in a "
                         "band of the base (scb-aeh): does it click home at all three catches, hold when "
                         "pulled up by the stem's foot, and come out again with a fingernail? D, the board on the "
                         "lid's floor (scb-aeh): does it press on with four clicks, sit without rattle, and lift "
                         "off with the hooks pushed out? E, the pegs 3.00 to 3.20: which goes into the board's "
                         "holes with a firm push and holds? That size becomes PEG_D."}]


# Pairs of parts that overlap by design, as viewer.json's clash_ok: [pattern,
# pattern] on the parts' own names, each with why. The build's own checks gate
# each of these where it matters (the strip's path, the link's gap).
CLASH_OK = [
    # the original's meshes, shown for comparison, sit where our parts are
    ["^Ref (stem|head) \\(Urban Circles\\)$", "."],
    # parts inside the RevA board's STEP that touch as the maker drew them
    # (the board and J1, C17 and D13, U7 and R17)
    ["^PCB RevA ", "^PCB RevA "],
    # the switch dummy's plate clips are drawn into its own housing
    ["^Bottom housing and flange$", "^Plate clips$"],
    # The strip sits in the rounded seat. The insertion path is checked separately.
    ["^Base shell$", "^LED strip base channel$"],
    # the link's wires are soldered to the base strip's end pads and the stem
    # strip's foot: the bundle starts inside each strip's end
    ["^LED strip (base channel|up the stem)$", "^LED link wires"],
    # the same leads drawn twice (stage 18): up the bore one by one, and as a
    # bundle in the head and from J2 in the base, where each picks the other up
    ["^Printer leads", "^Printer leads"],
    ["^Rocker leads", "^Rocker leads"],
    # the base's lid's hooks press its catches by HOOK_PRELOAD (stage 19; base_snap_checks gates it)
    ["^Lid with PCB bosses$", "^Base shell$"],
    # the lid's hooks press the board's edge down by HOOK_PRELOAD (stage 21; board_hold_checks gates it)
    ["^Lid with PCB bosses$", "^PCB RevA board$"],
    # the stem's crush ribs bite STEM_RIB_BITE into the plate's foot and the head's sleeve, and its hooks
    # bear on their grooves by STEM_PRELOAD (scb-ft4s; stem_overlap_checks gates the rest)
    ["^Stem (front|back) half", "^Switch plate with stem foot$"],
    ["^Stem (front|back) half", "^Head body$"],
    # the lid's hooks press the ribs' lips by HOOK_PRELOAD and its crush ribs bite the
    # opening's sides by LID_CRUSH (stage 17c; head_checks gates both)
    ["^Head lid", "^Head body$"],
    # the screwdriver reaches the printer's right screw through the open back, drawn with the lid on
    ["^Screwdriver ", "^Head lid"],
    # the rocker's plug, behind the printer, sits on its leads (stage 22)
    ["^Rocker's XH-2 plug", "^Rocker leads \\(to J2\\)$"],
    # stage 18 (scb-da8): each lead group starts in its plug's top; J7's ends at the
    # base strip's right end; J8's, J9's and J2's run on up the bore, drawn there apart
    ["^Leads J2 ", "^Plug J2 "], ["^Leads J3 ", "^Plug J3 "], ["^Leads J4 ", "^Plug J4 "],
    ["^Leads J5 ", "^Plug J5 "], ["^Leads J6 ", "^Plug J6 "], ["^Leads J7 ", "^Plug J7 "],
    ["^Leads J8 ", "^Plug J8 "], ["^Leads J9 ", "^Plug J9 "],
    ["^Leads J7 ", "^LED strip base channel$"],
    ["^Leads J(8|9) ", "^Printer leads up the bore"], ["^Leads J2 ", "^Rocker leads up the bore"],
    # each lead's end goes into its plug (the power lead comes in at a slant)
    ["^Printer leads' plugs ", "^Printer leads \\(J8 data, J9 power\\)$"],
]


def test_group(pieces):
    """The test pieces as they lie on the bed, set beside the model (+x)."""
    kids = []
    x = 90.0
    for name, part in pieces:
        bb = part.bounding_box()
        kids.append(named(part.moved(Pos(x - bb.min.X, -bb.center().Y, 0)), f"Test {name[5:].replace('_', ' ')} (as printed)", "test"))
        x += bb.size.X + 10
    return Compound(children=kids, label="Test prints")
