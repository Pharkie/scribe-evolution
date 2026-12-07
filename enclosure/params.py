"""Every number in the Scribe Evolution enclosure concept, in one place.

model.py reads this file and nothing else. Each number says where it came
from: [Fusion] (Adam's Fusion design, read through MitCad's import of
scribe-evolution-2.mitcad), [KiCad] (RevA .kicad_pcb), [the drawing] (the
Cashino CSN-A4L manual), [3MF] (Urban Circles' Project Scribe.3mf meshes),
[decision], [guess] or [measured]. A decided number carries its range.

Frame: the base's axis is z, z = 0 is the table, +y is towards the board's
flat (KiCad's y flipped). The board's own frame is its circle's centre.

CONCEPT STAGE (7 Dec 2026): numbers here place concept parts so options can
be compared; nothing is ready to print.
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

# --- the button ring -------------------------------------------------------
BTN_R_OUT = 47.5                  # [Fusion] button bodies' bbox reach +-47.5
BTN_R_IN = 27.0                   # [Fusion] centre pole is r 26.7; caps start just outside
BTN_SPLIT_GAP = 0.4               # [Fusion] caps start at +-0.2 from each axis: 0.4 gaps
BTN_T = 5.0                       # [Fusion] button_layer_thickness
BTN_Z0 = 27.0                     # [Fusion] cap underside (deck top 25 + button_travel 2)
BTN_TRAVEL = 2.0                  # [Fusion] button_travel; concept keeps 2 at the switch
BTN_SPLIT_DEG = (0, 90, 180, 270) # [Fusion] split lines on the x and y axes
BTN_GAP_FUSION = 0.2              # [Fusion] tolerance

# The four user buttons are NOT on the PCB (KiCad, HW_buttons sheet): GPIO 5-8
# come out on J3, J4, J5, J6 (JST XH 2-pin) and the switches are off-board,
# wired back. S1/S2 on the board are EN and GPIO0 (reset and boot).
SW_BODY = (6.0, 6.0, 3.5)         # [guess] 6x6 THT tactile body; Adam's
                                  # pushbutton_depth 3.2 [Fusion] fits a 3.1-3.5 body
SW_PLUNGER_H = 1.5                # [guess] plunger above the body (6x6x5 switch)
SW_TRAVEL = 0.25                  # [guess] tactile travel, 0.2-0.3 typical
SW_R = 40.0                       # [decision, 37-43] switch under each cap, at mid-outer
SW_ANGLE = 45.0                   # [decision] at the middle of each quarter

# Hinge concept (option A): each cap rocks about the chord of its inner edge.
HINGE_R = 29.0                    # [decision, 28-31] chord's distance outwards
HINGE_PIN_D = 3.0                 # [decision, 2.5-4] printed axle
HINGE_KNUCKLE_W = 6.0             # [decision, 5-8]
# Guided-plunger concept (option B): two posts per cap.
POST_D = 5.0                      # [Fusion] button_peg_diameter
POST_ENGAGE = 10.0                # [decision, 8-14] sleeve length (anti-jam: >= 2 x D)
POST_SPREAD_DEG = 25.0            # [decision, 20-30] each side of the cap's middle

# --- the deck and walls (LED band rules) ------------------------------------
DECK_T = 2.5                      # [decision, 2-3]
LED_STRIP_W = 10.0                # [guess] Adam to give the strip's width
LED_STRIP_T = 3.0                 # [guess] strip + LED height
LED_COVER = 3.0                   # [decision, 2.5-5] plastic between strip and outside
LED_CHANNEL_FIT = 0.4             # [decision, 0.3-0.6] channel wider than the strip
BASE_WALL = LED_COVER + LED_STRIP_T + 1.2   # cover + strip + inner lip = 7.2
BASE_WALL_LOW = 3.0               # [decision, 2.5-3.5] wall below the band, where the
                                  # board's edge (48 from the axis) and USB-C reach the wall
LED_BAND_Z = (11.0, 22.0)          # [decision] the band in the base wall, below the deck

# --- the PCB RevA ------------------------------------------------------------
PCB_R = 40.0                      # [KiCad] Edge.Cuts arc, centre (141.2, 93.0)
PCB_FLAT = 35.2                   # [KiCad] flat 38 wide at y +35.2 from centre
PCB_T = 1.6                       # [guess] standard; Fusion's board body is 1.5
PCB_OFFSET_Y = -8.0               # [Fusion] board centre 8 off the axis, flat towards +y,
                                  # so USB-C and the barrel jack reach the -y wall
# Board frame (mm from its centre, +y to the flat). [KiCad] footprint origins.
PCB_HOLES = {"H1": (-31.8, 15.8), "H2": (32.3, 15.5), "H3": (-30.25, -19.2), "H4": (13.05, -29.5)}
PCB_HOLE_D = 3.2                  # [KiCad] MountingHole_3.2mm_M3
PCB_PARTS = {                     # name: (x, y, w, d, h above top) [KiCad] place, [Fusion] size
    "J1_usbc": (5.3, -34.75, 9.0, 7.5, 3.4),
    "J12_barrel": (-8.9, -26.25, 9.0, 14.0, 10.8),
    "J8_printer_data_PH5": (0.55, -1.85, 11.9, 4.5, 6.1),
    "J9_printer_pwr_XH2": (16.75, -3.7, 7.4, 5.7, 7.1),
    "J7_led_XH3": (-10.2, -2.5, 9.9, 5.8, 7.1),
    "J2_rocker_XH2": (-2.95, -19.8, 7.4, 5.7, 7.1),
    "J3_btn1_XH2": (-13.25, 5.7, 7.4, 5.7, 7.1),
    "J4_btn2_XH2": (-4.65, 5.7, 7.4, 5.7, 7.1),
    "J5_btn3_XH2": (3.95, 5.7, 7.4, 5.7, 7.1),
    "J6_btn4_XH2": (12.55, 5.7, 7.4, 5.7, 7.1),
    "J10_header_2x8": (-0.4, 15.0, 20.5, 5.0, 8.3),
    "C_caps_tallest": (21.8, 4.75, 6.6, 6.6, 7.7),
    "U5_esp32s3": (0.0, 29.95, 15.4, 20.5, 2.4),
}
PCB_UNDER_MAX = 2.4               # [Fusion] THT pins reach 2.4 below the board (header, JSTs)
BOSS_H = 5.0                      # [decision, 4-7] clears pins + a wire under the board
BOSS_D = 7.0                      # [decision, 6-8]
SCREW = "M3 x 8 pan head into a heat-set insert M3 x 4 (OD 4.5)"  # [decision]
INSERT_HOLE_D = 4.0               # [decision, 3.9-4.2] for an M3x4x4.5 insert
LID_FLOOR = 2.5                   # [decision, 2-3]

# --- cable and strip up the stem --------------------------------------------
# J8 (PH 5-pin) + J9 (XH 2-pin) go to the printer; J7 (XH 3-pin) to the LEDs
# (firmware: strip data GPIO14, strip eFuse GPIO10). A PH-5 housing is
# 12 x 4.5 [guess from JST's drawing class]; the bore lets it through.
CABLE_BORE = 16.0                 # [decision, 14-18] stem bore and deck hole
STEM_D = 30.0                     # [Fusion] neck bbox +-15
STEM_TOP_Z = 129.6                # [Fusion] neck reaches z 129.6
STEM_SPIGOT_L = 10.0              # [decision, 8-14] push-in length at each end
STEM_KEY_W = 4.0                  # [decision, 3-5] key, so neither joint twists the strip

# --- the head and printer ----------------------------------------------------
PRN_BODY = (82.0, 58.0, 45.0)     # [the drawing] W x L x H (manual's spec table)
PRN_OPENING = (77.3, 53.3)        # [the drawing] installation port, rev 20180523
PRN_DEPTH = 43.0                  # [the drawing] insert depth
PAPER_W = 57.5                    # [the drawing] +-0.5
ROLL_D = 30.0                     # [the drawing] max
HEAD_BOX = (107.6, 73.8, 88.8)    # [3MF] Urban Circles head bbox, as it lies in the 3MF
HEAD_WALL = BASE_WALL             # same LED rule in the head

# Per-part filament (one table, drives the viewer's colours).
FILAMENT = {
    "base": "white PLA (agreed 2026-12-07)",
    "lid": "white PLA (agreed 2026-12-07)",
    "buttons": "white PLA (agreed 2026-12-07)",
    "stem": "white PLA (agreed 2026-12-07)",
    "head": "white PLA (agreed 2026-12-07)",
}
