"""Scribe Evolution enclosure — pcb."""
from __future__ import annotations

import params as P
from pathlib import Path
import json
from build123d import (
    Box, Color, Compound, Cylinder, Face, GeomType, Location, Pos, Rot, extrude, import_step, import_stl,
)
from cad_common import BOARD_TOP, BOARD_Z, COLOURS, HERE, REF, cached, named


# ---------------------------------------------------------------- references
def ref_mesh(name, fname, loc=Location()):
    p = REF / fname
    return named(import_stl(str(p)).moved(loc), name, "ref") if p.exists() else None


def pcb_xy(x, y):
    return x, y + P.PCB_OFFSET_Y


PCB = json.loads((HERE / "pcb_reva.json").read_text())   # scb-1k8: the real RevA (pcb_step.py)


def pcb_box(ref):
    """A board part's box in the world: (x0, y0, z0, x1, y1, z1)."""
    x0, y0, z0, x1, y1, z1 = next(p for p in PCB["parts"] if p["ref"] == ref)["box"]
    return x0, y0 + P.PCB_OFFSET_Y, BOARD_Z + z0, x1, y1 + P.PCB_OFFSET_Y, BOARD_Z + z1


_PCB_PARTS = []


def pcb_parts():
    """Every part on the board as its solid, world frame: [(ref, body, solid)].
    A box round its body in the STEP, or an electrolytic's can on a box for
    its base and legs (pcb_reva.json)."""
    if not _PCB_PARTS:
        for p in PCB["parts"]:
            x0, y0, z0, x1, y1, z1 = pcb_box(p["ref"])
            c = Pos((x0 + x1) / 2, (y0 + y1) / 2, 0)
            if "cyl" in p:
                bh = p["cyl"]["base_h"]
                s = Cylinder(p["cyl"]["d"] / 2, z1 - z0).moved(Pos(0, 0, (z0 + z1) / 2)) + \
                    Box(x1 - x0, y1 - y0, bh).moved(Pos(0, 0, z0 + bh / 2))
            else:
                s = Box(x1 - x0, y1 - y0, z1 - z0).moved(Pos(0, 0, (z0 + z1) / 2))
            if "rot" in p:                  # a part turned off the axes, its box turned with it
                s = s.moved(Rot(0, 0, p["rot"]))
            _PCB_PARTS.append((p["ref"], p["body"], s.moved(c)))
    return _PCB_PARTS


def ref_pcb():
    """The real RevA board (scb-1k8): its outline, holes and every part from
    pcb_reva.json, and the pins under it (PCB_PIN_FIELDS, the KiCad pads)."""
    board = Cylinder(P.PCB_R, P.PCB_T, align=None).moved(Pos(0, 0, 0))
    board -= Box(100, 50, 10).moved(Pos(0, P.PCB_FLAT + 25, 0))
    for hx, hy in P.PCB_HOLES.values():
        board -= Cylinder(P.PCB_HOLE_D / 2, 10).moved(Pos(hx, hy, 0))
    board = board.moved(Pos(0, P.PCB_OFFSET_Y, BOARD_Z))
    parts = [named(board, "PCB RevA board", "pcb")]
    for ref, body, s in pcb_parts():
        parts.append(named(s, f"PCB RevA {ref} {body}", "comp"))
    for n, f in P.PCB_PIN_FIELDS.items():
        parts.append(named(pin_field(f, 0.0, BOARD_Z - P.PCB_UNDER_MAX, P.PCB_UNDER_MAX), f"PCB RevA pins {n}", "comp"))
    return parts


# scb-7b5c: the board as the Dutchman Electronics read draws it, for looking at (Plynth, plynth
# clashes). The STEP and its logo are the PCB's layout, so they stay in the design folder, out of
# this public repo. The checks use ref_pcb()'s boxes, which are conservative.
PCB_LOOK_STEP = (Path.home() / "dev/scribe-evolution-design/Electronics/Andrius/revA"
                 / "Dutchman export 13Dec26/enclosure/revA_dutchman.step")
PCB_LOOK_MASK = (0.349, 0.0706, 0.443, 1)         # the solder mask's #591271
PCB_LOOK_SILK_GAP = 0.02  # mm, viewer only. The STEP gap of 0.003 flickers at assembly scale.
PCB_LOOK_SILK = (0.984, 0.984, 0.984, 1)
PCB_LOOK_SILK_BOTTOM = (0.31, 0.486, 0.412, 1)


def pcb_look_geometry():
    """[board, components, silkscreen top, silkscreen bottom] as one compound, in the STEP's own
    frame (KiCad x, y flipped; z from the board's underside). Built once, then from the shape cache (cached)."""
    if not PCB_LOOK_STEP.exists():
        raise SystemExit(f"the board's STEP is missing: {PCB_LOOK_STEP} (the Dutchman export, scb-7b5c)")
    s = import_step(str(PCB_LOOK_STEP))
    kids = {c.label: c for c in s.children}
    board, top, layers = kids["revA_board"], kids["revA_components_top"], kids["revA_layers"]
    if len(top.children) != PCB["look"]["components"]:
        raise SystemExit(f"the board's STEP has {len(top.children)} components, pcb_reva.json {PCB['look']['components']}")
    lay = {c.label: c for c in layers.children}
    body = {k: p["body"] for p in PCB["parts"] for k in p["look"]["nodes"]}
    return Compound(children=[Compound(children=[pcb_look_board(board)]),
                              Compound(children=[pcb_look_part(Compound(children=list(c.solids()) or [c]), body.get(k, ""))
                                                 for k, c in enumerate(top.children)]),
                              Compound(children=list(lay["revA_silkscreen_top-0"].faces())),
                              Compound(children=list(lay["revA_silkscreen_bottom-0"].faces()))])


def pcb_look_board(board):
    """The bare board with its vias filled (scb-xoma): holes under PCB_LOOK_HOLE_MIN go, the
    pins' and mounting holes stay. Its top face's outline and kept holes, down its thickness."""
    if len(board.solids()) != 1:
        raise SystemExit(f"the board's STEP board has {len(board.solids())} solids, not 1")
    bb = board.bounding_box()
    top = max((f for f in board.faces() if f.geom_type == GeomType.PLANE and f.normal_at().Z > 0.9),
              key=lambda f: f.area)
    if abs(top.center().Z - bb.max.Z) > 1e-3:
        raise SystemExit(f"the board's top face is at z {top.center().Z:.3f}, its top {bb.max.Z:.3f}")
    keep = [w for w in top.inner_wires()
            if max(w.bounding_box().size.X, w.bounding_box().size.Y) >= P.PCB_LOOK_HOLE_MIN]
    return extrude(Face(top.outer_wire(), keep), amount=-(bb.max.Z - bb.min.Z))


def pcb_look_part(c, body):
    """A part as the look draws it (scb-xoma): an electrolytic as a plain cylinder; a part whose
    box is under PCB_LOOK_BOX_VOL mm3, or drawn in more than PCB_LOOK_BOX_FACES faces, as its box
    from the board's top up (its pins under the board left out: the checks use ref_pcb's boxes);
    anything else as drawn."""
    z = c.bounding_box()
    lo = max(z.min.Z, P.PCB_T)
    if body.startswith("CP_Elec"):
        return Pos(z.center().X, z.center().Y, (lo + z.max.Z) / 2) * Cylinder(min(z.size.X, z.size.Y) / 2, z.max.Z - lo)
    if z.size.X * z.size.Y * z.size.Z < P.PCB_LOOK_BOX_VOL or len(c.faces()) > P.PCB_LOOK_BOX_FACES:
        return Pos(z.center().X, z.center().Y, (lo + z.max.Z) / 2) * Box(z.size.X, z.size.Y, z.max.Z - lo)
    return c


def ref_pcb_look():
    """The RevA board as drawn from its KiCad file: the purple mask, the white silkscreen with the
    logo, and every part's real body, each named as ref_pcb()'s, so Plynth lists them alike. The
    pins under the board are the parts' own, so there are no PCB_PIN_FIELDS boxes here."""
    board, comps, silk_t, silk_b = list(cached("pcb_look", pcb_look_geometry))
    place = Pos(-PCB["look"]["cx"], P.PCB_OFFSET_Y + PCB["look"]["cy"], BOARD_Z)
    comps = list(comps)
    out = []
    b = list(board)
    b = b[0] if len(b) == 1 else Compound(children=b)
    b = place * b
    b.label, b.color = "PCB RevA board", Color(*PCB_LOOK_MASK)
    out.append(b)
    for p in PCB["parts"]:
        nodes = [place * comps[k] for k in p["look"]["nodes"]]
        sh = nodes[0] if len(nodes) == 1 else Compound(children=nodes)
        sh.label = f"PCB RevA {p['ref']} {p['body']}"
        c = p["look"]["colour"]
        sh.color = Color(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)), 1) if c else Color(*COLOURS["comp"])
        out.append(sh)
    # Position the ink faces relative to the mask, without adding solids to the board.
    for name, sk, col, z in (
            ("silkscreen top", silk_t, PCB_LOOK_SILK, BOARD_TOP + PCB_LOOK_SILK_GAP),
            ("silkscreen bottom", silk_b, PCB_LOOK_SILK_BOTTOM, BOARD_Z - PCB_LOOK_SILK_GAP)):
        sk = place * sk
        sk = sk.moved(Pos(0, 0, z - sk.bounding_box().center().Z))
        sk.label, sk.color = f"PCB RevA {name}", Color(*col)
        out.append(sk)
    return out


def pin_field(f, grow, z0, h):
    """A connector's pins under the board (PCB_PIN_FIELDS), as the rounded box
    round its pads, grown by grow, from z0 up h. World frame."""
    x0, y0, x1, y1, r = f
    r += grow
    (x0, y0), (x1, y1) = pcb_xy(x0, y0), pcb_xy(x1, y1)
    s = Box(x1 - x0 + 2 * r, y1 - y0, h) if y1 > y0 else None
    if x1 > x0:
        b = Box(x1 - x0, y1 - y0 + 2 * r, h)
        s = b if s is None else s + b
    s = s.moved(Pos((x0 + x1) / 2, (y0 + y1) / 2, z0 + h / 2)) if s is not None else None
    for x in {x0, x1}:
        for y in {y0, y1}:
            c = Cylinder(r, h).moved(Pos(x, y, z0 + h / 2))
            s = c if s is None else s + c
    return s
