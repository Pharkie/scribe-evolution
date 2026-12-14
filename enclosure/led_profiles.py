"""Four upright sections of the front of the base. Run via enclosure/py."""
import json
import math
import shutil
import subprocess

import trimesh
from build123d import (Box, Color, Compound, Ellipse, Plane, Polyline, Pos,
                       export_gltf, export_step, export_stl, extrude, loft, make_face)

import model as m
from model import P
import slicecheck

OUT = m.OUT / "led-profiles"
FLOOR = P.LED_BAND_Z[0]
CENTRE = FLOOR + P.LED_STRIP_W / 2
TOP = FLOOR + P.LED_STRIP_W
HEIGHT = 18.0
PLA = dict(material="PLA", colour="white")
# letter, additional setback, relief at LED centre, X/Y plate centres
CASES = [("A", 0, 0, 88, 150), ("B", 0, 0, 168, 150),
         ("C", 1.2, 0, 88, 106), ("D", 1.2, 1.2, 168, 106)]


def section(z, inset, ref=None):
    a, b = m.ell_ab(z if ref is None else ref)
    return Plane.XY.offset(z) * Ellipse(a - inset, b - inset)


def skin(rows):
    return loft([section(*row) for row in rows], ruled=True)


def sample(letter, extra, relief):
    # All cuts use the same sector of the sampled RevA ellipse. Arc ~60 mm.
    angle = P.TEST_LED_ARC / (2 * (m.ell_ab(CENTRE)[0] - m.WALL))
    half = 80 * math.tan(angle)
    wedge = extrude(Plane.XY.offset(-2) * make_face(
        Polyline((0, 0), (half, 80), (-half, 80), close=True)), HEIGHT + 4)
    zs = [z for z, _, _ in P.BASE_ELLIPSES if z <= HEIGHT]
    shell = m.ell_loft(zs, ruled=True) & wedge
    underside = FLOOR - 1.2
    if letter == "A":
        lip = FLOOR + P.LED_LIP
        start = underside - (m.LED_W_THICK - m.WALL)
        inner = skin([(-1, m.WALL), (0, m.WALL), (2.05, m.WALL), (4, m.WALL),
                      (start, m.WALL), (underside, m.LED_W_THICK),
                      (lip, m.LED_W_THICK), (HEIGHT+1, m.LED_W_THICK)])
        window = skin([(z, m.WALL) for z in [FLOOR, 12, 14, 16, HEIGHT+1]])
        stop = skin([(z, m.WALL + P.LED_STRIP_T + P.LED_CHANNEL_FIT)
                     for z in [FLOOR-1, 10, 12, lip]])
    else:
        # Upright backing rather than a strip forced to follow the wall taper.
        # 0.7 total fit. Stiffen the inner lip and bevel its entry.
        lip = FLOOR + 3
        face = m.WALL + extra
        back = face + P.LED_STRIP_T + .7
        inside = back + 1.4
        # Keep support slope under 0.8 horizontal per mm of rise, measured
        # in the bed frame rather than relative to the already tilted wall.
        inner = skin([(-1, inside-6.9, CENTRE), (0, inside-6.9, CENTRE),
                      (underside, inside, CENTRE), (HEIGHT+1, inside, CENTRE)])
        stop = skin([(FLOOR-1, back, CENTRE), (lip-.4, back, CENTRE),
                     (lip, back+.4, CENTRE)])
        # Rounded toe and shoulder on the light side. No undercut in the
        # 3.3 mm insertion envelope. D recesses the centre of C's wall,
        # retaining the same upper and lower lands and backstop.
        rows = [(FLOOR, face+.4, CENTRE), (FLOOR+.12, face+.14, CENTRE),
                (FLOOR+.4, face, CENTRE)]
        if relief:
            rows += [(FLOOR+.7, face, CENTRE), (FLOOR+2.1, face-relief, CENTRE),
                     (TOP-2.1, face-relief, CENTRE), (TOP-.7, face, CENTRE)]
        rows += [(TOP-.4, face, CENTRE), (TOP-.12, face-.14, CENTRE),
                 (TOP, face-.4, CENTRE), (HEIGHT+1, face-.4, CENTRE)]
        window = skin(rows)
    part = (shell - inner) - (window - stop)
    # Open ends so the real uncut strip can be slid along the arc.
    # Label the inner foot, outside the diffuser and the light path.
    y = m.ell_ab(0)[1] - m.WALL if letter == "A" else m.ell_ab(CENTRE)[1] - inside + 6.9
    foot = Pos(0, y-7, 1) * Box(12, 17, 2)
    part = m.test_label("profile_"+letter, part + foot, letter, 6,
                        (0, y-11.5, 2), (1, 0, 0), (0, 0, 1), deep=.6)
    # Keep the full label visible in plan, including past the shelf.
    sight = Pos(0, y-11.5, 11) * Box(7, 6, 17)
    if m.vol(part & sight) > .001:
        raise ValueError(letter + " hidden label")
    if not part.is_valid or len(part.solids()) != 1:
        raise ValueError(letter + " invalid solid")
    if letter != "A":
        # A full rectangular strip is stricter than the real rounded face.
        # Leave 0.2 at the flat back. Sweep vertically through the mouth.
        gauge = (skin([(z, back-.2-P.LED_STRIP_T, CENTRE) for z in (FLOOR+.01, HEIGHT+1)]) -
                 skin([(z, back-.2, CENTRE) for z in (FLOOR-1, HEIGHT+2)]))
        if m.vol(part & gauge) > .001:
            raise ValueError(letter + " obstructed insertion")
    return m.laid(part)


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    prints, positions, shapes = [], [], []
    for letter, extra, relief, x, y in CASES:
        name = "channel_" + letter
        solid = sample(letter, extra, relief)
        stl = OUT / (name + ".stl")
        tol, angle = P.PRINT_MESH
        m.mesh_afresh(solid, tol, angle)
        export_stl(solid, str(stl), tolerance=tol, angular_tolerance=angle)
        mesh = trimesh.load(str(stl))
        if not mesh.is_volume or mesh.body_count != 1:
            raise ValueError(name + " not a single printable volume")
        mesh.export(str(stl.with_suffix(".3mf")))
        issues = slicecheck.check_object([mesh.triangles]) + slicecheck.thin_walls(mesh.triangles)
        print(name, mesh.extents, mesh.volume, issues[:3], flush=True)
        if issues:
            raise ValueError(name + " slice geometry")
        placed = solid.moved(Pos(x-128, y-128, 0))
        placed.label, placed.color = name, Color(.97, .96, .92)
        shapes.append(placed)
        prints.append(dict(name=name, label="LED channel "+letter, file=name+".3mf", filament=PLA))
        positions.append(dict(print=name, x=x, y=y, rot=0))
    group = Compound(label="LED comparisons", children=shapes)
    export_step(group, str(OUT / "profiles.step"))
    export_gltf(group, str(OUT / "assembly.glb"), binary=True)
    shutil.copy2(m.HERE / "plynth.json", OUT / "plynth.json")
    viewer = dict(title="Scribe Evolution LED comparison", prints=prints,
                  plates=[dict(name="LED profiles", parts=positions)])
    (OUT / "viewer.json").write_text(json.dumps(viewer, indent=2)+"\n")
    result = json.loads(subprocess.check_output(["plynth", "plates", str(OUT), "--json"]))
    (OUT / "report.json").write_text(json.dumps(result, indent=2))
    if result["errors"] or result["unplaced"] or len(result["plates"]) != 1:
        raise ValueError((result["errors"], result["unplaced"]))
    plate, = result["plates"]
    sliced = plate["slice"]
    if sorted(p["name"] for p in plate["parts"]) != sorted(p["name"] for p in prints):
        raise ValueError("Missing or duplicate profile")
    if plate["warnings"] or sliced["warnings"]:
        raise ValueError((plate["warnings"], sliced["warnings"]))
    print(plate["file"], sliced["seconds"], sliced["filaments"])


if __name__ == "__main__":
    build()
