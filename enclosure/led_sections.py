"""Three cutaways of the production parts in Plynth. Run after model.py."""
from pathlib import Path
import json
from build123d import Box, Color, Compound, Pos, Rot, export_gltf, extrude
import model as m
from cad_base import base_tape
from cad_head import head_loop
from cad_samples import engraving

OUT = Path(__file__).parent / "out" / "led-sections"


def sections():
    # Each cut has the lens on the left and the entry above or towards us.
    # Keep 4 mm behind the cut so the parts can also be inspected in orbit.
    strip_z = m.P.LED_BAND_Z[0] + m.P.LED_STRIP_W / 2
    _, radius = m.ell_ab(strip_z)
    (cx, _, cz), (_, _, h) = m.head_box()
    head_top = cz + h / 2 - m.P.HEAD_WALL
    front, back = m.stem_halves()
    for title, x, frame, pieces, tape in [
        ("Base", -17, Rot(0, 0, 90)*Pos(0, -(radius - m.P.LED_F_COVER), -strip_z),
         [m.base()[0]], base_tape()),
        ("Stem", 0, Rot(90, 0, 0)*Rot(0, 0, 90)*Pos(0, -m.led_stem_section()[2], -80),
         [front, back], m.led_stem_strip()),
        ("Head", 17, Rot(0, 0, 90)*Rot(-90, 0, 0)*Pos(-cx, -m.led_y(), -head_top),
         [m.head_local()[0]], head_loop()),
    ]:
        children = []
        clip = Box(12, 4, 14).moved(Pos(.5, 2, 0))
        for i, part in enumerate(pieces + [tape]):
            cut = part.moved(frame) & clip
            if not cut or not cut.is_valid or cut.volume < 1:
                raise ValueError(f"Missing or invalid {title} section {i}")
            cut = cut.moved(Pos(x, 0, 0))
            cut.color = Color(*((1., .44, .04) if part is tape else
                                (.52, .72, .82) if i else (.92, .93, .9)))
            cut.label = title + (" strip" if part is tape else " backing" if i else " seat")
            children.append(cut)
        label = extrude(engraving(title, 1.9), .25).moved(Rot(90, 0, 0)).moved(Pos(x, 0, -9))
        label.label = title + " label"
        label.color = Color(.36, .74, .8)
        yield Compound(children=children + [label], label=title)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    parts = Compound(children=list(sections()), label="F")
    export_gltf(parts, str(OUT / "assembly.glb"), binary=True, linear_deflection=.01)
    (OUT / "viewer.json").write_text(json.dumps({
        "title": "Scribe Evolution · F — 5 × 2.6 mm LED strip",
        "storage_prefix": "scribe-led-f", "home": {"view": [0, -1, 0], "ortho": True},
    }))
