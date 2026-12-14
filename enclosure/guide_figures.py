"""Illustrate the same mated solids, labels and push directions as the joint sheets."""
import json
import numpy as np
from build123d import Box, Pos
from PIL import ImageDraw

import cad_samples as samples
import howto
import model as m

ORANGE, GREY = howto.PIECE_RGB[1], howto.PIECE_RGB[2]
COLOURS = {"J8": (.07, .68, .73), "J9": (.38, .36, .92), "J2": (.94, .34, .53)}


def mesh(part, colour):
    vertices, faces = part.tessellate(.04, .14)
    return np.array([tuple(v) for v in vertices]), np.asarray(faces), colour


def joint(folder, key, pieces):
    parts, tags, push = [], [], None
    for i, (name, _, shape, pull) in enumerate(pieces):
        pull = np.array(pull, float)
        colour = howto.REAL_RGB
        if name:
            lab, at, _, _ = samples.TEST_LABELS[name][0]
            colour = howto.PIECE_RGB[1 + (int(lab[1:]) - 1) % 3]
            tags.append((lab, colour, np.array(tuple(at)), pull, i))
        v, f, colour = mesh(shape, colour)
        if np.linalg.norm(pull):
            centre = (v.min(0) + v.max(0)) / 2
            push = centre + .85 * pull, centre + .2 * pull
        parts.append((v, f, colour, pull))
    fit = np.vstack([np.vstack((v, v + p)) for v, _, _, p in parts])
    labels = {}
    for state, k in (("apart", 1), ("home", 0)):
        image, view, ids = howto.render([(v + k*p, f, rgb) for v, f, rgb, p in parts],
                                        samples.howto_view(key), 620, 440, fit=fit, pad=30)
        if k and push:
            howto.arrow(ImageDraw.Draw(image), *(view.project(pt)[0, :2] for pt in push),
                        width=10, head=30)
        for lab, _, at, p, i in tags:
            if not howto.seen(ids, view, at + k*p, i):
                raise ValueError(f"{lab} hidden in {state}")
            if k:
                labels[lab] = view.project(at + p)[0, :2].tolist()
        image.save(folder / f"{key}-{state}.png")
    return labels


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
    meshes = [mesh((h1 & cut).moved(shift), ORANGE), mesh(h2 & cut, GREY),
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


def generate(folder):
    folder.mkdir(exist_ok=True, parents=True)
    m.test_print()
    labels = {}
    for key in "DEBCHFGA":
        labels[key] = joint(folder, key, samples.TEST_MATED[key])
        print("Rendered joint", key, flush=True)
    caps = m.caps()
    keys = {ref: tuple((m.cap_frame(k) * Pos(0, m.P.SW_R, 0)).position)[:2]
            for k, ref in enumerate(m.KEY_PLUG)}
    info = dict(joints=labels, board=board(folder), stem=stem(folder),
                caps=top(folder, "caps", [mesh(c, (.82, .87, .92)) for c in caps], keys, 720),
                keys=m.KEY_PLUG, plugs={k: v[:2] for k, v in m.PLUGS.items()},
                mouth=m.JAW_MOUTH, diameter=m.P.WIRE_OD, colours=COLOURS)
    (folder / "figures.json").write_text(json.dumps(info, indent=2))
