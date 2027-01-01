"""Every number in the Scribe Evolution enclosure concept, in one place.

model.py reads this file and nothing else. Each number says where it came
from: [Fusion] (Adam's Fusion design, read through MitCad's import of
scribe-evolution-2.mitcad), [KiCad] (RevA .kicad_pcb), [the drawing] (the
Cashino CSN-A4L manual), [3MF] (Urban Circles' Project Scribe.3mf meshes),
[decision], [guess] or [measured]. A decided number carries its range.

Frame: the base's axis is z, z = 0 is the table, +y is towards the board's
flat (KiCad's y flipped). The board's own frame is its circle's centre.

The buttons are Baby Kangaroo MX switches with 2U plate-mount stabilisers,
the outside follows the original's curves, and the head holds the CSN-A4L
printer. Each stage's changes are in git log and the comments by each number.
"""
from __future__ import annotations

# --- material ------------------------------------------------------------
# Adam, 7 Dec 2026: the parts are white PLA (not PETG), so the LED light
# diffuses through them. PLA is stiffer and more brittle than PETG: snaps
# get less strain (SNAP_STRAIN_MAX) and clearances stay at the guide's 0.2.
MATERIAL = "white PLA"            # [decision, Adam 2026-12-07]
FIT = 0.2                         # [decision, 0.15-0.3] a side, sliding/push fit
SNAP_STRAIN_MAX = 0.02            # [decision, 0.015-0.025] PLA (PETG ~0.04)

# --- the base's outside (Adam: "the outside of the Fusion base is right") ---
# Fusion parameters, names as in the file. AdamScribeParameters' "radius"
# values are diameters (brief), and so are these: the lid's bbox is +-54.6.
BASE_D_BOTTOM = 95 * 1.15         # [Fusion] Base_outer_radius = 109.25 (a diameter)
BASE_D_TOP = 95.0                 # [Fusion] Base_inner_radius (a diameter)
BASE_H = 25.0                     # [Fusion] Base_height
BASE_WALL_FUSION = 2.0            # [Fusion] Base_shell_thickness (too thin for the LED band)
LID_T = 5.0                       # [Fusion] the "Base lid" body is z 0..5
CENTRE_HOLE_FUSION = 7.0          # [Fusion] base_centrehole_diameter (too small: see CABLE_BORE)

# --- the original's curves, sampled from the meshes -------------------------
# Base flank: Fusion's "Lower base" mesh (3D models/Fusion export/Lower base.3mf)
# is an ELLIPSE at every height, not a circle: (z, x semi-axis, y semi-axis),
# read at 0/180 and 90/270 degrees and checked at 45 degrees. z 0 is
# extrapolated from z 2 and 4 (the mesh starts at z 2, under it was the lid).
BASE_ELLIPSES = [                 # [the original]
    (0.0, 54.3, 54.7), (2.05, 52.89, 54.17), (4.0, 51.52, 53.66), (6.0, 50.38, 53.10),
    (8.0, 49.47, 52.52), (10.0, 48.80, 51.89), (12.0, 48.31, 51.30), (14.0, 47.97, 50.68),
    (16.0, 47.75, 50.03), (18.0, 47.63, 49.44), (20.0, 47.55, 48.84), (22.0, 47.51, 48.27),
    (24.0, 47.50, 47.75), (25.0, 47.50, 47.50)]
# Cap dome: Fusion's button layer (Buttons.3mf, Fillet1), the same at every
# angle: (r, height above the cap's outer edge). Convex, 5 tall at the inner edge.
CAP_DOME = [                      # [the original]
    (47.5, 0.0), (46.37, 0.5), (45.3, 1.0), (44.15, 1.5), (42.88, 2.0), (41.5, 2.5),
    (39.96, 3.0), (38.19, 3.5), (36.04, 4.0), (33.19, 4.5), (31.09, 4.75), (29.0, 5.0), (27.0, 5.0)]
# Neck: Urban Circles' "Straight Neck + Upper base" (Project Scribe.3mf object 1,
# out/ref/stem.stl), sampled 7 Dec 2026 (stage 3) by sections of the mesh.
# Foot flare: (z in its own frame, r), from where it is wider than our pole
# down to the neck. Stage 3 uses it as it is: the neck is the original's r 9.3.
UC_FOOT_FLARE = [(-20.0, 29.91), (-19.0, 28.21), (-18.0, 26.68), (-17.0, 25.28), (-16.0, 24.01),
                 (-15.0, 22.83), (-13.5, 21.22), (-11.5, 19.33), (-9.5, 17.67), (-7.5, 16.22),
                 (-5.5, 14.95), (-3.5, 13.83), (-1.5, 12.86), (0.5, 12.02), (2.5, 11.3), (4.5, 10.7),
                 (6.5, 10.21), (8.5, 9.83), (10.5, 9.56), (12.5, 9.39), (14.5, 9.31)]  # [the original]
# Head flare: (z, r, centre shift towards the lean). It is not round about the
# axis: it leans with the top, its centre moving 1.4 towards the side the top
# faces. 124 and 126 are carried on past the top plane, which cuts them.
UC_HEAD_FLARE = [(104.0, 9.3, 0.03), (106.0, 9.33, 0.04), (108.0, 9.48, 0.13), (110.0, 9.74, 0.25),
                 (112.0, 10.07, 0.41), (114.0, 10.47, 0.57), (116.0, 10.93, 0.75), (118.0, 11.47, 0.94),
                 (120.0, 12.1, 1.14), (122.0, 12.85, 1.4), (124.0, 13.7, 1.65), (126.0, 14.6, 1.9),
                 (128.0, 15.55, 2.15)]
                                  # [the original] to 122; 124 to 128 [scaled] on. 128 since
                                  # scb-j1e: the top plane, which rises towards the front,
                                  # passed over 126 there, so the front of the stem's top was
                                  # 126's flat end, up to 0.9 under the spigot's foot
UC_TOP_Z = 124.97                 # [the original] the top plane's height on the axis
HEAD_TILT = 10.0                  # [the original] the stem's angled top, fitted to the
                                  # mesh's top face: 9.9 (area-weighted normal) to 10.3
                                  # (plane fit), facing the head's back. The head sits
                                  # on it, so it leans back 10 degrees and the printer's
                                  # paper exit faces up towards the user
UC_NECK_R = 9.3                   # [the original]

# --- the button ring -------------------------------------------------------
BTN_R_IN = 25.3                   # [decision, Adam 2026-12-07: plate option C] caps start
                                  # at r 25.3 (Fusion 27): 1.7 further in, with SW_R, so
                                  # the switch's top housing stays under the caps
POLE_R = 24.6                     # [decision, Adam 2026-12-07: plate option C] the centre
                                  # pole (Fusion 26.7, stage 2 to 5 26.3): 0.7 from the
                                  # caps, so a cap that wobbles on its stem does not rub
                                  # it (CAP_CLEAR)
BTN_SPLIT_GAP = 1.0               # [decision, 0.8-1.2] between caps (Fusion 0.4: the
                                  # travel check fails at 0.4, seen 7 Dec 2026)
CAP_CLEAR = 0.5                   # [decision, 0.4-0.6] least gap from a cap to a
                                  # neighbour, the pole or the lip, all through its travel
# The lip (stage 11, Adam 9 Dec 2026: "I prefer it if the base had a clean line
# up and then the buttons ... go inside a lip and the buttons are smaller as a
# result"). It replaces stage 4's collar, which stood 1.7 out from the original
# with a 45 degree shelf under it. Stage 11b (Adam: "continue the tapering all
# the way from the base to the top of the side rather than stopping at one point
# and then going straight"): the base's outside is one loft from the foot to the
# lip's top, its taper carried on past the original rim (r 47.5, a circle at
# z 25) by LIP_TAPER, and the lip's top follows the caps' dome. The lip's inside
# is the plate's cavity, straight up, so the plate still drops in square; that
# and LIP_WALL_MIN are what stop the taper going further (the original's own
# slope along y, 0.25 a mm, would leave 0.3 of wall at the top). The caps are
# LIP_GAP inside it, their dome the original's cut off at BTN_R_OUT, and their
# upright edge (CAP_SKIRT) sits hidden in the lip. Their underside no longer
# reaches the rim, so the hard stop is a rib on the plate (STOP_RIB).
BTN_R_DOME = 47.5                 # [Fusion] button bodies' bbox reach +-47.5: where CAP_DOME starts
LIP_WALL_MIN = 1.0                # [decision, Adam's floor 1.0, 9 Dec 2026; 1.0-1.6] the lip's wall
                                  # at its thinnest: its top, along y, where the taper has gone furthest
LIP_GAP = 0.5                     # [decision, 0.4-0.6] the cap's outer edge to the lip's inside,
                                  # the same all through the travel (both upright); under
                                  # CAP_CLEAR (0.5) it would rub a cap that wobbles, over 0.6
                                  # it reads as a dark ring
STOP_RIB = (1.6, 0.4, 14.0)       # [decision] the plate's stop rib under each cap: wide, in
                                  # from the cap's outer edge, and its ends this far from each
                                  # split's line: clear of the plate's snap arms (stage 21; 4.0
                                  # while the plate's screws sat under the splits)
STOP_RIB_STAB = (0.7, 0.3, 0.05)  # [decision, scb-t9xr] the rib is cut away, full height, in front of
                                  # each stabiliser's flange, which reaches r 44.3 into it: the gap
                                  # each side of the flange; the least to leave there with the
                                  # housing at the large end of STAB_TOL; and its play in its cutout
STOP_RIB_BEAR = (30.0, 5.0)       # [decision] mm2 a cap lands on: on the whole rib, and at least
                                  # on each of its three pieces (1.6 wide, so 3.1 long)
BTN_T = 5.0                       # [Fusion] button_layer_thickness
BTN_Z0 = 27.0                     # [Fusion] cap underside (deck top 25 + button_travel 2)
BTN_TRAVEL = 2.0                  # [Fusion] button_travel; concept keeps 2 at the switch
BTN_SPLIT_DEG = (0, 90, 180, 270) # [Fusion] split lines on the x and y axes
BTN_GAP_FUSION = 0.2              # [Fusion] tolerance

# --- MX keys: THE SOFA PANEL'S PROVEN NUMBERS (~/dev/sofa-panel-tab5/enclosure/params.py)
MX_HOLE = 14.0                    # [standard] MX plate cutout
MX_HOLE_FIT = 0.10                # [the sofa, printed and fitted] added to the stabiliser cutouts
                                  # and the wire's slot (the switch hole has its own, below)
MX_SWITCH_FIT = 0.30              # [measured, 8 Dec 2026 test print] added to the switch hole:
                                  # 14.30. At 0.10 (14.10) the Baby Kangaroo clicked in and held
                                  # but its action was squashed; Adam: "maybe just like 0.2 mil
                                  # more... too tight by like 10%". Stabilisers not reported yet
PLATE_CLIP_T = 1.5                # [standard] switches and plate-mount stabs clip into this
MX_STEM_TOP = 10.40               # [the sofa, from the model] stem tip above the plate top
MX_STEM_CROSS = 3.72              # [the sofa] cross length
MX_BELOW = 5.04                   # [the sofa] housing below the plate's top
MX_PINS = 3.3                     # [standard] pins below the housing
MX_SOLDER = 1.0                   # [decision] a wire soldered on a pin
# --- THE BABY KANGAROO SWITCH, as a component (stage 9, 9 Dec 2026) -------
# Its own frame: z = 0 the switch plate's top face, the stem on the z axis.
# Sources: [measured, 9 Dec 2026] Adam's calipers on one switch; [Cherry]
# Cherry's MX datasheet, numbers the brief or parts-stock.md give; [estimate]
# after Cherry's drawing, not measured: the sizes for Adam to check.
BK_TOP_FACE = 10.0                # [measured, 9 Dec 2026] the top housing's flat top face, across
BK_TOP_1MM = 11.5                 # [measured, 9 Dec 2026] across, 1 mm below the top face
BK_TOP_ROUND_H = 1.0              # [measured, 9 Dec 2026] the rounded edge: the 11.5 is 1 mm down
                                  # (confirmed on the sheet, 9 Dec)
BK_SLIDER = (7.9, 5.5)            # [measured, 9 Dec 2026] the raised collar round the stem, a
                                  # rectangle with straight sides (Adam, 9 Dec);
                                  # which way it lies was not recorded, so the checks try both
BK_CROSS_H = 3.6                  # [measured, 9 Dec 2026] the cross above the collar
BK_TIP_FROM_FACE = 4.5            # [measured, 9 Dec 2026] top face to the stem tip
BK_SLIDER_H = BK_TIP_FROM_FACE - BK_CROSS_H   # DERIVED 0.9: the collar above the top face
BK_FLANGE = (15.9, 15.6)          # [measured, 9 Dec 2026] the flange that sits on the plate:
                                  # long, wide. Which way the 15.9 lies was not recorded; drawn
                                  # along x, the same way as the collar's 7.9 (Cherry: 15.6 square)
BK_BOTTOM_TO_COLLAR = 11.6        # [Cherry] housing bottom to the collar top
BK_BELOW = 5.0                    # [Cherry] housing bottom below the plate's top
BK_PIN_L = 3.3                    # [Cherry] the metal pins below the housing
BK_COLLAR_Z = BK_BOTTOM_TO_COLLAR - BK_BELOW  # DERIVED 6.6: the collar top above the plate
BK_FACE_Z = BK_COLLAR_Z - BK_SLIDER_H         # DERIVED 5.7: the top face above the plate
BK_TIP_Z = BK_FACE_Z + BK_TIP_FROM_FACE       # DERIVED 10.2: the stem tip above the plate
BK_TOP_BASE = 13.7                # [measured, 9 Dec 2026] the top housing's skirt, square, just
                                  # above the flange (was 14.6, a guess); the taper starts
                                  # BK_SHOULDER in from it and runs up to BK_TOP_1MM
BK_FLANGE_T = 0.8                 # [estimate] the flange's thickness
BK_SKIRT_H = 1.0                  # [estimate] the top housing's upright skirt above the flange,
                                  # BK_TOP_BASE wide; the taper starts above it
BK_SHOULDER = 0.3                 # [estimate] the step in, a side, from the skirt to the taper
BK_CORNER_R = (1.0, 0.6)          # [estimate] the top housing's corners in plan: base, top face
BK_BOTTOM = 14.0                  # [measured, 9 Dec 2026] the bottom housing, square
BK_BOTTOM_CORNER = 0.5            # [estimate] its corners in plan
BK_BOTTOM_TAPER = (1.0, 0.4)      # [estimate] its lower edge: tapers over 1.0 tall, 0.4 in a side
BK_CLIP = (5.5, 0.3, 4.6)         # [estimate, scaled from Cherry's drawing] each plate clip: the
                                  # tab 5.5 wide and 4.6 tall (up from the housing's bottom), its
                                  # catch 0.3 out (0.5 until scb-t9xr: the stabiliser's wire, at its
                                  # scaled height, would run into that, and Adam's switch and
                                  # stabilisers worked together on Test prints 5) with a flat top on the plate's underside
BK_CLIP_RAMP = 3.0                # [estimate] the catch's ramp, back to the face
BK_CLIP_SLIT = 0.3                # [estimate] the slits down each side of the tab
BK_CROSS = (4.0, 1.05)            # [measured, 9 Dec 2026] the switch's cross: each arm long, and
                                  # thick (was 1.17, an estimate). The cap's socket (STEM_CROSS) is
                                  # tuned to fit and stays as it is

BK_SLIDER_DEPTH = 1.2             # [estimate] the slider reaches this below the top face at rest
BK_OPENING_DEPTH = 4.8            # [estimate] the top face's opening, this deep (the slider's
                                  # 1.2 plus 3.4 travel plus 0.2); the real housing is hollow
BK_SLIDER_SLOT = 0.15             # [estimate] the top face's opening round the collar, a side
BK_POST = (4.0, 3.0, 0.5)         # the centre post: across [estimate]; below the housing
                                  # [measured, 9 Dec 2026] (was 2.9); chamfer [measured, 9 Dec 2026]
BK_PIN_D = 1.5                    # [estimate] the metal pins, across
BK_PIN_TIP = (0.7, 0.5)           # [estimate] each pin's pointed tip: long, across at the end
BK_PINS = ((-3.81, 2.54), (2.54, 5.08))  # [estimate, Cherry's footprint] the pins from the stem
BK_PLATE = 1.5                    # [assumed: Cherry's plate is 1.5] the plate the clips catch
BK_SOLDER_D = 2.5                 # [decision] a soldered wire round each pin, for the clash checks
MX_ACTUATION = (2.0, 0.6)         # [standard] where it registers, +-
MX_TRAVEL = 4.0                   # [the sofa: worst case; Baby Kangaroos travel 3.4]
STAB_W, STAB_N, STAB_S = 6.7, 5.6, 6.6   # [the sofa: Gateron KS-51 drawing] main opening
STAB_SLOT = (3.25, 8.0)           # [the sofa] wire-side slot: width, reach from centre
STAB_LUG = (8.4, -0.35, 2.45)     # [the sofa] wedge notches: across, from, to
STAB_CHANNEL = 5.1                # [the sofa: fitted] the wire's slot, across
STAB_OFFSET_2U = 11.938           # [standard] each stab housing from the switch
# --- THE GATERON KS-51 2U STABILISER, as a component (scb-t9xr, 1 Jan 2027) ----
# Until then its housing was a box that stopped 5.1 out from the stem, so no check saw the real
# flange (7.56 out) pressed against the plate's stop rib. Frame: x along the wire, y from the stem
# out to the base's wall (the wire is on -y), z from the plate's top face. Sources: [the drawing] a
# dimension on page 6 of Gateron's Stabilizer Assembly Specification Manual (11 Nov 2025);
# [measured] Adam's calipers; [scaled] read off that page's picture, which its own 17.40 and 6.70
# (plan) and 6.50 (end view) set to within about 0.05; no height is dimensioned there; [photo]
# judged from Adam's photos of his own parts.
STAB_LENGTH = 17.4                # [measured, 1 Jan 2027: Adam, "it's 17.4mm"; the drawing 17.40 +-0.2]
STAB_TOL = (0.2, 0.1)             # [the drawing] on the length, on the width
STAB_OUT = 7.56                   # [scaled] the flange's outer end from the stem; the clip's is the
                                  # rest of the length, 9.84, on the wire's side
STAB_WIDE = (6.7, 7.9, 6.5)       # [the drawing] across: the housing, over its wedges, its pillars
STAB_FLANGE = (1.58, -7.94)       # [scaled] the flange on the plate's top: thick, and its arms' ends
                                  # on the wire's side
STAB_FRAME = (3.2, 3.9, 6.88)     # [scaled] the window in the flange's outer end: across, from, to
STAB_ARMS_GAP = ((3.54, -5.25), (2.2, -4.05))  # [scaled] the gap between the wire end's two arms:
                                  # across, in to y; then narrower, in to the pillars
STAB_PILLARS = (6.04, 1.70, -4.05, -2.18, 2.18, 3.92, 0.88)  # [scaled] the four L pillars: top, wide
                                  # along x, the y of the two on the wire's side, of the outer two,
                                  # and how thick each leg is
STAB_BODY = (4.65, -6.55, 5.5, 4.4)  # [scaled] under the flange: deep; [photo] from y, to y at the
                                  # top, to y at the bottom (its outer end slopes in)
STAB_WEDGE = (-0.07, 1.92, 0.9)   # [scaled] the side wedges, from y to y; [photo] to y at the bottom
STAB_LATCH = (2.28, 4.5, 5.35, 6.3, 4.6)  # the latch in the frame: 2.28 wide [the drawing]; its y
                                  # from, to, and to its catch under the plate, and its top [scaled]
STAB_CLIP = (-8.36, 2.0, 0.98, 5.0)  # the wire's clip, a bar under the plate past the body: its
                                  # inner face [scaled]; its top below the plate's [photo; at most
                                  # 1.5, as the plate runs over it]; its foot's thickness [scaled,
                                  # the housing's bottom to the wire's] and width [photo]
STAB_WIRE = (-8.0, -2.9, 0.8)     # wire pivot y, z, radius. Radius [the drawing]: 1.60 +0 -0.05
                                  # across. y, z [scaled]; z was -3.47, from the sofa's model
STAB_WIRE_END = (1.2, 2.45)       # each arm's end in its stem, y [the sofa, from the model] and z
                                  # [scaled: the wire's round end in the end view tops out at 3.3]
                                  # at rest; it goes down with the stem, the arm turning about the
                                  # pivot (stage 15: the wire was a box)
STAB_WIRE_BEND = 2.3              # [scaled] the wire's bend between its run and each arm, radius
STAB_CROSS = ((4.0, 1.25), (1.08, 3.95))  # [the drawing] the stabiliser's stem cross as two
                                  # bars, x by y (Gateron's manual, section 4, KS-51): 4.00 by 1.25
                                  # along the wire, 1.08 by 3.95 across it
STAB_SLIDER = (4.4, 5.7)          # [scaled] the slider under its cross, x by y
STAB_SLIDER_Z = (-0.5, 6.6, 10.1)  # the slider at rest: its bottom [estimate: what 4.0 of travel
                                  # leaves inside the housing], its shoulder and its cross's top [scaled]
STAB_CAP_BOX = (6.7, 12.2, 6.0)   # [decision, printed] the box each printed cap's stabiliser pockets
                                  # are cut round: wide, long (its top 2.0 shorter), above the plate.
                                  # Until scb-t9xr it stood for the whole housing. The caps are
                                  # printed, so it stays; cap_gap_gate holds the real housing to it
STEM_BOSS_D = 5.5                 # [decision] central MX boss through the 5.8 opening
STAB_BOSS_D = 5.9                 # [decision, scb-qn4] both outer bosses, 59 passed the physical
                                  # comparison with 55 on 13 Dec 2026. Keep the cross fit unchanged.
STEM_CROSS = ((4.03, 1.25), (1.15, 4.23))  # [the sofa, KeyV2] the socket's bars
STEM_FIT = 0.25                   # [measured, 9 Dec 2026 ladder, Test prints 4: Adam "25 is good"] added to each socket
                                  # bar, so the slots are 4.33 x 1.55 and 1.45 x 4.53 round the
                                  # measured cross (BK_CROSS, 4.0 x 1.05). At the sofa's 0.2 the cross
                                  # did not go in (our caps print underside down, so the socket's
                                  # mouth is the squashed first layer; the sofa's print face down).
                                  # At 0.4 Adam: "the cross goes in easily but ... doesn't grip it
                                  # and the keycap wobbles". TEST_SOCKET_FITS checks either side
TEST_SOCKET_FITS = (0.25, 0.30, 0.35, 0.40, 0.45)  # [decision] the socket fit ladder, one piece each,
                                  # tried on the switch stem and a stabiliser stem (the sofa's stab
                                  # needed about 0.1 more); 0.20 left off: the cross would not go on
TEST_SOCKET_BLOCK = (12.0, 1.2)   # [decision] each ladder piece: square, and its roof over the
                                  # socket (CAP_ROOF's range), so it is held and pushed like a cap
STAB_STEM_FIT = 0.25              # [measured, 9 Dec 2026 ladder: Adam, 25 "the right combination"]
SOCKET_WALL_MIN = 0.4             # [decision, stage 20, scb-byb] least wall round a cap socket's slot,
                                  # at its corners: Test prints 5's (0.40) held, "rock solid". Two
                                  # lines (0.8) would take a boss 6.29 across, and the switch's top
                                  # face takes 5.6 at most down its opening (5.8, BOSS_GAP_MIN a side)
STEM_DEPTH = 4.0                  # [standard] socket depth
CAP_SEAT = MX_STEM_TOP - min(STEM_DEPTH, MX_STEM_CROSS)   # DERIVED 6.68: cap underside above plate
CAP_ROOF = 1.2                    # [decision, 1.0-1.6] cap above a socket or pocket
SW_R = 34.0                       # [decision, Adam 2026-12-07: plate option C, 33.8-34.2]
                                  # each switch's radius, mid-quarter. Stage 3 to 5:
                                  # 35.75, where each stabiliser opening's far corner
                                  # came 0.13 from the plate's edge and the first button
                                  # test print broke there. Moving it in moved the caps'
                                  # inner edge (BTN_R_IN) and the pole (POLE_R) with it,
                                  # so the pocket over the switch still closes all round
                                  # (CAP_INNER_WALL), a bridge
CAP_INNER_WALL = 0.9              # [decision, 0.85-1.2] least wall between the pocket and
                                  # the cap's inner edge (two 0.42 lines and a bit)
REST_GAP = 3.0                    # [decision, 2.8-3.5] cap underside above the base rim
                                  # at rest; the stop rib, level with the rim, is the hard
                                  # stop, past actuation
CAP_SKIRT = 3.0                   # [decision, 2.8-3.4] the cap's vertical outer edge
                                  # under the dome (Fusion: a knife edge): the cap must be
                                  # CAP_ROOF thicker than the pocket over the switch
POCKET_SLOPE_CLEAR = 0.3          # [decision, Adam's 0.3 floor, 9 Dec 2026] least gap, square to the
                                  # face, from each pocket's 45 degree walls to its housing, with
                                  # the cap fully pressed (stage 10: the walls were upright, 0.5 out)
POCKET_STAB_WALL = 75.0            # [decision, 45-90] each stabiliser pocket's walls, degrees from
                                  # level: at 45 its mouth's inner corner crossed the split edge
                                  # (-0.27, need 2.0); at 75 it keeps 2.26
POCKET_STAB_MARGIN = 0.2          # [decision, stage 20, scb-ps2: 0.1-0.3] added to a stabiliser
                                  # pocket's clearances (POCKET_SLOPE_CLEAR, POCKET_TOP_CLEAR), as
                                  # its housing's sizes are soft (STAB_CAP_BOX): one up to 0.2
                                  # bigger still keeps Adam's 0.3. The switch's pocket has none: its
                                  # housing is measured, so its 0.3 is the floor itself, and its
                                  # mouth is 1.01 from the cap's inner edge (CAP_INNER_WALL 0.9)
CAP_POCKET_WALL = 0.85            # [decision, two lines, scb-o7ny] the wall left between the switch pocket and a
                                  # stabiliser pocket where their mouths meet: whole on the bed, not a V
                                  # whose edge starts in mid-air
POCKET_TOP_CLEAR = 0.3            # [decision, 0.25-0.5] pocket's ceiling above the housing
                                  # with the cap down on the rim (the hard stop, so this
                                  # gap is fixed); was 0.5, lowered to keep CAP_ROOF over
                                  # the pocket's outer corner once SW_R moved out
CORBEL_SPLITS = (0, 90, 180)      # [decision] the splits (before SPLIT_TURN) with a corbel; not
                                  # the fourth, at 270 + SPLIT_TURN, over the barrel jack J12
# The plate's snaps (stage 21, scb-aeh; Adam, 9 Dec, of the board and the key plate: "yes, snap
# both"): no screws. At each corbel two of the one hook's arms (HOOK_*) stand on the bed in a slot
# through the plate's edge, tip to tip either side of the split, and their hooks click under a
# lintel on the base wall over the corbel. A key press pushes the plate onto its corbels; the hooks
# only take a cap being pulled off, so their tops are square (HOOK_BACK 90, as the stem's joint 2
# that clicked on Test prints 9): each holds until its arm reaches the strain limit bent upwards,
# about 24 N, so the four beside one key hold about 5 times a 20 N pull. For service, push each
# arm in with a fingernail between it and the wall and lift that side (assembly guide).
PLATE_CATCH_R = 44.6              # [decision] the catches' face, out from the axis: the base wall's
                                  # inside under the plate at the sides, so a catch stands on it
PLATE_HOOK_GAP = 2.0              # [decision] the base's cheek between a split's two windows
PLATE_CHEEK = 1.5                 # [decision] the cheeks at a catch's ends, along the wall
PLATE_LINTEL_Z = 22.7             # [decision] the lintels' underside: high enough that each catch
                                  # leaves the strip's way in, to 1.0 over the plate's underside,
                                  # and rises off the wall at 45 degrees (the front, where the wall
                                  # under the plate is 45.9 out) before it reaches the hook
PLATE_LINTEL = 1.5                # [decision] each lintel over its window, tall
PLATE_ARM_TOP = 24.5              # [decision] each arm's top: CAP_CLEAR under the caps pressed home
                                  # (25.0), as tall as it can be: a square hook holds until its arm
                                  # bends up, so the hold goes as its height squared (24.4: 96 N for
                                  # the four beside a key)
# The plate's back (scb-gz3, stage 16): no screw can go at the fourth split, so two tongues on
# the plate's back edge, PLATE_TONGUE_SPREAD either side of it, go into slots in the base wall.
# The plate goes in tilted, back down: tongues into their slots, then the front down onto its
# corbels and the three screws. A slot holds its tongue FIT above and PLATE_TONGUE_DROP below,
# the room it dips by as the plate tilts in, so the back can neither lift nor sag past that.
PLATE_TONGUE = (6.0, 1.0, 1.0)    # [decision, w 5-8, reach 0.9-1.2, t 1.0] along the wall,
                                  # out past the plate's edge, and thick, from its underside
PLATE_TONGUE_SPREAD = 18.0        # [decision, 15-20] degrees each side of the back split: clear
                                  # of the barrel jack's opening, which reaches the plate there
PLATE_TONGUE_DROP = 0.4           # [decision, 0.35-0.5] the slot's floor under the tongue
CORBEL_TOP = 4.0                  # [decision, 3-5] each corbel's top, in from the strip's path,
                                  # that the plate rests on (stage 21: until then the plate screw's
                                  # insert and 1.5 round it set it, 7.5)
CORBEL_W = 6.0                    # [decision, 5-8] a corbel across, along the wall (stage 21: 8.0,
                                  # the insert and 1.75 each side)
CORBEL_CLEAR = 1.0                # [decision, 0.5-1.5] a corbel's foot and its 45 degree underside
                                  # past the board's edge and over its parts. Stage 15: a corbel
                                  # stands on a pillar from the base's foot, outside the board, and
                                  # reaches in over the board's edge where it must (scb-fob: until
                                  # then each corbel grew from the wall through the strip's channel)
PLATE_EDGE_FIT = 0.3              # [decision] plate's edge to the base wall
PLATE_WALL = 1.6                  # [decision, Adam 2026-12-07: plate option C, 1.2-2.0]
                                  # the base wall beside the plate and above it, at its
                                  # thinnest (stage 2 to 5: 3.0). The base's inside is
                                  # straight up from the plate to the rim, so the plate
                                  # drops in square; the thinnest wall is where the
                                  # collar's shelf meets the flank, about z 23.5
BTN_R_OUT = BTN_R_DOME - PLATE_WALL - LIP_GAP   # DERIVED 45.4: the caps' outer edge (stage 10:
                                  # 47.5), LIP_GAP inside the lip, whose inside is the plate's
                                  # cavity (PLATE_WALL inside the original rim)
PLATE_MARGIN_MIN = 3.0            # [decision, 2.5-4: the stage 5 brief, "about 3"] least
                                  # plate past any key cutout. The first button test print
                                  # (stage 3's) broke where it was 0.13 (a stabiliser's far corner)

# The button test print (stage 3): key 1's window of the real plate, on a skirt.
TEST_MARGIN_U = 7.5               # [decision, 7-9] window past each stabiliser's centre:
                                  # its wedge notches reach 4.2, the skirt is inside that
TEST_MARGIN_V = (13.0, 12.5)      # [decision] inwards (the wire's slot reaches 8) and outwards,
                                  # past the plate's edge (stage 6: was 10), so the piece's
                                  # outer side is the real plate's edge
TEST_SKIRT_T = 1.6                # [decision] four 0.42 lines
TEST_FOOT_CLEAR = 1.0             # [decision] under the switch's pins, standing on the table
# The LED channel test (stage 6): an arc of the real base at the LED band.
TEST_LED_ARC = 60.0               # [decision, 60-80] along the wall, at the strip: 9 LEDs at
                                  # 6.25. Centred between two corbels (45 + SPLIT_TURN, so 35
                                  # since stage 11), 70 would reach them
# The rocker panel test (stage 6): the real base round the rocker's pad.
TEST_ROCKER_FRAME = 3.0           # [decision, 2-5] wall kept past the pad each side and above
TEST_FOOT = (12.0, 1.6)           # [decision] a flat foot inwards from the coupon's foot:
                                  # how far, how thick. Not part of the base: it stands the
                                  # 3 mm wall up on the bed and is what you hold

# The four user buttons are NOT on the PCB (KiCad, HW_buttons sheet): GPIO 5-8
# come out on J3, J4, J5, J6 (JST XH 2-pin); each MX switch is wired back to one.
# (The tactile-switch, hinge and two-post concepts are in commit 32550b8.)
SW_ANGLE = 45.0                   # [decision] each switch at the middle of its quarter
KEY_TURN = -10.0                  # [decision, -9 to -12] every key turned this far
                                  # round from the middle of its quarter (6 mm at the
                                  # switch), the same on all four so the caps are one print.
                                  # Under -9, key 3's stabiliser housing sits on the
                                  # barrel jack J12 (checked at 0, -5, -7, +5, +8), and at
                                  # 0 key 2's switch touches the rocker (stage 11)
SPLIT_TURN = KEY_TURN             # [decision, Adam 9 Dec 2026: "Yes, turn the caps"] the caps'
                                  # split lines (Fusion's BTN_SPLIT_DEG, on the axes) turned
                                  # with the keys, so every switch sits in the middle of its
                                  # cap with its stabilisers square to the arc and the load
                                  # centred (scb-s7i). The corbels, the plate's snaps and its
                                  # stop rib turn with the splits

# --- the deck and walls (LED band rules) ------------------------------------
DECK_T = 2.5                      # [decision, 2-3]
LED_STRIP_W = 5.0                 # [measured, Adam's calipers 2026-12-07] the strip's
                                  # width. It stands on edge in the U channel, whose room
                                  # is LED_BAND_Z: 6 mm of strip at most
LED_STRIP_T = 2.6                 # [measured, Adam's calipers 2026-12-07] strip + LED
                                  # height, at the LEDs (was a 3.0 guess)
LED_COVER = 3.0                   # [decision, 2.5-5] plastic between strip and outside
LED_CHANNEL_FIT = 0.4             # [decision, 0.3-0.6] channel wider than the strip
BASE_WALL = LED_COVER + LED_STRIP_T + 1.2   # cover + strip + inner lip = 6.8
BASE_WALL_LOW = 3.0               # [decision, 2.5-3.5] wall below the band, where the
                                  # board's edge (48 from the axis) and USB-C reach the wall
LED_BAND_Z = (10.5, 16.0)         # [decision] the U channel's floor, and the most the
                                  # strip may reach: above the board's edge (whose
                                  # 45 degree shelf it needs), below the switches
LED_LIP = 2.0                     # [decision, 1.5-3] the channel's inner lip, tall
# The full ring (stage 18, scb-4f1, Adam 9 Dec: "a full ring around the base ... very
# important"). Until then the channel stopped LED_PORT_SECTOR (60) degrees left of the back
# and short of the rocker's pad on the right (LED_ROCKER_GAP), so it ran just over half way
# round. The rocker has left the base (scb-d5u), and the gap at the back is now only USB-C's
# and the barrel jack's openings (2.1 apart, so one gap), cut square to the wall's line as
# the openings are, LED_PORT_MARGIN wider each side. The strip can't be carried past them:
# the jack spans the LED band and the USB-C opening overlaps its lower edge.
LED_PORT_MARGIN = 1.5             # [decision, 1.0-2.0] wall left between each opening and the
                                  # channel's end, along x
LED_USB_KEEP_OUT = 14.0           # [decision] minimum width reserved around J1 before the margin.
                                  # Following a narrower USB cut moves the strip into J7's lead space.
LED_PITCH = 6.25                  # [Adam's strip: 160 a metre, parts-stock.md] LED to LED
BAND_PART_CLEAR = 0.4             # [decision, 0.4-0.8; 0.5 cut 0.06 mm3 of the channel's floor by L1] a board part to the band's shelf and lip,
                                  # where the band is let in over it (L1 at the back right)
# The strip up the stem (stage 15, scb-1xy). The neck's wall is 2.0, so a base-style
# channel (7.2 of wall) cannot be cut into it: the strip lies flat in a slot on the
# bore's front wall (+y, towards the user), LEDs out, on a flat land where its edges
# meet the bore, so the light shows through 2.0 to 2.5 of PLA up the front of the neck.
# Two lips over its back edges hold it; it slides in from either end. From the base,
# J7 feeds the strip's start at one end of the ring and the other end is wired to the
# stem strip's foot (LED_LINK). Stage 18: both ends are at the back, either side of the
# ports; LED_LINK_END says which end the link leaves from.
LED_STEM_LIP = (0.8, 0.8)         # [decision, 0.6-1.2] each lip: over the strip's back edge,
                                  # and thick (two lines); the opening between them is 3.8
LED_STEM_SIDE = 0.8               # [decision, 0.8-1.2] the slot's side walls
LED_LINK = "3 wires (5 V, GND, data), base strip's end to the stem strip's foot"  # [decision]
LED_LINK_Z = 18.0                 # [decision] the link's run under the plate: above the board's
                                  # parts (15.1), clear of the keys' housings and wires
LED_LINK_D = 2.2                  # [decision] the link as a round bundle (bundle_d(3), 2.19)
LED_LINK_END = "left"             # [decision, stage 18] the ring's end the link leaves from: the
                                  # barrel jack's side (-x), so it runs in past J12 between key 3's
                                  # and key 2's stabilisers; J7, left of centre, feeds the right end

# --- the PCB RevA ------------------------------------------------------------
PCB_R = 40.0                      # [KiCad] Edge.Cuts arc, centre (141.2, 93.0)
PCB_FLAT = 35.2                   # [KiCad] flat 38 wide at y +35.2 from centre
PCB_T = 1.51                      # [STEP] the RevA STEP: the board body is 1.51 (was a 1.6
                                  # guess); its parts stand on 1.595 (the mask and paste)
PCB_OFFSET_Y = -8.0               # [Fusion] board centre 8 off the axis, flat towards +y,
                                  # so USB-C and the barrel jack reach the -y wall
# Board frame (mm from its centre, +y to the flat). [KiCad] footprint origins.
PCB_HOLES = {"H1": (-31.8, 15.8), "H2": (32.3, 15.5), "H3": (-30.25, -19.2), "H4": (13.05, -29.5)}
PCB_HOLE_D = 3.2                  # [KiCad] MountingHole_3.2mm_M3
# The board as Plynth shows it (ref_pcb_look, scb-xoma): the glTF meshes every face to
# 0.1% of its size, so the real board took 38 MB of the 79 MB model (a 0603 resistor
# 11k triangles, each electrolytic 110k, the board's 1,100 vias 313k). Drawn simpler, 5 MB.
PCB_LOOK_HOLE_MIN = 0.5           # [decision, scb-xoma] holes this wide or more stay open
                                  # (pins 0.8-1.0, mounting 3.2); the vias (0.3) are filled
PCB_LOOK_BOX_VOL = 40.0           # [decision, scb-xoma] a part with a smaller box (mm3: the
                                  # 0603s, SOTs, small ICs) is drawn as its box, above the board
PCB_LOOK_BOX_FACES = 500          # [decision, scb-xoma] so is a part drawn in more faces (J1,
                                  # U5, S1, S2, J10); the electrolytics are plain cylinders
# The board's parts are pcb_reva.json (scb-1k8, 9 Dec 2026), written by pcb_step.py from
# the RevA STEP: every part's body where it really is, as a box (the electrolytics a
# cylinder on their base). Until then they were PCB_PARTS here, boxes centred on each
# footprint's origin, not its body (J12 was 6.8 off), and three electrolytics, J11, J13 and
# the inductors were missing.
PCB_UNDER_MAX = 2.42              # [STEP] J10's pins reach 2.415 below the board (was 2.4, Fusion)
# Where they are (stage 6): each connector's through-hole pads, as the box of
# their centres and the largest pad's half-size, board frame. [KiCad] RevA,
# Production files 11Oct25 (U7 and U8's thermal vias left out: nothing pokes out)
PCB_PIN_FIELDS = {                # name: (x0, y0, x1, y1, r)
    "J1": (0.97, -37.13, 9.63, -32.93, 1.15),
    "J2": (-5.45, -19.78, -2.95, -19.78, 1.00),
    "J3": (-13.25, 5.72, -10.75, 5.72, 1.00),
    "J4": (-4.65, 5.72, -2.15, 5.72, 1.00),
    "J5": (3.95, 5.72, 6.45, 5.72, 1.00),
    "J6": (12.55, 5.72, 15.05, 5.72, 1.00),
    "J7": (-10.20, -2.50, -5.20, -2.50, 0.97),
    "J8": (0.55, -1.85, 8.55, -1.85, 0.88),
    "J9": (14.25, -3.70, 16.75, -3.70, 1.00),
    "J10": (-9.34, 13.80, 8.44, 16.34, 1.00),
    "J11": (-11.20, -22.02, -11.20, -19.47, 0.85),
    "J12": (-8.91, -32.25, -4.21, -26.25, 1.75),
    "J13": (6.28, -25.00, 8.81, -25.00, 0.85),
}
LID_RELIEF_MARGIN = 1.0           # [decision, 0.5-1.5] the lid's relief past each pin field
BOSS_H = 3.35                     # [decision, Adam 2026-12-07: rocker option R1, 3.3-4]
                                  # was 4.0 (and 5 before that, lowered so the barrel jack
                                  # clears the switch plate). With LID_FLOOR the board is
                                  # 1.15 lower, so the rocker fits under key 2 (ROCKER_X)
LID_RELIEF = 0.6                  # [decision, 0.5-0.8] the lid's floor recessed under the
                                  # board, so the pins clear it by PIN_CLEAR
BOSS_D = 7.0                      # [decision, 6-8]
# The board's fixing (stage 21, scb-aeh; Adam, 9 Dec: "if the whole thing could just fit together
# without fixtures that would be much better"): no screws or inserts. A printed peg on each boss
# goes up through the board's hole (H1 to H4), a light push fit, so the board cannot shift; four
# hooks on the lid, the one hook (HOOK_*), click over its edge and hold it down on the bosses by
# HOOK_PRELOAD, so it cannot rattle. Nothing above the board could press it instead: the base
# reaches over its edge only at two corbels and the band's shelf, and pressing from the base
# would set the lid's seat on its foot by the board's thickness and the bosses' print (0.1 to
# 0.2 either way). With the lid off, push each hook out with a thumbnail and lift the board off.
PEG_D = 3.15                      # [decision, Adam 10 Dec 2026, scb-4cr, scb-d0x; 3.10-3.20] each peg
                                  # across, in the board's 3.2 hole: a light push fit. Test prints 10:
                                  # D held RevA on all four pegs at 3.10 ("very precisely", but "the top
                                  # two pegs are a little looser than I'd like"); E's 3.20 held it on
                                  # two pegs "quite firmly", and on four could be "too sticky". Adam:
                                  # "go with 3.15 and just call it": no reprint
PEG_LADDER = (3.00, 3.05, 3.10, 3.15, 3.20)  # [decision] Test prints 10, E: one bar a peg size, its
                                  # two pegs as H1 and H2, 64.1 apart, so the board's own holes try them
PEG_TIP = 1.0                     # [decision] the peg over the board's top
PEG_CHAMFER = 0.4                 # [decision] its tip's 45 degree chamfer, to find the hole
PEG_FILLET = 0.4                  # [decision] its root's round, in a groove let into the boss's
                                  # top, so the board still sits flat on the boss
BOARD_HOOKS = (("arc", 36.0, -1), ("arc", 144.0, 1), ("flat", -13.0, 1), ("flat", 13.0, -1))
                                  # [decision] each hook's middle on the board's edge: on its
                                  # round edge by board-frame degrees (0 = +x, the flat at 90), or
                                  # on the flat by x; and which way its arm runs from its root to
                                  # its tip (+1 anticlockwise, or +x). The round edge has room for
                                  # an arm under the LED band's shelf only in front of H1 and H2;
                                  # the flat's middle is the module's antenna, which overhangs it
BOARD_HOOK_TOP = 9.6              # [decision] each arm's top over the bed: over its hook's lead-in
LID_FLOOR = 2.0                   # [decision, Adam 2026-12-07: rocker option R1, 2-3] was 2.5
PIN_CLEAR = 1.5                   # [decision, 1.2-2] the board's pins to the lid

# --- the one snap hook (stage 21, scb-fa4) -------------------------------------
# Test prints 9: neither lid's hook clicked (Adam: "too stiff or its hook doesn't reach the
# catch"). Each was the stem's 0.6 hook, 2.0 wide, 1.2 back from an 8.4 arm's tip. It
# overlapped its catch 0.5 with the arm straight, 0.4 home and 0.1 after the lid's 0.2 of
# float and 0.1 of print error (the guide needs 0.3), on 1.5 lines that print round. The
# catch bore on the hook's near end, 6.2 from the root, not its middle: there the base's arm
# was 26.6 N/mm at 2.81% strain, where the check had said 1.53%. And its 45 degree back face
# lay on a 45 degree catch with the arm still bent, so it never sprang free, where joint 2's
# square hook drops 0.4 into its groove. This is the one hook the head's lid, the base's lid,
# the key plate and the board share: an arm along the edge it holds, bending along its print
# layers, the hook at its tip, its catch the other part's edge or a block on it. With the arm
# straight it overlaps its catch 0.7; home 0.6; after HOOK_FLOAT and 0.1 of print error, 0.3.
HOOK_PROUD = 0.8                  # [decision, the guide's detent: 2 lines] out of the arm's face
HOOK_TIP = 0.4                    # [decision] its flat tip, along the push: two layers
HOOK_LEAD = 30.0                  # [decision, the guide's ramp] the lead-in, degrees from the push:
                                  # the catch rides up it, about 1.06 x the arm's force to push on
HOOK_BACK = 45.0                  # [decision] the back face, degrees from the push: as steep as
                                  # prints, for in the lids and the board it is an underside as the
                                  # part prints. It pulls the part home with the preload, and lets
                                  # go to a firm pull or a coin (1.86 x the arm's force). The plate's
                                  # is square (PLATE_HOOK_BACK): there it faces up as the plate prints
HOOK_W = 3.0                      # [decision] the hook along the arm, flush with its tip
HOOK_ARM = 12.0                   # [decision] the arm's free length, root to tip: the hook's near
                                  # end, where its catch bears going in, 9.0 from the root
HOOK_T = 1.2                      # [decision, as SNAP_T] the arm's thickness, three lines
HOOK_FIT = 0.1                    # [decision, was LID_SNAP_FIT] the arm's face inside its catch's
HOOK_PRELOAD = 0.1                # [decision, was LID_SNAP_PRELOAD] the arm still bent this far home,
                                  # so the back face pulls the part onto its seat: no rattle
HOOK_ROOM = 1.3                   # [decision] the gap behind an arm: the 0.8 it bends going in (the
                                  # catch 0.1 tight) and the guide's 0.5 still open
HOOK_POST = 3.0                   # [decision, was LID_SNAP_POST] the post an arm stands from, along
HOOK_FLOAT = 0.2                  # [decision] the most a part with hooks may shift towards one (FIT)
HOOK_CATCH_W = 5.0                # [decision] a catch along the arm: 1.0 past each end of its hook
HOOK_HELD = 0.3                   # [the guide] the overlap left after the float, 0.1 of print error
                                  # and the preload
# Test prints 10 tests each lid's snaps whole, as the guide asks: Test prints 9's lone hooks had
# nothing holding them square, and slid off (scb-fa4)
TEST_BOARD_MARGIN = 4.0           # [decision] Test prints 10, D: the lid's floor kept this far past
                                  # the board's edge, round its hooks' slots (2.6 past it)
LABEL_STROKE = 0.14               # [decision, scb-l1n2] an engraved label's stroke, of its size:
                                  # 0.49 at the smallest (3.5), about Arial Bold's
LABEL_SCALE = 0.85                # [decision, scb-l1n2] Relief SingleLine's size, of the label's, so
                                  # that with its stroke it stands as tall as Arial Bold did
LABEL_COVER = 0.001               # [decision, scb-l9ys] mm3 of plastic a label may leave over its
                                  # letters, the kernel's noise: every label measured 0.000000
TEST_RIM = 11.0                   # [decision] the base's lid test: its floor kept whole this far in
                                  # from the base's outside, past each arm's slot and post
TEST_WEB = 0.6                    # [decision] its floor inside that: three layers, so the rim stays
                                  # round, as the lid's whole floor keeps it
TEST_LID_THIN = 1.8               # [decision] the head's lid test: taken off its inside face, 21 or
                                  # more from the arms' posts, leaving 1.2 of lid
# --- which way round: an arrow on both parts of every push fit (stage 23, scb-6cl) ---------
# Adam, 10 Dec 2026: a block arrow on both parts, pointing the same way and lined up when the
# joint is home, where it won't be seen once assembled ("a block arrow pointing upwards at 12
# o'clock"; for the stem's joints "an arrow where the slot is", "seeing where the key is will
# be good"). Each is cut into its face (arrows(), model.py)
ARROW_DEEP = 0.6                  # [decision] three layers on a top face; on an upright face its
                                  # ceilings are 0.6 bridges, or 45 degrees where it points up
ARROW_DEEP_THIN = 0.4             # [decision] into the 1.5 switch plate, and into a key 1.0 proud
# --- the lid's fixing: snaps (stage 19, scb-yx3) ---------------------------------
# Adam, 9 Dec: "some version of that push fit ... rather than magnets and screws ... if the
# whole thing could just fit together without fixtures that would be much better." Until
# stage 19 three pairs of 6 x 3 magnets held the lid (scb-8mc), the base's dropped in at a
# pause in its print (scb-q21). Now four snaps with the one hook (HOOK_*; stage 19 had the
# stem's arm and 0.6 hook, which did not click on Test prints 9, scb-fa4). Each arm is a piece
# of the lid's lip, running along it from a post at its root and bending in along its print
# layers; its hook clicks over a catch on the base's wall at its foot: a block from the base's
# foot, its face straight up BASE_CATCH[2], then 45 degrees back into the wall. The preload
# pulls the lid up onto the base's foot, so it does not rattle. A firm pull, or a coin in the
# notch at the back, takes it off.
# Not 17c's 45 degree underside: under it the arm rises 12.6 and its hook would sit at z 12 to
# 14, in the LED band (whose shelf leans in from the wall from z 5.1). So each arm stands on
# the bed through a slot in the lid's floor, free along its underside as the head's arm is over
# its slit, and the whole snap is under z 5. The base's wall leans in at the foot (about 35
# degrees along x), so the catch's face is straight up where the hook works.
# The catches are the lid's key, as the magnets' bosses were: uneven round the rim, each fits
# the lip's gap at its arm and lands on the lip anywhere else; and two arms run each way round,
# each catch FIT from its gap's end, so the lid cannot turn in its place either.
BASE_SNAP_ANGLES = (30.0, 98.0, 210.0, 326.0)  # [decision] each hook's middle, polar degrees (0 = +x,
                                  # 90 = the front): between the feet, clear of the corbels (-10, 80,
                                  # 170) and of the board at the back; uneven, so the lid goes on one
                                  # way round only. Stage 21: 98, was 101, so the longer arm's slot
                                  # keeps 1.0 from the foot's recess at 120
BASE_SNAP_TURN = (1, -1, 1, -1)   # [decision] which way each arm runs from its root to its tip: +1
                                  # anticlockwise seen from above. Both ways, so the lid cannot turn
BASE_SNAP_TOP = 5.2               # [decision, 5.1-5.3] each arm's top over the bed: under the board
                                  # (5.35), and 1.1 under the LED band's shelf where the arm stands
                                  # (it leans in from z 5.1 at the wall's face). Stage 21: was 4.9
BASE_CATCH = (HOOK_CATCH_W, 1.1, 0.6)  # [decision] each catch: wide along the wall; its face this far
                                  # inside the wall's face at the hook's top, so the hook's tip clears
                                  # the wall over the catch by 0.4 with the arm straight; its face
                                  # straight up from the base's foot (stage 21: 0.6, was 0.8, so the
                                  # taller hook stays under the shelf), before its 45 degree top
BASE_SNAP_OUT = 0.8               # [decision, 0.5 or more: the guide's gap with both walls straight up]
                                  # the slot in the lid's floor outside each arm, so the arm does not
                                  # print onto the floor (it bends in, never out)
BASE_PRY = (12.0, 1.5, 270.0)     # [decision] the pry notch in the lid's rim, under the base's foot:
                                  # wide, deep, polar degrees (the back, under the ports, between two
                                  # feet). A coin in it levers the lid off

# --- feet (scb-wza) ----------------------------------------------------------------
FOOT = (10.0, 3.1)                # [listing] Happy Bananas clear domed self-adhesive bumpers (Amazon
                                  # B094ZTVRWL, 24 a pack, ordered 9 Dec 2026): "base adhesive section
                                  # diameter 10 mm; depth 3.1 mm", across at the base and tall, domed
FOOT_RECESS = 0.6                 # [decision, 0.4-0.8] each sits in a recess in the lid's underside
FOOT_ANGLES = (0.0, 60.0, 120.0, 180.0, 240.0, 300.0)  # [decision] six round the rim
FOOT_RIM = 1.2                    # [decision] the recess's edge inside the lid's rim

# --- standing stability without ballast (scb-65z) ---
PLA_DENSITY = 1.24                # [standard] g/cm3
PRINT_MESH = (0.01, 0.03)         # [decision, stage 20, scb-7hy] a print file's mesh: linear deflection
                                  # (mm, absolute) and angular (rad). build123d asks OCCT for a relative
                                  # deflection, and at 0.1 rad the base's lofted walls came out up to 0.23
                                  # inside the solid (0.22 at z 13); at 0.03 the worst is 0.029, for 4.7
                                  # times the triangles (the base 57,000)
TEST_BAND_MESH = (0.005, 0.02)    # [decision] B2's closed port patch changes the mesh on the long
                                  # ring. At PRINT_MESH the quarter-height error reached 0.086 mm.
PRINT_TRUE = 0.05                 # [decision, stage 20, scb-7hy] the most a print file's mesh may be off its solid
PRINT_SOLID = 0.66                # [estimate, sliced 22 Dec 2026] share of a printed part that is
                                  # plastic: Bambu Studio's CLI, 0.20 Standard (2 walls, 15% infill),
                                  # gave 222 g for parts whose solid PLA is 338 g
# [measured] QR204 spare with nearly full roll, 115 g on 13 Dec 2026 (scb-8uv). The A4L's is not
# needed: the tip check passes from 60 to 300 g.
PRINTER_MASS = 130.0              # [decision] g, provisional for A4L until weighed
BOARD_MASS = 25.0                 # [estimate] g, RevA with its parts: about 14 of FR4 (80 across with
                                  # a flat, 1.51 thick), the rest copper and parts
KEY_MASS = 6.0                    # [estimate] g, a switch and its stabilisers, each of four keys; no
                                  # published figure found. The tip check passes from 0 to 100

# --- ballast (stage 18, scb-apk; stage 19, scb-qog) -------------------------------------
# Pockets on the lid's top face, open upwards as the lid prints (underside down), filled level
# with their rims. Under the board and round it, inside the lid's lip, clear of the pins, the
# bosses, the base's corbels, the snaps, the feet's recesses, and the ESP32's antenna (metal
# near it detunes it). Leave the pockets empty. Keep the optional load cases
# for structural checks on the snaps and joints.
BALLAST_FILLS = {"steel balls in epoxy": 4.7,  # [estimate] 1.5 mm carbon steel balls (7.85) about
                                               # 0.6 packed, epoxy (1.15) in the rest
                 "tungsten putty": 10.0}       # [estimate] the sellers give no density
BALLAST_WALL = 1.2                # [decision, 1.2-1.6] a pocket's raised wall (three lines)
BALLAST_FLOOR = 0.6               # [decision, three layers] the pocket's floor over the bed, and over a
                                  # foot's recess
BALLAST_BOARD_CLEAR = 1.0         # [decision, scb-qog: the putty may conduct] the pockets' rim and the
                                  # filler under the board (0.5 until stage 19)
ANTENNA_KEEPOUT = 15.0            # [the maker's guidelines] no filler within this of the
                                  # ESP32-S3-MINI-1's antenna end in plan: ESP32-S3 Hardware Design
                                  # Guidelines, master of 14 Dec 2026, p. 29, "at least 15 mm ... in
                                  # all directions" inside the housing
ANTENNA_L = 6.5                   # [decision] the antenna, at U5's +y end: the maker's 5.05 (module
                                  # datasheet v1.5, Figure 10-1) and 1.45 spare, which the printed
                                  # lid's pockets were made with

# --- cable and strip up the stem --------------------------------------------
# J8 (PH 5-pin) + J9 (XH 2-pin) go to the printer; J7 (XH 3-pin) to the LEDs
# (firmware: strip data GPIO14, strip eFuse GPIO10). A PH-5 housing is
# 11.8 x 4.5 (PH5_HOUSING, from JST's datasheet since stage 18); the bore lets it through.
# Stage 3 (Adam: the 30 mm stem "changes the whole look"): the neck is the
# original's 18.6, with a round bore. What passes: the printer's data (J8, PH
# 5-pin) and power (J9, XH 2-pin) leads, each with its PCB-end housing on, one
# at a time, biggest first, beside the LED strip lying flat on the bore's wall.
# J7's lead never passes: it feeds the strip's start in the base. check
# bore_passes() holds this. A slot-shaped bore was tried on paper and lost:
# inside a round 18.6 neck a slot 13 x 5.5 leaves less room for the wires
# beside a connector than a round 14.6 bore, which passes the PH-5 on its
# diagonal (12.8) with 0.9 to spare.
CABLE_BORE = 14.6                 # [decision, 14.2-15] neck bore (round) and the deck's hole
NECK_WALL = 2.0                   # [decision, 1.6-2.4] five 0.42 lines; the neck is a
                                  # 104 mm2 PLA tube carrying the head
PH5_HOUSING = (11.8, 4.5)         # [JST's PH datasheet: PHR-5, B 11.8, 4.5 deep] J8's housing, w x d (stage 18; was a 12.0 guess)
XH2_HOUSING = (7.3, 5.7)          # [JST's XH datasheet: XHP-2, B 7.3, 5.7 deep] J9's housing, w x d (stage 18; was 7.4 x 5.75)
XH_MATED_H = 9.8                  # [JST's XH datasheet: "assembled board height of 9.8 mm"] a mated XH plug's top over the board
PH_MATED_H = 8.0                  # [JST's PH datasheet: "a mounting height of 8 mm", top entry] J8's plug's top over the board
CONNECTOR_CLEAR = 0.3             # [decision] round a housing as it is pulled through
WIRE_OD = 1.1                     # [guess] a 26 AWG lead's insulation
STEM_D = CABLE_BORE + 2 * NECK_WALL  # DERIVED 18.6 = the original's (UC_NECK_R 9.3)
STEM_TOP_Z = 129.6                # [Fusion] neck reaches z 129.6
STEM_KEY_W = 4.0                  # [decision, 3-5] key, so neither joint twists the strip
STEM_FLARE_H = 10.0               # [decision, Adam 9 Dec: "a lot less height", 8-14] the foot's
                                  # flare, from the pole's r 24.6 at the caps' top to the neck's
                                  # 9.3: the original's curve squeezed to this height (was 31.1,
                                  # as the original), so the stem is slim for longer
NECK_R = STEM_D / 2               # ours, r 15
NECK_OFFSET = NECK_R - UC_NECK_R  # DERIVED 5.7: the original's flares, moved out
SPIGOT_R = 10.8                   # [decision, 10.5-11.5] spigot at each stem joint (stage 3:
                                  # was 13, wider than the slim stem's top): bore 7.3
                                  # inside, 1.5 wall behind each snap arm's slit
SNAP_ANGLES = (90.0, 270.0)       # [decision] the arms front and back, across the head's
                                  # lean, so their 45 degree undersides stay at 44 when the
                                  # top spigot leans 10 (at 0 and 180 they would be 35)
KEY_ANGLE = 0.0                   # [decision] the key, between the arms
SLEEVE_WALL = 3.0                 # [decision, 2.5-4] the socket round a spigot
SOCKET_RIM = 2.0                  # [decision, stage 22, scb-21j: two lines and a bit] the head socket's
                                  # 45 degree roof came out through the sleeve's flat top in a knife
                                  # edge (0.60 at its thinnest over 0.8 of it); a step this thick (stage 25e: 1.0 left a 0.54 sliver
                                  # between the step and the groove's ear once the sleeve stood 0.6 over; 2.0 leaves none, the
                                  # ring 1.1 thick at its lip)
                                  # instead (socket_rim)
SLEEVE_BOT_MIN = 1.0              # sleeve bottom above the tallest connector near it
# Moulded snaps (the guide's pattern): two curved arms in each spigot's wall,
# bending sideways along their print layers, a hook at the free end.
# scb-sjo (9 Dec 2026): each arm's underside rises at 45 degrees from its
# root, so it grows from the layer below. Until then 9.6 of a 14 mm arm hung
# flat over its slit, held at the root alone, which needs support in the slit.
# A 45 degree underside rises as far as the arm is long, so the arm is shorter
# and thinner (strain stays under SNAP_STRAIN_MAX) and the spigot longer.
SNAP_ARC = 8.4                    # [decision, 8-10] the arm's free length along its arc
                                  # (was 14); 1.79% strain at SNAP_T 1.2
SNAP_T = 1.2                      # [decision, 1.2-1.6] arm thickness, three lines (was 1.6:
                                  # Adam, 9 Dec, the arms "look quite thick")
SNAP_H = 3.2                      # [decision, 3-5] the arm's height at its tip, 0.4 under
                                  # the hook (was 4.0)
SNAP_HOOK = 0.6                   # [decision, the sofa's] hook proud of the spigot
STEM_HOOK_W = 2.0                 # [decision] the hook along its arm, flush with its tip (stage
                                  # 21: its middle was 1.2 back, which put its near end 6.2 out
                                  # and the arm at 2.00% strain)
STEM_RELEASE = (45.0, 35.0)       # [decision] each stem joint's hooks' release face, degrees from
                                  # the push: joint 1 (the plate's spigot in the stem's foot) and
                                  # joint 2 (the stem's top in the head). Stage 21 (scb-z2i; Adam, 9
                                  # Dec: "I assumed that all joints were reversible"): until then
                                  # square, so a joint never came apart. Joint 2's spigot leans 10
                                  # degrees as the stem prints, so 35 keeps both hooks' faces 45 or
                                  # more off the bed. Each groove's floor is the matching cone, 0.1
                                  # under the face
SNAP_SLIT = 1.0                   # [the guide] the gap under an arm (an overhang side)
SNAP_BACK = 0.8                   # [decision, 0.7-1.0] the gap behind an arm, more than it
                                  # bends going in (SNAP_HOOK + 0.1); was 0.6
SNAP_END = 1.0                    # [the guide] the gap at an arm's tip
SNAP_FLOOR = 0.6                  # [decision] spigot under the slit at the arm's root
STEM_SPIGOT_L = SNAP_FLOOR + SNAP_SLIT + SNAP_ARC + SNAP_H  # DERIVED 13.2: push-in length
                                  # at each end, the least that holds a 45 degree arm (was 10)

# --- the head and printer ----------------------------------------------------
PRN_BODY = (82.0, 58.0, 45.0)     # [the drawing] W x L x H (manual's spec table)
PRN_OPENING = (77.3, 53.3)        # [the drawing] installation port, rev 20180523
PRN_DEPTH = 43.0                  # [the drawing] insert depth
PAPER_W = 57.5                    # [the drawing] +-0.5
ROLL_D = 30.0                     # [the drawing] max
HEAD_BOX = (107.6, 64.0, 83.0)    # [decision, scb-o7h4] W x D x H. Until then 107.6 x 73.8 x 88.8,
                                  # Urban Circles' head's bounding box as it leans in the 3MF
                                  # (HEAD_ORIGINAL is it levelled). Its front is +y. Depth: 62 still passes every
                                  # check, but the rocker's pod then stands 0.8 out past the back;
                                  # at 61 the printer's leads meet the lid. Height: at 82 the
                                  # bezel's top edge is level with the front's flat's
HEAD_R = 12.0                     # [decision, scb-o7h4] its rounds (was 14; the original has about 10 at
                                  # the front, 18 at the back). Under 12.8 the lid's opening is
                                  # wider than the brackets, so they slide straight out at the back
HEAD_PRN_Z = 44.4                 # [decision, scb-o7h4] the printer's middle over the floor's outside: its
                                  # underside 17.7, over the socket and the strip's band (LED_UNDER_Z)
HEAD_PRN_UP = HEAD_PRN_Z - HEAD_BOX[2] / 2    # DERIVED 2.9: ...and over the head's middle (was 0)
HEAD_ORIGINAL = (107.5, 65.2, 83.6)   # [3MF, levelled by stage 13] the original head, W x D x H

# --- the CSN-A4L as it really mounts (stage 17, scb-c8g) ----------------------------
# Until stage 17 the printer was latched by guessed spring clips on a 2.0 panel. Adam, 9 Dec
# 2026: it is panel mount, two screws, "in the middle of each side attached into a plastic
# bracket which presses it against the front".
# Correction (Adam, 9 Dec 15:40, scb-j95): every printer in his photos is a GOOJPRT QR204
# spare, not a CSN-A4L, and the head is designed round the CSN-A4L. So it goes by the A4L's own
# manual (csna4l.pdf, manualslib 3035820): its outline drawing (p6, rev 20180523, third angle:
# front, right side, and the bottom under the front) and its back-face photo (p7, the pins
# named). A photo of the QR204 is used only where the A4L's drawing shows the same thing.
# Tags: [the drawing] dimensioned on it; [estimate, the drawing] scaled off it (its side view
# 14.7 px a mm); [estimate, A4L manual photo] scaled off p7's back face; [estimate, QR204 photo,
# unconfirmed for A4L] scaled off Adam's photos (beads refs/printer-mount/2026-12-09) of a thing
# the A4L's drawing also shows; [guess]. scb-j95's MEASURE bead holds them for the A4Ls.
# White TTL + USB unit, 17 Dec 2026 (scb-cgq). Photos confirm the paper exit at the top,
# feed button upper right from the front. From behind the label is upside down, power
# upper right, data upper left above USB. Socket centres and screw dimensions remain estimates.
# The head frame: x to the right seen from BEHIND, so the button is at -x.
#
# Each side: a groove runs front to back down the middle of the side, and in it a clear wedge
# bracket, whose wide end presses the panel's back face, clamping the panel against the bezel.
# The A4L's drawing shows the wedge (its side view: wide at the bezel, a U in its wide end, a
# channel on from its narrow end to the back face at mid height), and its p7 photo a round
# notch at each side's middle at the back. The screw is not drawn: the QR204's (Adam, scb-jkf)
# is an M3 along the printer's axis, its head in that notch, turned from straight behind,
# the bracket threaded on it [estimate, QR204 photo, unconfirmed for A4L]. With the screw out
# the bracket slides off the back along its groove. It stands out to the bezel's own edge, so
# the printer goes through its port bare, and the brackets go on from behind, by hand, through
# the head's open back (stage 17c, scb-2aw).
PRN_FEED_COLOUR = (0.73, 0.62, 0.38, 1)  # [estimate, white A4L photo] warm translucent button
PRN_BEZEL_R = 3.0                 # [estimate, QR204 photo, unconfirmed for A4L] the bezel's corners, seen from the front
PRN_BEZEL_EDGE = 0.8              # [estimate, QR204 photo, unconfirmed for A4L] its front edge, rounded
PRN_TEAR = (66.0, 2.5)            # [estimate, QR204 photo, unconfirmed for A4L] the tear bar: wide, and its middle below the
                                  # bezel's top edge; the paper comes out of the slot under it
PRN_BUTTON = (5.0, 34.0, 23.5)    # [estimate, QR204 photo, unconfirmed for A4L] the feed button: across, out from the middle
                                  # (at -x, the right seen from the front), up from the middle
PRN_DOOR_NOTCH = (24.0, 14.0)     # [estimate, the drawing] the door's finger notch: wide, tall, at
                                  # the door's bottom middle (the drawing's top: it is upside down)
PRN_SEAM_L = 33.6                 # [estimate, QR204 photo, unconfirmed for A4L] the back cover's front edge behind the bezel's
                                  # back face (the drawing scales 34.1)
PRN_GROOVE = (7.6, 6.9)           # [estimate, A4L arrival photo] each side's groove: wide, deep (round-bottomed),
                                  # at mid height. The depth is the back face's notch in the
                                  # square-on photo, 14.45 px a mm, +-0.7 (QR204 photo had 3.8);
                                  # its width there, 6.6 inside the lips to 8.8, matches 7.6
PRN_SCREW_IN = 2.0                # [guess] the screw's axis in from the body's side face
PRN_SCREW = (2.0, 3.8, 1.5)       # [estimate, A4L arrival photo] shaft, head across, tall: a
                                  # Phillips pan head 3.8 +-0.5 across in photos 2 and 3, so
                                  # about an M2 (the QR204's was M3); shaft and height follow
PRN_SCREW_TIP = 4.0               # [guess] how far the screw's tip goes past the wedge's narrow end
PRN_SCREW_HEAD_Y = 13.0           # [estimate, A4L arrival photo] the head's back face in front of
                                  # the printer's back face with the panel on: the head shows
                                  # just behind the wedge's narrow end, mid-groove, not down at
                                  # the back face (none shows in the notch square-on). Camera pose
                                  # fitted to the body in photos 2 and 3: 25 +-3 behind the bezel
PRN_BRACKET = (2.3, 29.4, 8.0, 22.8)   # [estimate, the drawing; narrow end measured] the wedge: thick (out of the side to
                                  # the bezel's edge, the bottom view), tall at its wide end (the
                                  # panel's), tall at its narrow end, long (the side view). Stage 17
                                  # had the QR204 photo's 30.5, 10.0 and 25.5 (scb-j95: the drawing
                                  # is the A4L's own). The narrow end is 8, measured by the owner on
                                  # 30 Dec 2026 (the drawing read 11); the delivered unit's photos agree on the
                                  # rest: 29 and 22 to 25 (+-2); 1.8 to 2.8 thick and 28 to 31 tall pass
PRN_BRACKET_U = (11.9, 9.8)       # [estimate, the drawing] the U cut into its wide end: tall, deep
PRN_BRACKET_BLOCK = (7.0, 3.5, 13.0)  # [estimate, QR204 photo, unconfirmed for A4L] the clear block at its narrow end, round the
                                  # screw, in the groove: tall, into the groove, long
PRN_BOSS = (12.0, 9.9)            # [estimate, the drawing] the side's solid front, inside the bracket's
                                  # U, where the groove stops: tall, long from the bezel
PRN_PANEL_RANGE = (0.0, 3.7)      # [measured, the owner, 30 Dec 2026] the panel the brackets take, bezel's
                                  # back to the wedge's wide end: the wedges close to the front lip and open
                                  # to about 3.7, so HEAD_WALL (3 mm) fits with 0.7 to spare
# The back face, from the A4L manual's own back photo (p7, "5. PIN Defined Of Interfaces";
# scb-j95: stage 17's plugs came from the QR204): its power socket at the bottom left, its
# serial socket at the bottom right and the mini USB over it, as the page shows it. Turned 180
# degrees, as the printer sits (above), that is the QR204's layout: data top left, mini USB
# under it, power top right, seen from behind. Scaled at 5.08 px a mm across (77.4 wide) and
# 4.91 up (53.4 tall); the photo is near square on, so each is good to about 2. (middle x,
# middle z from the body's middle, wide, tall); the sockets are flush with the face, each lead's
# plug gets the PRN_PLUG_OUT routing volume. The manual gives no dimensions for their positions.
# Geometry only. The delivered label and manual differ. See docs/a4l-commissioning.md.
PRN_POWER = (32.0, 16.0, 6.6, 11.9)    # [estimate, A4L manual photo] upright housing, upper right, J9
PRN_SERIAL = (-22.9, 12.4, 14.9, 5.8)  # [estimate, A4L manual photo] upper left, J8. Socket housing
                                  # 12.6 x 4.7 in the photo, plug envelope 14.9 x 5.8.
PRN_USB = (-22.8, 2.3, 8.9, 5.1)  # [estimate, A4L manual photo] mini USB, under the serial socket, not
                                  # used (stage 17: -20.5, 0.0, 7.7 x 4.0)
# From the back face, plugs seated, before bending the wires. Adam reports 3 minimum,
# 4 better, 5 preferred. Keep the larger routing volume for both leads until the plug
# projections are measured individually. The boxes include straight wire clearance.
PRN_BEND_SPACE = 5.0              # [decision] preferred minimum for the delivered unit
PRN_PLUG_OUT = 9.0                # [decision] routing allowance, including the seated plug
LEAD_SLACK = 45.0                 # [decision, 40-60] each lead, past where it plugs in, so the printer
                                  # is plugged in outside the port and pushed in with the leads behind

# --- the head as parts (stage 17c, scb-2aw: the body front down, the back a lid) ---
# Adam, 9 Dec: "the original printed face down as in with the hole at the bottom and then walls
# and then the back with tree supports ... why not kill two birds with one stone and have the
# back come off so that it can print on its front and print the back as a lid which means we
# then don't need screw holes." Then: "if the whole thing could just fit together without
# fixtures that would be much better." Two printed parts and the printer, no screws in the lid:
#   the head body: the front with the printer's port, the floor with the stem's socket, the
#     top and the sides, and the back's rounds, its back open where the rounds meet the back
#     face's flat (the seam); printed FRONT DOWN, the port on the bed, every wall rising
#     straight from it, with no supports: inside, the back's rounds close at 45 degrees to the
#     opening; the socket prints on its side; the LED channel is a J pocket open to the back;
#   the head lid: the back face's flat, 84.6 x 60.0 less FIT round, in the opening flush, the
#     rocker in it; printed outside face down; it snaps in, four hooks on the stem's arms
#     clicking behind four ribs in the body (LID_SNAP_*, below).
# The front's edges meet the bed: rounds would start flat over air, so each is a chamfer
# HEAD_BED_CHAMFER from the bed, tangent to the round (stages 13 to 17 had 45 degree
# "teardrops" on the floor's and the top's edges, printed down then).
# The head frame: the stem's axis is x = y = 0, the floor on z = HEAD_Z0; TILT leans
# it all back 10 degrees.
HEAD_FWD = 0.0                    # [decision] centre the head on the stem axis
HEAD_WALL = LED_COVER             # the head's shell, 3.0: LED_COVER of white PLA in front of the
                                  # strip everywhere it runs (the base's LED rule); the channel's
                                  # ribs stand inside it
# Keep the head (port, bracket seats, lid snaps and LED path) sized to the larger
# drawing. The delivered unit's readings are approximate. Check its fit separately.
PRN_DRAWING_WH = (77.4, 53.4)     # [the drawing] body width and height, bottom and side views
PRN_DRAWING_L = 42.6              # [the drawing] depth behind the bezel, side view
PRN_PORT_FIT = 0.2                # [decision, 0.15-0.3] per side over drawing, port 77.8 x 53.8
PRN_BEZEL_T = 2.0                 # [the drawing] 44.6 overall less 42.6
PRN_BODY_WH = (77.0, 53.0)        # [measured] approx, white body behind the lip, brackets excluded
PRN_BODY_L = 41.0                 # [measured] approx, lip to rear face, cables excluded
PRN_DOOR = (74.0, 42.7, 1.5)      # [scaled] the paper door in the bezel: wide, tall, thick. Which
                                  # edge it hinges on is not known: both are checked, so no measure is
                                  # needed (the drawing scales 73.5 x 43.4; 70 x 40 x 1 passes too)
PRN_DOOR_OPEN = 100.0             # [decision] the door is checked open to this, degrees
HEAD_BED_CHAMFER = 35.0           # [decision, 32-45] the front's edges on the bed: a chamfer this far
                                  # from the bed, tangent to the HEAD_R round (it meets it 2.1 up and the
                                  # bed 7.9 in from the box's side). Rounds fail slicecheck there (over
                                  # 0.333 a layer up to 2.1); 45 would show a bigger flat (4.1 x 8.2)
# The seam (scb-2aw: "where it shows least"): where the back's rounds meet the back face's
# flat, |x| = 42.3 and |z - cz| = 30.0, a tangent line, so the lid is the flat itself and the
# rounds stay whole on the body; from the sides and three-quarters nothing of it shows. (The
# other place, where the rounds meet the sides, would run a line round all four sides.)
# Inside, the body's back rounds would be ceilings as it prints, so its inside closes at 45
# degrees from the full inside HEAD_R in (y_out + 11.5) to the opening 3 in (y_out + 3).
# The lid snaps on (Adam, 9 Dec: "some version of that push fit ... rather than magnets and
# screws ... if the whole thing could just fit together without fixtures"; the stem's joints
# passed Test prints 6). Four arms with the one hook (HOOK_*; until stage 21 the stem's arms,
# which did not click on Test prints 9, scb-fa4), SNAP_H at the tip, over a SNAP_SLIT, and the
# strain limit, stand on the lid's inside, two near its top edge
# and two near its bottom, each bending along its print layers as the stem's do, its
# underside rising 45 degrees from its root. Each hook clicks past the lip at the back end of
# a rib that rises from the body's front wall over the printer's top (under its bottom): at
# the hooks' depth, 13 in, the body's wall is 10 out from the lid's edge (the inside widens
# behind the seam), and a lip reaching in from it would need a 45 degree underside to the
# wall through the strip's pocket. The hook's back face and the lip's are 45 degrees (the
# lip's is an overhang as the body prints), so a firm pull, a coin in the pry notch, takes
# the lid off without breaking anything; the ribs' back ends are the lid's stop.
LID_SNAP_X = 34.0                 # [decision, scb-o7h4, was 24] each hook's middle, x from the lid's
                                  # middle: the bottom right arm and its post outside the hairpin's
                                  # guide (x up to 19.7), which it now stands level with; the arm
                                  # runs outwards from its root
LID_RIB = (4.0, 0.5, 1.0)         # [decision] each rib: wide (x), its gap over (under) the printer's
                                  # body, and its gap under the strip pocket's skin; in front of the
                                  # LED rib it joins the wall. 0.5 past each end of its hook (HOOK_W),
                                  # not HOOK_CATCH_W's 1.0: wider, a flat tool from behind no longer
                                  # reaches the strip's pocket beside it
LID_CRUSH = (0.1, 0.5)            # [decision] two crush ribs on each of the lid's side edges: into the
                                  # opening's side past FIT, and round; from 1.0 under the face, unseen
LID_PRY = (12.0, 1.5)             # [decision] the pry notch in the body under the lid's bottom edge,
                                  # its middle: wide, deep; a fingernail or a coin in it levers the lid out
SNAP_E = 3000.0                   # [estimate, printed PLA 2.5-3.5 GPa] MPa, for the snap forces
SNAP_MU = 0.3                     # [estimate, PLA on PLA 0.3-0.4] friction, for the snap forces
SCREWDRIVER = (3.0, 80.0)         # [estimate] a PH0 x 80 for the printer's two side screws, through
                                  # the open back: the size, PH0, from the owner's trial on 30 Dec 2026;
                                  # its shaft the usual PH0 one, not measured
SCREWDRIVER_CHECK = 5.0           # [decision] the shaft the access check clears, all the way in
HAND_FINGER = (16.0, 95.0)        # [guess] a finger with its tip, across, and how far past the back
                                  # opening a hand reaches (finger 75, the knuckles part way in)
HAND_STICK = (7.0, 150.0)         # [guess] a pencil's blunt end, for where the finger is too fat
HAND_TOOL = (3.0, 150.0)          # [guess] a flat spudger's or a fingernail's edge, for beside the lid's
                                  # ribs, where the stick does not fit between a rib and the wall
# Rear rocker (scb-g6k9). Adam fitted the switch in the front-down crop of
# head_local on 13 Dec 2026. Good fit and a clean click without binding.
# Keep the seat, opening and clip relief. The tabs rise behind the printer. The
# centred seat clears the lid catches and leaves the base and stem alone.
# Provisional wire routes assume insulated leads and a mated XH pair.
PRINTER_RISE_AT = ((-5.2, -14.0), (4.9, -14.0))  # [trial, scb-o7h4] data and power, x and y where they turn
                                  # up beside the strip's riser, ahead of the rocker
LEAD_CROSS_Z = (33.0, 35.0)       # [trial] over the floor, where each runs out sideways behind the printer
ROCKER_LANE = (8.9, -11.0)        # [trial] the rocker's leads (J2) go back beside its body from here
ROCKER_RETURN_Z = 39.0            # [trial] the switch's own wires come back over the connector
ROCKER_FLOOR_AT = (0.0, -22.8)    # [decision, scb-g6k9; scb-o7h4: was -25.6] centred under the rear
                                  # round, the pod 1.0 behind the stem's flare
ROCKER_TURNED = False             # long axis across the head
ROCKER_POD = 0.35                 # [approved, scb-g6k9] seat drop below the floor tangent
ROCKER_POD_WALL = 2.2             # [approved, scb-g6k9] extra material around the clip recess
ROCKER_PLUG = (15.0, -21.0, 27.5)  # [trial] left end of mated XH-2, running along x
ROCKER_LEAD_UP = ROCKER_PLUG[2]
LED_BEAM = 60.0                   # [guess, 50-70] a strip LED's light, degrees off the way it faces
LED_RIB = (1.2, 3.8)              # [decision] front rib with a 45 degree gusset, prints front down
LED_SKIN = (3.0, 0.8)             # [decision] F backing inset and thickness, open at the rear
LED_TWIST_L = 25.0                # [guess, 20-35] the length the strip takes to twist 90 degrees.
                                  # Its edges stretch about 1.2% (0.6% at 35). No figure published
                                  # for this strip; the checks pass from 20 to 40
LED_HAIRPIN_R = 8.5               # [decision] the hairpin over to the floor's right run, to the
                                  # strip's middle (7.2 inside)
LED_FLOOR_BEND_R = 5.0            # [decision] the bend down onto the floor, to the strip's middle
LED_GUIDE_T = 1.2                 # [decision, stage 20, scb-dp1] the hairpin guide's outer fin (three
                                  # lines); the inner one runs into the socket's sleeve
LED_GUIDE_BACK = 0.5              # [decision, stage 20] the guide's back face behind the strip's back edge
LED_GUIDE_CLEAR = 0.5             # [decision, stage 20] the guide's 45 degree top from the printer's
                                  # back bottom edge
LED_BEND_MIN = 3.0                # [guess, 2-5] the least inside radius the strip bends flat round.
                                  # No figure published for this strip. led_bend_fail looks at every
                                  # bend (cad_channel.strip_bends); it passes to 3.2, LED_BEND_R's two
WIRE_BEND_MIN = 5.5               # [guess] the leads' least bend radius: 5 x a 26 AWG lead's 1.1
# The power rocker (on J2, in series with the barrel jack's DC), Adam's calipers
# 7 Dec 2026 (~/.claude/parts-stock.md). Stages 5 to 17: it sat on a flat pad on the
# base's back wall, its opening cut square to the pad, and the wall thinned from inside
# round the opening to the panel its clips grip. Wide x tall as mounted.
# STAGE 18 (scb-d5u): it has left the base (it fits nowhere there against the real board);
# its pad, opening and checks went with it, and it now sits under the rear of the head (scb-g6k9). These
# numbers stay for the head. The panel's opening (ROCKER_FIT, ROCKER_PANEL) printed and
# passed on Test prints 3 (9 Dec). ROCKER_X and ROCKER_CLEAR were its place on the base.
# Its two leads run from J2 up the stem's bore (ROCKER_LEADS).
ROCKER_BODY = (13.0, 8.3)         # [measured] the body that goes through the panel
ROCKER_BEZEL = (15.0, 10.5)       # [measured] the bezel that sits on the pad outside
ROCKER_DEPTH = 18.0               # [measured, "about"] behind the panel's back face, pins included
ROCKER_PANEL = 2.0                # [decision, 1-3: the clips take a 1 to 3 mm panel,
                                  # measured] the wall round the opening, thinned to this
ROCKER_FIT = (0.1, 0.3)           # [decision] the opening over the body, wide and tall:
                                  # wide the sofa's MX_HOLE_FIT (printed and fitted, a
                                  # snap part through vertical walls); tall the same plus
                                  # 0.2 for the sag of the opening's bridged top
ROCKER_PAD_MARGIN = 1.5           # [decision, 1-2] the flat pad past the bezel, each side
ROCKER_CLIP_ROOM = 1.5            # [guess, 1-2.5] the thinned panel past the body, each
                                  # side, for the clips that stand out beyond it
ROCKER_BEZEL_T = 3.0              # [guess, 2-4] the bezel and paddle, proud of the pad
ROCKER_X = 40.5                   # [decision, Adam 2026-12-07: rocker option R1, 40.25-41]
                                  # the back left corner facing the printer, beside key 2's switch pins; at x 22
                                  # (stages 4, 5) its body ran into key 2's switch. Stage 5's
                                  # 40 was with the switches at r 35.75: at r 34 the body
                                  # comes 0.38 from key 2's switch pins there, and 0.53 (its
                                  # housing's underside) from x 40.25 on
ROCKER_CLEAR = 0.5                # [decision, 0.3-1.0] least gap from the rocker's body to
                                  # the board, its parts, the keys' switches and stabilisers
                                  # and the plate; also its height over the board
ROCKER_SHADE_MAX = 0.001          # [decision, orchestrator 13 Dec, scb-4zi] at most 0.1% of the LED rays may meet the
                                  # rocker: 18 of 54240 do, floor-edge LEDs shining 60 degrees sideways under the floor
ROCKER_LEADS = 2                  # [KiCad] J2, an XH-2 (B2B-XH-A): two leads up the bore to the head.
                                  # Its housing (XH2_HOUSING) cannot pass the bore beside the strip's
                                  # housing and J8's and J9's seven leads (bore_passes), so the leads go
                                  # up crimped (XH_CRIMP), J2's housing crimped on in the base. In the
                                  # head a second XH-2 housing goes onto their crimped ends and plugs
                                  # onto a 2-pin XH header on short leads soldered to the rocker's tabs
                                  # (stage 17c, scb-2aw), so the rocker unplugs; the plug now
                                  # lies behind the printer (ROCKER_PLUG) and is plugged in before the
                                  # printer goes in
XH_PLUG_L = 14.0                  # [guess] an XH housing plugged onto its header, along the wires
XH_CRIMP = (1.6, 1.4)             # [guess, JST's SXH-001T-P0.6 drawing class] an XH crimp terminal,
                                  # wide x thick: what passes if the leads go up crimped, not bare
# Rounded rear connector openings (scb-cje). All offsets follow the board.
PORT_LAYER = 0.20                 # [decision] X1C Standard, measured from the base foot
USB_CUT = (13.6, 4.05, 2.0, 2.6)  # [decision] width, half-height, 45 degree run, side radius
JACK_CUT = (0.95, 0.7, 0.5)       # [decision] above J12, 45 degree run, side radius
PORT_BRIDGE_INSETS = (0.4, 0.15)  # [decision] outer and inner setbacks at the first bridge mid-layer
PORT_CLEAR = 0.5                  # [decision, 0.4-0.6] round J12's face, and round USB-C's plug
USB_PLUG = (12.4, 6.6, 2.5)       # [guess: USB-C's largest overmold, w x h, corners round] J1's
                                  # face is 4.4 inside the outside, so the plug's overmold goes ~2
                                  # into the opening before its shell seats; the roof clears it

JACK_PLUG = (9.0, 18.0)           # [guess] straight round DC overmould, diameter x axial length
                                  # starting at the estimated socket-face centre and projecting outward

# Per-part filament (one table, drives the viewer's colours).
FILAMENT = {
    "base": "white PLA (agreed 2026-12-07)",
    "lid": "white PLA (agreed 2026-12-07)",
    "buttons": "white PLA (agreed 2026-12-07)",
    "stem": "white PLA (agreed 2026-12-07)",
    "head": "white PLA (agreed 2026-12-07)",
}

# Stage 25b (scb-4zi): the stem centred under the head (HEAD_FWD 0)
LED_UNDER_Z = 15.6                # [decision, Adam 13 Dec: "accept the 0.7 mm band"] the strip's middle
                                  # over the floor's outside as it runs back under the printer
                                  # (underside 17.7): 14.3 to 16.9, the sleeve trimmed to SLEEVE_OVER
LED_BEND_R = 4.5                  # [decision] the strip's two 90 degree bends, to its middle (3.2
                                  # inside, LED_BEND_MIN 3.0), out of the bore's front wall and up
                                  # behind the printer
LED_LOOP_GAP = 4.0                # [decision, scb-o7h4: 5.0 since stage 13] the strip's loop plane (the
                                  # head's inside) from the drawing's rear face, its middle. At 5.0 no
                                  # finger or tool reaches its side runs in a head 64 deep
SLEEVE_OVER = 0.6                 # [decision, stage 25b] the head socket's sleeve stands this far over
                                  # the stem's top spigot (13.2): 13.8 over the floor, so the leads
                                  # and strip pass over it, under the printer
LEAD_LANE = 4.6                   # [decision, stage 25b] the printer's data leads (to -x) and the
                                  # power and rocker leads (to +x) leave beside the strip: their
                                  # middles at x -LEAD_LANE and +LEAD_LANE
LEAD_BACK_Y = -25.2               # [decision, scb-o7h4] the leads rise behind the printer's plugs at this y

# The split stem (stage 25b, scb-4zi): two halves, front and back, along a seam on the sides (y = SEAM_Y
# in the stem's frame; the bore's 8.6 across the ribs 3.0 deep, the neck's outside stays 18.6)
SEAM_Y = 3.0                      # [decision] the seam plane: 0.0 would put the ribs where the leads are
                                  # (the back half's lanes run y -1 to -4.9), and the strip's housing on
                                  # the front wall (its back face y 2.98) belongs to the front half
SEAM_FIT = 0.2                    # [decision, FIT] the gap between the halves' faces: 0.1 each side
SEAM_PRINT_ERR = 0.1              # [the guide] a printed edge's error, taken off every hold
SEAM_SLIT_MIN = 0.5               # [the guide] a gap that must stay open, walls straight up (scb-nsxb)
SEAM_RIB_IN = 3.0                 # [Adam, scb-hqgf] the ribs' inner face, |x|: 7.3 - 3.0 = 4.3 at y 0; they
                                  # stand under the strip's housing's side (3.5) and over the leads
SEAM_RIB_BACK = 3.2               # [decision] the back half's rib, deep (y) under the seam: room for the
                                  # groove (2.2) and 1.0 under it
SEAM_RIB_FRONT = 1.6              # [decision] the front half's rib over the seam, 1.6 thick (y)
SEAM_TONGUE = (1.6, 2.0)          # [decision] the tongue's thickness (x) and length (y), on the front
                                  # half's rib, into the back half's groove; FIT a side

# How the stem's halves are held (scb-ft4s; Adam, 23 Dec 2026: "the two halves of the stem do separate"):
# the sloped foot is printed on the switch plate and the stem's end clicks down into it, as its top does
# into the head (his pick, scb-7k9g). Both joints are tighter than FIT; the joints he calls solid stay as they are.
STEM_RIB_BITE = 0.2               # [decision, the owner's print, 30 Dec 2026] how far a stem joint's crush ribs
                                  # go into the other part, past its fit: the real halves, 0.2 ribs, clicked into
                                  # the switch plate: "Firm, seam shut". TEST_STEM_BITE is the other size tried
STEM_RIB = (0.5, 1.5)             # [decision, as LID_CRUSH] a crush rib: round, long
STEM_RIB_ANGLES = (40.0, 140.0, 220.0, 320.0)  # [decision] round the joint: two on each half, clear of the
                                  # arms, so they press the halves together
STEM_PRELOAD = 0.1                # [decision, as HOOK_PRELOAD] a stem snap arm still bent this far home, so
                                  # it pulls the joint onto its seat
STEM_END_SEAM = 0.05              # [decision] the gap between the halves inside each joint (SEAM_FIT along
                                  # the rest), so squeezing them does not use up the ribs
STEM_SEAT_R = 13.98               # [decision, 13.5-15] where the stem meets the foot on the flare: 3.0 of
                                  # wall round the socket's mouth (SLEEVE_WALL). 13.98 stands the stem's
                                  # end 2.4 over the plate's top, twelve whole layers, so the seam prints in
                                  # the same layers as before (at 14.0 a 0.4 mm2 speck started in mid-air)
STEM_HALVES_LOOSE = 0.1           # [decision] the most either half may move out from the seam, at the foot
                                  # and at the head, before something round it stops it
# The stem's two joints as test pieces, cut from its two halves (scb-j382)
TEST_STEM_CUT = (60.0, 104.92)    # [decision] the foot's pieces end 2.0 over the lowest pair of seam clips (46 to
                                  # 58); the head's start 6.1 under the top pair's posts (111), 24.7 under the
                                  # seat, 418 layers over the plate, so they slice in the real stem's layers
TEST_STEM_DISC = 26.0             # [decision, 25.5-26.5] the key plate's disc, r: past the foot (POLE_R), short of
                                  # the stabilisers' wire slots (r 26.7)
STEM_BRIM = 8.0                   # [decision, 5-10] round each half of the stem, full or test piece: they stand
                                  # 120 tall on 70 and 118 mm2 (scb-qt32)
TEST_STEM_BITE = 0.1              # [decision, the other size tried] the second pair of halves' ribs, against
                                  # STEM_RIB_BITE: LID_CRUSH's size

# Parts that are thin on purpose (scb-qcpw). 0.8 is the default wall, not a law: a flexing lip, a
# membrane or a thread's crest is meant to be thin, and gets its thickness here as a named
# [decision], in whole line widths (about 0.45 for one line, 0.85 for two). slicecheck.py's
# thin-wall check reports a thin place inside an entry's box, at least t - 0.05 thick, as intended
# and does not fail it; thinner than that, or outside every box, still fails. Empty today.
# Each entry: file (the print file's name, e.g. "head_body.stl"), box ((x0, x1), (y0, y1), (z0, z1))
# in that file's own frame (the thin place must lie wholly inside it), t (the intended thickness,
# mm), why (the bead or Adam's words). Give t as the scan measures it, not as drawn: its pixels
# read a 0.5 wall as about 0.60. A place's x, y is its middle, so the box must take that in.
THIN_ON_PURPOSE: list[dict] = []   # [decision]

# F, scb-e9yn. C won the white PLA trial. The lens shape and fit remain estimates.
LED_F_COVER = 4.2                 # [decision] base at the centre of the lens
LED_F_RADIUS = 2.5                # [guess] measured envelope 5 x 2.6, semicircular lens
LED_F_GAP = 0.30                  # [guess] lens clearance with backing on the flat
LED_F_WEB = 1.2                   # [decision] base retaining wall
LED_F_RELIEF = (2.12, -59, 31)    # [estimate] local outward bow round L1, mm, bearing, half span
