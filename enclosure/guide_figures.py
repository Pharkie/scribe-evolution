"""Render the production enclosure and hardware in their CAD assembly frames."""
import json
import numpy as np
from build123d import Box, Pos
from PIL import Image, ImageDraw

import howto
import model as m

ORANGE = howto.PIECE_RGB[1]
SHELL = (.80, .85, .9)
COLOURS = {"J8": (.07, .68, .73), "J9": (.38, .36, .92), "J2": (.94, .34, .53)}


def mesh(part, colour):
    vertices, faces = part.tessellate(.04, .14)
    return np.array([tuple(v) for v in vertices]), np.asarray(faces), colour


def top(folder, name, meshes, points, size):
    image, view, _ = howto.render(meshes, (0, 0, 1), size, size, ss=1, pad=12)
    image.save(folder / (name + ".png"))
    return {k: (view.project((*xy, 0))[0, :2] / size).tolist() for k, xy in points.items()}


def board(folder):
    meshes, points = [], {}
    for part in m.ref_pcb():
        ref = part.label.split()[2]
        if ref == "pins":
            continue
        colour = (.44, .22, .55) if ref == "board" else (.57, .56, .63)
        if ref in m.PLUGS:
            x, y, _, u, v, _ = m.pcb_box(ref)
            points[ref] = ((x + u) / 2, (y + v) / 2)
            colour = (1., .98, .88)
        elif ref in ("J1", "J12"):
            colour = (.84, .87, .9)
        meshes.append(mesh(part, colour))
    if points.keys() != m.PLUGS.keys():
        raise ValueError("Header missing from board view")
    return top(folder, "board", meshes, points, 1080)


def stem(folder):
    # A thin slab through the straight section avoids seeing distant parts
    # through the open jaws. Separate H1 with its strip along the seam axis.
    cut = Box(32, 32, .6).moved(Pos(0, 0, 80))
    h1, h2 = m.stem_halves()
    shift = Pos(0, 2, 0)
    meshes = [mesh((h1 & cut).moved(shift), SHELL), mesh(h2 & cut, SHELL),
              mesh((m.led_stem_strip() & cut).moved(shift), (1., .84, .19))]
    points = {}
    for i, (_, group) in enumerate(m.bore_leads()):
        for wire in (group & cut).solids():
            centre = wire.bounding_box().center()
            ref = "J2" if i else ("J8" if centre.X < 0 else "J9")
            meshes.append(mesh(wire, COLOURS[ref]))
            points.setdefault(ref, []).append([centre.X, centre.Y])
    for ref in COLOURS:
        if len(points[ref]) != m.PLUGS[ref][1]:
            raise ValueError(f"Wrong wire count for {ref}")
    return top(folder, "stem", meshes, {k: np.mean(v, axis=0) for k, v in points.items()}, 1080)


INK = (.22, .29, .39)
TEAL = (.14, .70, .69)
GOLD = (1., .79, .10)
PURPLE = (.48, .28, .65)
FRONT = (-.70, 1., .48)
REAR = (.58, -1., .60)


def shifted(group, delta):
    return [(v + delta, f, colour) for v, f, colour in group]


def fitting(group, delta):
    """Highlight only the moving printed pieces, leaving their hardware in colour."""
    return shifted([(v, f, ORANGE if colour == SHELL else colour)
                    for v, f, colour in group], delta)


def item(solid, colour=SHELL):
    return [mesh(solid, colour)]


def scenes(folder):
    """Push arrows use model-space vectors. Attach leaders to visible pixels."""
    views = {}

    def draw(name, view, groups, pushes=(), size=(900, 560)):
        parts, labels = [], []
        for label, group in groups:
            labels.extend([label] * len(group))
            parts.extend(group)
        w, h = size
        image, cam, ids = howto.render(parts, view, w, h, ss=1, pad=28)
        if name == "loop":
            # Project the concealed strip through the shell with the same camera.
            fit = np.vstack([v for v, _, _ in parts])
            tape, _, mask = howto.render(loop, view, w, h, ss=1, pad=28, fit=fit)
            pixels = np.asarray(image).copy()
            pixels[mask >= 0] = np.asarray(tape)[mask >= 0]
            image = Image.fromarray(pixels)
        marks = {}
        for label in dict.fromkeys(labels):
            if not label:
                continue
            y, x = np.where(np.isin(ids, [i for i, k in enumerate(labels) if k == label]))
            if not len(x):
                raise ValueError(f"{label} hidden in {name}")
            # Median visible point, snapped to a surface of this part.
            idx = np.argmin((x - np.median(x))**2 + (y - np.median(y))**2)
            # Joint tags describe the mating end, even on a long stem.
            if label in ("F1", "G1", "G2"):
                edge = np.percentile(y, 3 if label.endswith("1") else 97)
                idx = np.argmin((x - w/2)**2 + 5*(y - edge)**2)
            if name == "switch":
                u, v = {"MX": (.69, .31), "2U": (.72, .57), "C1": (.28, .72)}[label]
                idx = np.argmin((x-u*w)**2 + (y-v*h)**2)
            if name == "rails":
                # one bracket and the other side's screw, far enough apart for both tags
                u, v = {"L": (.22, .45), "S": (.42, .90)}[label]
                idx = np.argmin((x-u*w)**2 + (y-v*h)**2)
            if name == "foot":
                # Label the collar and stem either side of the push arrow.
                idx = np.argmin((x - w/2 - (23 if label == "F2" else -23))**2 +
                                (y - h*(.60 if label == "F2" else .72))**2)
            marks[label] = [float(x[idx]/w), float(y[idx]/h)]
        dr = ImageDraw.Draw(image)
        for start, end in pushes:
            a, b = cam.project([start, end])[:, :2]
            howto.arrow(dr, a, b, rgb=(255, 255, 255), width=20, head=41)
            howto.arrow(dr, a, b, width=13, head=32)
        image.save(folder / (name + ".png"))
        views[name] = dict(size=size, marks=marks)
        print("Rendered", name, flush=True)

    shell, lid, plate = item(m.base()[0]), item(m.lid()[0]), item(m.plate()[0])
    feet = item(m.lid_hardware()[0], TEAL)
    board_parts = m.ref_pcb()
    pcb = item(board_parts[0], PURPLE) + [
        mesh(p, (.94, .93, .85) if p.label.split()[2] in m.PLUGS else (.40, .42, .50))
        for p in board_parts[1:] if "pins" not in p.label]
    keys = [mesh(s, SHELL) for s in m.caps()]
    hardware = m.switch_dummies()
    switches = [mesh(s, INK) for s in hardware[::2]]
    stabilisers = [mesh(s, TEAL) for s in hardware[1::2]]
    strip, riser, loop, link = [item(part, GOLD) for part in m.led_path()]
    front, back = m.stem_halves()
    h1, h2 = item(front), item(back)
    body, lid_top = m.head()
    head, cover = item(body), item(lid_top)
    button, lead, plug = m.head_rocker_parts()
    rocker = item(button, COLOURS["J2"])
    pair = item(lead, COLOURS["J2"]) + item(plug, PURPLE)
    mechanism, bezel, feed, screw, bracket, sockets, outlet = m.ref_printer()
    printer = [mesh(p, tuple(p.color)[:3]) for p in (mechanism, bezel, feed, outlet)]
    screws, brackets = item(screw, (.68, .73, .79)), item(bracket, TEAL)
    separated = []
    for v, f, colour in keys:
        radial = v.mean(axis=0)
        radial[2] = 0
        separated.append((v + radial * (11 / np.linalg.norm(radial)), f, colour))
    base = shell + lid + feet + plate + keys
    pole = h1 + h2
    # Face the set along its radial axis so the two stabilisers flank the switch.
    mx_view = tuple((m.cap_frame(0) * Pos(0, -1, .38)).position)
    # Single parts share the same meshes as the assembly diagrams.
    for code, parts, direction in [
        ("bottom", lid, REAR), ("shell", shell, REAR), ("plate", plate, REAR),
        ("keys", separated, REAR), ("halves", shifted(h1, (0, 24, 0))+h2, (-1, .1, .5)),
        ("housing", head, FRONT), ("cover", cover, REAR), ("pcb", pcb, REAR),
        ("mx", switches[:1] + stabilisers[:1], mx_view), ("rocker", rocker, (1,-1,-.6)),
        ("printer", printer + brackets + screws, FRONT), ("clamps", screws + brackets, (1,-.6,.5))]:
        draw("part-"+code, direction, [("", parts)], size=(420, 315))
    complete = base + pole + head + cover + printer + rocker
    # A short paper tail through the reference slot identifies the paper exit.
    (_, cy, _), (_, depth, _) = m.head_box()
    end = cy + depth/2 + m.P.PRN_BEZEL_T
    z = m.prn_z() + m.P.PRN_BODY[1]/2 - m.P.PRN_TEAR[1]
    paper = Box(m.P.PAPER_W, 16, .18).moved(Pos(0, end+7.9, z)).moved(m.TILT)
    draw("desk", FRONT, [("", complete + item(paper, (.97, .98, 1.)))], size=(660, 1050))
    draw("feet", (.15, -.35, -1), [("B1", lid), ("", feet)])
    draw("mount", (.4,-1,.52), [("B1", lid), ("PCB", shifted(pcb, (0,0,34)))],
         [((-30,-17,34), (-30,-17,10)), ((30,-17,34), (30,-17,10))])
    draw("bottom", REAR, [("B2", shell), ("B1", fitting(lid+pcb, (0,0,-46)))],
         [((0,-48,-39), (0,-48,-5))])
    draw("ring", (.12,-.7,1), [("B2", shell), ("LED", shifted(strip,(0,0,35)))],
         [((-32,20,43),(-32,20,20)), ((32,20,43),(32,20,20))])
    draw("switch", (.25,-1,1), [("C1",plate), ("MX",shifted(switches,(0,0,29))),
         ("2U",shifted(stabilisers,(0,0,18)))], [((0,-31,52),(0,-31,30))])
    draw("wired", (0,-.01,1), [("",shell+pcb+strip+link), ("", [mesh(w, TEAL)
         for _, ref, w in m.lead_solids() if ref in m.KEY_PLUG])])
    draw("close", (.45,-1,.50), [("C2", shell+lid), ("C1",fitting(plate+switches+stabilisers,(0,0,47)))],
         [((0,-41,63),(0,-41,30))])
    draw("seam", (1,-.22,.32), [("H1",fitting(h1+riser,(0,48,0))), ("H2",h2)],
         [((0,41,z),(0,10,z)) for z in (58,103)])
    # Both of the next two draw the stem cut short, or they would shrink to fit it all.
    short = [mesh(h & Box(60, 60, 70).moved(Pos(0, 0, 35)), SHELL) for h in (front, back)]
    # From the key's side, where both F arrows are. The caps go on after the stem.
    draw("foot", (1,.55,.38), [("",shell+lid+feet+switches+stabilisers), ("F1",plate), ("F2",fitting(short,(0,0,34)))],
         [((14,14,72),(14,14,50))])
    draw("keyfit", REAR, [("", shell+plate+switches+stabilisers+short+fitting(keys[1:],(0,0,30))),
         ("K",fitting(keys[:1],(0,0,30)))],
         [((-22,-29,56),(-22,-29,31)), ((24,-25,56),(24,-25,31))])
    # The rocker hangs 33 below the pod on its wires until the last row (scb-2l3s).
    hung = shifted(rocker, (0,0,-33))
    draw("button", (.65,-1,-.85), [("A2",head), ("J2",hung)])
    draw("join", (.9,1,.32), [("G1",pole), ("G2",fitting(head+hung,(0,-8,49)))],
         [((0,-6,m.HEAD_Z0+46),(0,-3,m.HEAD_Z0+15))])
    draw("loop", (.06,-1,-.12), [("LED",loop), ("",head+hung)])
    draw("harness", (-.24,-1,.12), [("",head+loop+hung), ("J2",pair)])
    draw("clip", (.65,-1,-.85), [("A2",head), ("J2",hung)],
         [((0,-23,m.HEAD_Z0-24),(0,-23,m.HEAD_Z0-3))])
    # The two estimated plug envelopes identify the socket locations only.
    data, power = sorted(sockets.solids(), key=lambda solid: solid.center().X)
    assert data.center().X < 0 < power.center().X
    draw("ports", (.52,-1,-.08), [("",printer+screws), ("L",brackets), ("J8",item(data, COLOURS["J8"])),
         ("J9",item(power, COLOURS["J9"]))])
    draw("insert", (-1,.7,.34), [("A2",head), ("P",shifted(printer,(0,95,0)))],
         [((0,100,m.HEAD_Z0+44),(0,55,m.HEAD_Z0+44))])
    # Remove the shell for a clear view down the two side grooves.
    draw("rails", (1,-.75,.38), [("",printer), ("L",shifted(brackets,(0,-56,-10))),
         ("S",shifted(screws,(0,-74,-10)))])
    draw("clamp", (.24,-1,.04), [("",head+printer+brackets+screws),
         ("PH1",item(m.screwdriver_look(1).moved(m.TILT), PURPLE))])
    draw("back", (1,-.85,.32), [("A2",head+printer), ("A1",fitting(cover,(0,-60,-11)))],
         [((0,-71,m.HEAD_Z0+40),(0,-34,m.HEAD_Z0+46))])
    return views


def generate(folder):
    folder.mkdir(exist_ok=True, parents=True)
    keys = {ref: tuple((m.cap_frame(k) * Pos(0, m.P.SW_R, 0)).position)[:2]
            for k, ref in enumerate(m.KEY_PLUG)}
    info = dict(views=scenes(folder), board=board(folder), stem=stem(folder),
                caps=top(folder, "caps", [mesh(c, SHELL) for c in m.caps()], keys, 720),
                keys=m.KEY_PLUG, plugs={k: v[:2] for k, v in m.PLUGS.items()},
                cuts={k: v[0] for k, v in m.lead_cut_list().items()}, mouth=m.JAW_MOUTH, diameter=m.P.WIRE_OD, colours=COLOURS)
    (folder / "figures.json").write_text(json.dumps(info, indent=2))
