"""The real RevA board, from Dutchman Electronics' read of its KiCad file, as simple boxes the model can use.

    enclosure/py enclosure/pcb_step.py

Reads the board's assembled STEP (the enclosure version, made 13 Dec 2026 from
RevA's KiCad file by Dutchman Electronics; scb-7b5c) and the KiCad file for the
refs (both read-only, in ~/dev/scribe-evolution-design) and writes
enclosure/pcb_reva.json, which is committed, so the build needs neither.
Before, the boxes came from the designer's STEP (scb-1k8, 9 Dec 2026), which
had no body for 20 footprints (guessed from the package's size) and a
PowerPAD-8 turned the wrong way.

Each part is its body above the board's top, in the board's frame (mm from
the circle's centre, +y to the flat; z from the board's underside): a box
round the real body, in the body's own axes for a part turned off the
board's (its "rot"), or for an electrolytic a cylinder on a box for its base
and legs. A body's leads (a "leads" solid beside it) are part of its box.
Pins under the board stay PCB_PIN_FIELDS (the KiCad pads). The STEP names a
body by its model, not its ref, so each body is matched to the footprint
whose origin lies in or nearest its box (one body per footprint, solved
together).
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

D = Path.home() / "dev/scribe-evolution-design/Electronics/Andrius/revA"
STEP = D / "Dutchman export 13Dec26/enclosure/revA_dutchman.step"
KICAD = D / "Production files/11Oct25/Source files/Scribe Evolution.kicad_pcb"
OUT = Path(__file__).parent / "pcb_reva.json"
CX, CY = 141.2, 93.0               # the board circle's centre in KiCad (and the STEP, y flipped)

# the 20 footprints the designer's STEP had no body for; Dutchman gives them KiCad's own
# model for the same package (D4, D5, U7, U8), its SOD-323 or its standard 0603
STAND_IN = {"C1", "C20", "C21", "D11", "D12", "D33", "D34", "D4", "D5", "R13", "R14", "R16", "R17",
            "R19", "R21", "R22", "R23", "R5", "U7", "U8"}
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


def colour_of(node):
    """The body's colour as #rrggbb: its own, else its first solid's; None when the STEP has none."""
    for n in (node, *node.solids()):
        c = n.color
        if c is not None:
            return "#%02x%02x%02x" % tuple(round(v * 255) for v in tuple(c)[:3])
    return None


def box_of(shape, rot):
    """(x0, y0, z0, x1, y1, z1, rot or None) of shape in the board's frame: its bounding box,
    or for a part turned off the axes the box in the part's own axes (turned back by rot,
    whichever way round gives the smaller one), as the centre and size to be turned with it."""
    from build123d import Pos, Rot
    b = shape.bounding_box()
    if round(rot) % 90 == 0:
        return (b.min.X - CX, b.min.Y + CY, b.min.Z, b.max.X - CX, b.max.Y + CY, b.max.Z, None)
    c = b.center()
    best = None
    for a in (rot, -rot):
        bb = shape.moved(Pos(c.X, c.Y, 0) * Rot(0, 0, -a) * Pos(-c.X, -c.Y, 0)).bounding_box()
        if best is None or bb.size.X * bb.size.Y < best[0]:
            best = (bb.size.X * bb.size.Y, a, bb)
    _, a, bb = best
    ox, oy, t = bb.center().X - c.X, bb.center().Y - c.Y, math.radians(a)
    wx, wy = c.X + ox * math.cos(t) - oy * math.sin(t) - CX, c.Y + ox * math.sin(t) + oy * math.cos(t) + CY
    return (wx - bb.size.X / 2, wy - bb.size.Y / 2, bb.min.Z, wx + bb.size.X / 2, wy + bb.size.Y / 2, bb.max.Z, a)


def main():
    import numpy as np
    from build123d import Box, Compound, Pos, import_step
    from scipy.optimize import linear_sum_assignment
    s = import_step(str(STEP))
    fps = [f for f in footprints() if not f[1].startswith(SKIP)]
    board_node = next(n for n in s.children if n.label == "revA_board")
    top = next(n for n in s.children if n.label == "revA_components_top")
    bb = board_node.bounding_box()
    board = {"x": [round(bb.min.X - CX, 3), round(bb.max.X - CX, 3)],
             "y": [round(bb.min.Y + CY, 3), round(bb.max.Y + CY, 3)], "t": round(bb.max.Z - bb.min.Z, 3)}
    # a body, with the "leads" solid that follows it in the file, which is its model's pins
    kids = list(top.children)           # (grouping a body with its leads takes them out of top)
    bodies = []
    for k, n in enumerate(kids):
        n.index = k
        if n.label.endswith(" leads"):
            if not bodies or bodies[-1][0] != n.label[:-6]:
                raise SystemExit(f"{n.label} does not follow its body")
            bodies[-1][1].append(n)
        else:
            bodies.append((n.label, [n]))
    if len(bodies) != len(fps):
        raise SystemExit(f"{len(bodies)} bodies in the STEP, {len(fps)} footprints in the KiCad file")
    shapes = [Compound(children=nodes) if len(nodes) > 1 else nodes[0] for _, nodes in bodies]
    # cost: how far a footprint's origin is outside a body's box (0 inside), and a little for
    # its distance from the box's centre
    cost = np.zeros((len(fps), len(bodies)))
    for j, sh in enumerate(shapes):
        b = sh.bounding_box()
        for i, (_, _, x, y, _) in enumerate(fps):
            dx = max(b.min.X - CX - x, 0, x - (b.max.X - CX))
            dy = max(b.min.Y + CY - y, 0, y - (b.max.Y + CY))
            cost[i, j] = math.hypot(dx, dy) * 10 + math.hypot(x - (b.center().X - CX), y - (b.center().Y + CY)) * 0.1
    rows, cols = linear_sum_assignment(cost)
    below = Pos(CX, -CY, -10) * Box(120, 120, 20)
    parts = []
    for i, j in zip(rows, cols):
        ref, fp, x, y, rot = fps[i]
        label, nodes = bodies[j]
        sh = shapes[j]
        # a through-hole part's origin (a connector's pin 1) can be outside its body's box
        out = round(cost[i, j] / 10, 2)
        x0, y0, z0, x1, y1, z1, a = box_of(sh, rot)
        # a through-hole part's body stands on the board's top (its pins are PCB_PIN_FIELDS)
        z0 = z0 if z0 >= 0 else board["t"]
        p = {"ref": ref, "body": fp, "box": [round(v, 3) for v in (x0, y0, z0, x1, y1, z1)],
             "under": round(min(0.0, sh.bounding_box().min.Z), 3),
             "src": ("Dutchman: KiCad stand-in or standard body for this package" if ref in STAND_IN
                     else "Dutchman: the designer's model") + f" ({label.removeprefix('revA_')})"}
        if p["under"] < 0:
            # The body box spans the housing above the PCB. Only metal below
            # the underside must fit the pad field used for the lid relief.
            pins = (sh & below).bounding_box()
            p["pin_box"] = [round(v, 3) for v in (pins.min.X - CX, pins.min.Y + CY,
                                                   pins.max.X - CX, pins.max.Y + CY)]
        # for the look (model.py's ref_pcb_look): where the body is among the STEP's components
        # (its leads follow it), and its colour, which the STEP keeps per solid
        p["look"] = {"nodes": [n.index for n in nodes], "colour": colour_of(nodes[0])}
        if a is not None:
            p["rot"] = round(a, 3)
        if fp.startswith("CP_Elec_"):
            p["cyl"] = {"d": float(fp.split("_")[2].split("x")[0]), "base_h": 2.0}
        parts.append(p)
        if out > 3:
            print(f"  note: {ref} ({fp}) origin is {out} mm outside its body {label}")
    parts.sort(key=lambda p: (-p["box"][5], p["ref"]))
    OUT.write_text(json.dumps({"source": "Dutchman Electronics' read of RevA's KiCad file (Dutchman export 13Dec26, enclosure version)",
                               "frame": "board: mm from the circle's centre, +y to the flat; z from the underside",
                               "board": board, "look": {"components": len(kids), "cx": CX, "cy": CY}, "parts": parts}, indent=1))
    print(f"wrote {OUT}: board {board}, {len(parts)} parts, worst match {cost[rows, cols].max():.2f}")


if __name__ == "__main__":
    main()
