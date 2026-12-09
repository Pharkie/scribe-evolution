"""The real RevA board, from its STEP, as simple shapes the model can use.

    uv run -q --with build123d python enclosure/pcb_step.py

Reads the board's STEP and its KiCad file (read-only, in
~/dev/scribe-evolution-design) and writes enclosure/pcb_reva.json, which is
committed, so the build needs neither. scb-1k8 (9 Dec 2026): until then the
model's board was PCB_PARTS, boxes centred on each footprint's origin, which
is not the body's centre (J12 sat 6.8 mm off), and it lacked three of the
four electrolytics, two 8.6 tall headers and the inductors.

Each part is its body above the board's top, in the board's frame (mm from
the circle's centre, +y to the flat; z from the board's underside, as the
STEP has it): a box round the STEP body, or for an electrolytic a cylinder
on a box for its base and legs. Pins under the board stay PCB_PIN_FIELDS
(the KiCad pads). Each STEP body is named by the footprint whose origin it
holds, nearest its centre. Footprints with no body in the STEP get a box
from their pads, at a height from the package's standard (marked guess).
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

D = Path.home() / "dev/scribe-evolution-design/Electronics/Andrius/revA/Production files/11Oct25"
STEP = D / "Export for Fusion/Scribe Evolution_revA.step"
KICAD = D / "Source files/Scribe Evolution.kicad_pcb"
OUT = Path(__file__).parent / "pcb_reva.json"
CX, CY = 141.2, 93.0               # the board circle's centre in KiCad (and the STEP, y flipped)

# packages with no body in the STEP: (body x, y, height above the board) [guess:
# each package's standard size, the larger of its variants]
MISSING_BODY = {
    "D_SMC(DO-214AB)": (7.95, 6.22, 2.62),
    "TI_SO-PowerPAD-8_ThermalVias": (4.9, 6.2, 1.75),
    "D_SOD-323": (2.7, 1.35, 1.1),
    "LED-SMD_4P-L1.6-W1.5_XL-1615RGBC-WS2812B": (1.6, 1.5, 0.6),
    "D_DFN1610-2L": (1.6, 1.0, 0.55),
    "D_DFN1006-2L": (1.0, 0.6, 0.5),
    "SOT-666": (1.6, 1.6, 0.6),
    "R_0603": (1.6, 0.8, 0.45),
    "C_0603": (1.6, 0.8, 0.9),
    "C_0805": (2.0, 1.25, 1.25),
}
SKIP = ("MountingHole", "Fiducial", "TestPoint")


def footprints():
    """(ref, footprint, x, y, rotation) in the board's frame, from the KiCad file."""
    src = KICAD.read_text()
    out = []
    for m in re.finditer(r'\(footprint "([^"]+)"', src):
        depth, j = 0, m.start()
        for j in range(m.start(), len(src)):
            depth += {"(": 1, ")": -1}.get(src[j], 0)
            if depth == 0:
                break
        blk = src[m.start():j]
        at = re.search(r'\n\s*\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', blk)
        ref = re.search(r'\(property "Reference" "([^"]+)"', blk).group(1)
        out.append((ref, m.group(1).split(":")[-1], float(at.group(1)) - CX, CY - float(at.group(2)),
                    float(at.group(3) or 0)))
    return out


def board_t(s):
    return [n for n in s.children if n.label.endswith("_PCB")][0].bounding_box().max.Z


def main():
    from build123d import import_step
    s = import_step(str(STEP))
    fps = [f for f in footprints() if not f[1].startswith(SKIP)]
    board, parts, used = None, [], set()
    for n in s.children:
        b = n.bounding_box()
        x0, x1, y0, y1 = b.min.X - CX, b.max.X - CX, b.min.Y + CY, b.max.Y + CY
        if n.label.endswith("_PCB"):
            board = {"x": [round(x0, 3), round(x1, 3)], "y": [round(y0, 3), round(y1, 3)],
                     "t": round(b.max.Z - b.min.Z, 3)}
            continue
        if "silkscreen" in n.label:
            continue
        inside = [f for f in fps if x0 - 0.01 <= f[2] <= x1 + 0.01 and y0 - 0.01 <= f[3] <= y1 + 0.01
                  and f[0] not in used]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        ref = min(inside, key=lambda f: (f[2] - cx) ** 2 + (f[3] - cy) ** 2)[0] if inside else "?"
        used.add(ref)
        # a through-hole part's body stands on the board's top (its pins are
        # PCB_PIN_FIELDS); USB-C J1 is mid-mount, down in the board's slot
        z0 = b.min.Z if b.min.Z >= 0 else board_t(s)
        p = {"ref": ref, "body": n.label, "box": [round(v, 3) for v in (x0, y0, z0, x1, y1, b.max.Z)],
             "under": round(min(0.0, b.min.Z), 3), "src": "STEP"}
        rot = next((f[4] for f in fps if f[0] == ref), 0.0)
        if round(rot) % 90 != 0:
            # turned off the axes (L1 at 45 degrees): the box is the body's
            # own, turned with it, or its corners stand out past the board
            from build123d import Pos, Rot
            c = b.center()
            best = None
            for a in (rot, -rot):
                bb = n.moved(Pos(c.X, c.Y, 0) * Rot(0, 0, -a) * Pos(-c.X, -c.Y, 0)).bounding_box()
                if best is None or bb.size.X * bb.size.Y < best[0]:
                    best = (bb.size.X * bb.size.Y, a, bb)
            _, a, bb = best
            ox, oy, t = bb.center().X - c.X, bb.center().Y - c.Y, math.radians(a)
            wx, wy = c.X + ox * math.cos(t) - oy * math.sin(t) - CX, c.Y + ox * math.sin(t) + oy * math.cos(t) + CY
            p["rot"] = round(a, 3)
            p["box"] = [round(v, 3) for v in (wx - bb.size.X / 2, wy - bb.size.Y / 2, z0,
                                              wx + bb.size.X / 2, wy + bb.size.Y / 2, b.max.Z)]
        if n.label.startswith("CP_Elec_"):
            d = float(n.label.split("_")[2].split("x")[0])
            p["cyl"] = {"d": d, "base_h": 2.0}
        parts.append(p)
    for ref, fp, x, y, rot in fps:
        if ref in used:
            continue
        if fp not in MISSING_BODY:
            raise SystemExit(f"{ref} ({fp}) has no body in the STEP and no standard size in MISSING_BODY")
        w, d, h = MISSING_BODY[fp]
        if round(rot) % 180 != 0:
            w, d = d, w
        if round(rot) % 90 != 0:
            w = d = max(w, d)                      # turned off the axes: its whole reach either way
        parts.append({"ref": ref, "body": fp, "box": [round(v, 3) for v in (x - w / 2, y - d / 2, 1.595,
                                                                           x + w / 2, y + d / 2, 1.595 + h)],
                      "under": 0.0, "src": "guess: no STEP body, the package's standard size"})
    parts.sort(key=lambda p: (-p["box"][5], p["ref"]))
    OUT.write_text(json.dumps({"source": "The RevA STEP (Production files 11Oct25), refs from its KiCad file",
                               "frame": "board: mm from the circle's centre, +y to the flat; z from the underside",
                               "board": board, "parts": parts}, indent=1))
    print(f"wrote {OUT}: board {board}, {len(parts)} parts "
          f"({sum(p['src'] != 'STEP' for p in parts)} with no STEP body)")
    for p in parts[:14]:
        print("  ", p["ref"], p["body"], p["box"])


if __name__ == "__main__":
    main()
