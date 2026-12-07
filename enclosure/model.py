"""Scribe Evolution enclosure: CONCEPT assembly (references + rough concept parts).

    uv run --with build123d --with trimesh python enclosure/model.py
    uv run --with build123d --with trimesh python enclosure/model.py --only base

Writes enclosure/out/assembly.glb and viewer.json for Plynth. The reference
bodies are extracted first by enclosure/refs.sh into enclosure/out/ref/
(gitignored: they are Adam's Fusion bodies and Urban Circles' meshes).
Nothing here is a print file yet: concepts only, for Adam to choose from.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

from build123d import (Axis, Box, Compound, Cylinder, Location, Part, Pos, Rot,
                       export_gltf, import_step, import_stl, Color, Plane,
                       Polyline, make_face, revolve, extrude, Circle, Rectangle,
                       BuildSketch, Mode)

sys.path.insert(0, str(Path(__file__).parent))
import params as P  # noqa: E402

HERE = Path(__file__).parent
OUT = HERE / "out"
REF = OUT / "ref"

COLOURS = {  # viewer colours by part
    "ref": (0.75, 0.75, 0.78, 0.35), "pcb": (0.1, 0.45, 0.2, 1), "comp": (0.15, 0.15, 0.15, 1),
    "printer": (0.25, 0.25, 0.28, 1), "concept": (0.96, 0.96, 0.93, 1), "cap": (0.98, 0.85, 0.35, 1),
    "capB": (0.45, 0.7, 0.95, 1), "switch": (0.85, 0.2, 0.2, 1), "led": (0.2, 0.9, 1.0, 1),
    "screw": (0.6, 0.6, 0.65, 1),
}


def named(shape, name, colour):
    shape.label = name
    shape.color = Color(*COLOURS[colour])
    return shape


# ---------------------------------------------------------------- references
def ref_fusion_base():
    p = REF / "fusion_base.step"
    return named(import_step(str(p)), "Ref Fusion base", "ref") if p.exists() else None


def ref_mesh(name, fname, loc=Location()):
    p = REF / fname
    if not p.exists():
        return None
    return named(import_stl(str(p)).moved(loc), name, "ref")


def pcb_xy(x, y):
    return x, y + P.PCB_OFFSET_Y


def pcb_z():
    return P.LID_FLOOR + P.BOSS_H  # board underside


def ref_pcb():
    """RevA from KiCad: outline, holes and the tall parts (positions [KiCad])."""
    z = pcb_z()
    board = Cylinder(P.PCB_R, P.PCB_T, align=None).moved(Pos(0, 0, P.PCB_T / 2))
    board -= Box(100, 50, 10).moved(Pos(0, P.PCB_FLAT + 25, 0))
    for hx, hy in P.PCB_HOLES.values():
        board -= Cylinder(P.PCB_HOLE_D / 2, 10).moved(Pos(hx, hy, 0))
    board = board.moved(Pos(0, P.PCB_OFFSET_Y, z))
    parts = [named(board, "PCB RevA board", "pcb")]
    for n, (x, y, w, d, h) in P.PCB_PARTS.items():
        bx, by = pcb_xy(x, y)
        parts.append(named(Box(w, d, h).moved(Pos(bx, by, z + P.PCB_T + h / 2)), f"PCB RevA {n}", "comp"))
    return parts


def ref_printer(head_z0):
    w, l, h = P.PRN_BODY
    body = Box(w, h, l).moved(Pos(0, 0, head_z0 + 20 + l / 2))  # printer standing, paper exits +z
    return named(body, "Ref printer CSN-A4L", "printer")


# ---------------------------------------------------------------- concept parts
def base_profile_r(z):
    """Outside radius at height z: straight taper between [Fusion] diameters.
    (Fusion's loft follows a guide rail; the concept takes the chord.)"""
    return (P.BASE_D_BOTTOM + (P.BASE_D_TOP - P.BASE_D_BOTTOM) * z / P.BASE_H) / 2


def base():
    """Concept base shell: thick wall for the LED band, deck on top with the
    switch pockets and the cable/strip bore, open underneath for the lid."""
    w = P.BASE_WALL
    pts = [(base_profile_r(P.LID_T), P.LID_T), (base_profile_r(P.BASE_H), P.BASE_H),
           (0, P.BASE_H), (0, P.BASE_H - P.DECK_T),
           (base_profile_r(P.BASE_H - P.DECK_T) - w, P.BASE_H - P.DECK_T),
           (base_profile_r(P.LED_BAND_Z[0] - 1) - w, P.LED_BAND_Z[0] - 1),
           # 45 degree step to the thin wall below the band (prints deck-down)
           (base_profile_r(P.LED_BAND_Z[0] - 1) - P.BASE_WALL_LOW, P.LED_BAND_Z[0] - 1 - (w - P.BASE_WALL_LOW)),
           (base_profile_r(P.LID_T) - P.BASE_WALL_LOW, P.LID_T)]
    face = make_face(Polyline(*[(r, 0, z) for r, z in pts], close=True))
    shell = revolve(face, Axis.Z)
    shell -= Cylinder(P.CABLE_BORE / 2, 20).moved(Pos(0, 0, P.BASE_H))
    # LED channel: a groove from the inside, leaving LED_COVER outside it
    for zc in (sum(P.LED_BAND_Z) / 2,):
        r_out = base_profile_r(zc) - P.LED_COVER
        ring = Cylinder(r_out, P.LED_STRIP_W + P.LED_CHANNEL_FIT).moved(Pos(0, 0, zc)) - \
            Cylinder(r_out - P.LED_STRIP_T - P.LED_CHANNEL_FIT, 30).moved(Pos(0, 0, zc))
        shell -= ring
    # stem socket ring on the deck
    sock = Cylinder(P.STEM_D / 2 + 4, 6).moved(Pos(0, 0, P.BASE_H + 3)) - \
        Cylinder(P.STEM_D / 2 + P.FIT, 20).moved(Pos(0, 0, P.BASE_H))
    shell += sock
    # switch pockets (hang below the deck), plunger hole through it
    for k in range(4):
        a = math.radians(P.SW_ANGLE + 90 * k)
        x, y = P.SW_R * math.cos(a), P.SW_R * math.sin(a)
        sw, _, sh = P.SW_BODY
        cup = Box(sw + 3, sw + 3, sh + 1.5).moved(Pos(x, y, P.BASE_H - P.DECK_T - (sh + 1.5) / 2))
        shell += cup
        shell -= Box(sw + 2 * P.FIT, sw + 2 * P.FIT, sh).moved(Pos(x, y, P.BASE_H - P.DECK_T - sh / 2))
        shell -= Cylinder(2.2, 10).moved(Pos(x, y, P.BASE_H))
    return [named(shell, "Base shell (concept)", "concept")]


def lid():
    r = base_profile_r(0)
    plate = Cylinder(r, P.LID_FLOOR).moved(Pos(0, 0, P.LID_FLOOR / 2))
    plate += Cylinder(base_profile_r(P.LID_T) - P.BASE_WALL_LOW - P.FIT, P.LID_T - P.LID_FLOOR).moved(
        Pos(0, 0, P.LID_FLOOR + (P.LID_T - P.LID_FLOOR) / 2)) - \
        Cylinder(base_profile_r(P.LID_T) - P.BASE_WALL_LOW - 2.0, 10).moved(Pos(0, 0, P.LID_T))
    for n, (hx, hy) in P.PCB_HOLES.items():
        x, y = pcb_xy(hx, hy)
        boss = Cylinder(P.BOSS_D / 2, P.BOSS_H).moved(Pos(x, y, P.LID_FLOOR + P.BOSS_H / 2))
        boss -= Cylinder(P.INSERT_HOLE_D / 2, P.BOSS_H).moved(Pos(x, y, P.LID_FLOOR + P.BOSS_H / 2 + 0.5))
        plate += boss
    parts = [named(plate, "Lid with PCB bosses (concept)", "concept")]
    for n, (hx, hy) in P.PCB_HOLES.items():
        x, y = pcb_xy(hx, hy)
        parts.append(named(Cylinder(2.8, 2.0).moved(Pos(x, y, pcb_z() + P.PCB_T + 1.0)), f"Screw M3x8 {n}", "screw"))
    return parts


def quarter(k, z0, t):
    a0 = 90 * k
    ring = Cylinder(P.BTN_R_OUT, t).moved(Pos(0, 0, z0 + t / 2)) - Cylinder(P.BTN_R_IN, t * 3).moved(Pos(0, 0, z0))
    keep = Box(60, 60, 50).moved(Pos(30 + P.BTN_SPLIT_GAP / 2, 30 + P.BTN_SPLIT_GAP / 2, z0))
    return (ring & keep).moved(Rot(0, 0, a0))


def switches():
    out = []
    for k in range(4):
        a = math.radians(P.SW_ANGLE + 90 * k)
        x, y = P.SW_R * math.cos(a), P.SW_R * math.sin(a)
        sw, _, sh = P.SW_BODY
        z_top = P.BASE_H - P.DECK_T
        b = Box(sw, sw, sh).moved(Pos(x, y, z_top - sh / 2))
        b += Cylinder(1.75, P.SW_PLUNGER_H + P.DECK_T).moved(Pos(x, y, z_top + (P.SW_PLUNGER_H + P.DECK_T) / 2))
        out.append(named(b, f"Switch 6x6 {k + 1} (wired to J{3 + k})", "switch"))
    return out


def buttons_a():
    """Option A: each cap rocks on a hinge along the chord of its inner edge;
    a nib under the cap's middle presses the switch; the switch is the spring."""
    out = []
    for k in range(4):
        cap = quarter(k, P.BTN_Z0, P.BTN_T)
        a = math.radians(45 + 90 * k)
        # hinge knuckles on the chord at HINGE_R, two per cap, near the split lines
        for s in (-1, 1):
            t = math.radians(45 + 90 * k + s * 30)
            kx, ky = P.HINGE_R * math.cos(t) / math.cos(math.radians(30)), P.HINGE_R * math.sin(t) / math.cos(math.radians(30))
            kn = Cylinder(P.HINGE_PIN_D / 2 + 1.6, P.HINGE_KNUCKLE_W, rotation=(0, 90, 0)).moved(
                Location((kx, ky, P.BTN_Z0 - 0.5), (0, 0, 1), 90 * k - 45 + 90))
            cap += kn
        x, y = P.SW_R * math.cos(a), P.SW_R * math.sin(a)
        cap += Cylinder(1.6, P.BTN_TRAVEL + P.DECK_T - 0.3).moved(Pos(x, y, P.BTN_Z0 - (P.BTN_TRAVEL + P.DECK_T - 0.3) / 2))
        out.append(named(cap, f"Buttons A hinged cap {k + 1}", "cap"))
    return out


def buttons_b():
    """Option B: each cap slides straight down on two posts in long sleeves."""
    out = []
    for k in range(4):
        cap = quarter(k, P.BTN_Z0 + 12, P.BTN_T)  # lifted 12 mm so both options show
        for s in (-1, 1):
            t = math.radians(45 + 90 * k + s * P.POST_SPREAD_DEG)
            x, y = P.SW_R * math.cos(t), P.SW_R * math.sin(t)
            cap += Cylinder(P.POST_D / 2, P.POST_ENGAGE + 12).moved(Pos(x, y, P.BTN_Z0 + 12 - (P.POST_ENGAGE + 12) / 2))
        out.append(named(cap, f"Buttons B guided cap {k + 1}", "capB"))
    return out


def stem():
    z0 = P.BASE_H
    s = Cylinder(P.STEM_D / 2, P.STEM_TOP_Z - z0).moved(Pos(0, 0, (z0 + P.STEM_TOP_Z) / 2))
    s += Cylinder(P.STEM_D / 2 - 2, P.STEM_SPIGOT_L).moved(Pos(0, 0, P.STEM_TOP_Z + P.STEM_SPIGOT_L / 2))
    s -= Cylinder(P.CABLE_BORE / 2, 400)
    return [named(s, "Stem (concept)", "concept")]


def led_path(head_z0):
    """The strip's path: ring in the base wall, up the stem bore, ring in the head."""
    zc = sum(P.LED_BAND_Z) / 2
    r = base_profile_r(zc) - P.LED_COVER - P.LED_STRIP_T / 2
    ring = Cylinder(r + P.LED_STRIP_T / 2, P.LED_STRIP_W).moved(Pos(0, 0, zc)) - \
        Cylinder(r - P.LED_STRIP_T / 2, 20).moved(Pos(0, 0, zc))
    riser = Box(P.LED_STRIP_W, P.LED_STRIP_T, head_z0 + 10 - zc).moved(
        Pos(0, P.CABLE_BORE / 2 - P.LED_STRIP_T / 2 - 0.3, (head_z0 + 10 + zc) / 2))
    w, l, h = P.HEAD_BOX
    hz = head_z0 + 45
    loop = Box(w - 2 * P.HEAD_WALL + 2 * P.LED_COVER, P.LED_STRIP_T, P.LED_STRIP_W).moved(Pos(0, -(l / 2 - P.LED_COVER - 1.5), hz))
    return [named(ring, "LED strip base ring", "led"), named(riser, "LED strip up the stem", "led"),
            named(loop, "LED strip head (behind printer)", "led")]


# ---------------------------------------------------------------- checks
def checks():
    fails = []
    under = P.BOSS_H - P.PCB_UNDER_MAX
    if under < 1.5:
        fails.append(f"board pins clear the lid by {under:.1f}, need 1.5")
    tallest = max(h for *_, h in P.PCB_PARTS.values())
    deck_under = P.BASE_H - P.DECK_T
    pocket_bottom = deck_under - P.SW_BODY[2] - 1.5
    board_top = pcb_z() + P.PCB_T
    # switch pockets must clear every part below them
    for k in range(4):
        a = math.radians(P.SW_ANGLE + 90 * k)
        x, y = P.SW_R * math.cos(a), P.SW_R * math.sin(a)
        for n, (px, py, w, d, h) in P.PCB_PARTS.items():
            bx, by = pcb_xy(px, py)
            if abs(bx - x) < (w + 9) / 2 and abs(by - y) < (d + 9) / 2 and board_top + h > pocket_bottom:
                fails.append(f"switch {k + 1} pocket hits {n}")
    if board_top + tallest > deck_under:
        fails.append(f"tallest part {board_top + tallest:.1f} above deck underside {deck_under}")
    # LED band inside the wall: cover + strip within the wall
    if P.LED_COVER + P.LED_STRIP_T + P.LED_CHANNEL_FIT > P.BASE_WALL:
        fails.append("LED channel breaks through the base wall")
    if P.CABLE_BORE < 13.0:
        fails.append("bore too small for a PH-5 housing (12 x 4.5)")
    if P.CABLE_BORE / 2 - 0.3 - P.LED_STRIP_T < 4:
        fails.append("bore too small for strip + cable side by side")
    # PCB inside the base wall
    rin = base_profile_r(pcb_z()) - P.BASE_WALL_LOW
    for ang in range(0, 360, 5):
        t = math.radians(ang)
        x, y = P.PCB_R * math.cos(t), P.PCB_R * math.sin(t)
        if y > P.PCB_FLAT:
            continue
        if math.hypot(x, y + P.PCB_OFFSET_Y) > rin - 0.5:
            fails.append(f"board edge at {ang} deg hits the wall ({math.hypot(x, y + P.PCB_OFFSET_Y):.1f} > {rin - 0.5:.1f})")
            break
    return fails


def guesses():
    src = (HERE / "params.py").read_text()
    return [m.group(1) for m in re.finditer(r"^([A-Z_]+)\s*=.*\[guess", src, re.M)]


# ---------------------------------------------------------------- build
BUILDERS = {"base": base, "lid": lid, "buttons_a": buttons_a, "buttons_b": buttons_b,
            "switches": switches, "stem": stem}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=sorted(BUILDERS))
    a = ap.parse_args()
    fails = checks()
    for f in fails:
        print("CHECK FAILED:", f)
    print("still a guess:", ", ".join(guesses()))
    if fails:
        sys.exit(1)
    OUT.mkdir(exist_ok=True)
    if a.only:
        parts = BUILDERS[a.only]()
        export_gltf(Compound(children=parts, label=a.only), str(OUT / f"{a.only}.glb"), binary=True)
        print("wrote", OUT / f"{a.only}.glb")
        return
    head_z0 = P.STEM_TOP_Z
    groups = []

    def grp(name, kids):
        kids = [k for k in kids if k is not None]
        if kids:
            groups.append(Compound(children=kids, label=name))

    grp("References", [ref_fusion_base(),
                       ref_mesh("Ref stem (Urban Circles)", "stem.stl"),
                       ref_mesh("Ref head (Urban Circles)", "head.stl"),
                       ref_printer(head_z0)])
    grp("PCB RevA", ref_pcb())
    grp("Base", base() + lid() + switches())
    grp("Buttons A hinged", buttons_a())
    grp("Buttons B guided", buttons_b())
    grp("Stem", stem())
    grp("LED path", led_path(head_z0))
    export_gltf(Compound(children=groups, label="Scribe Evolution concept"), str(OUT / "assembly.glb"), binary=True)
    viewer = {"title": "Scribe Evolution enclosure concepts", "floor_z": 0,
              "hidden": ["Buttons B guided", "References/Ref Fusion base"],
              "frame": "Base shell (concept)", "storage_prefix": "scribe-enclosure"}
    (OUT / "viewer.json").write_text(json.dumps(viewer, indent=1))
    print("wrote", OUT / "assembly.glb", "and viewer.json")


if __name__ == "__main__":
    main()
