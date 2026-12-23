"""Scribe Evolution enclosure — rocker."""
from __future__ import annotations

import params as P
import math
from build123d import (
    Box, Circle, Cylinder, FilletPolyline, Plane, Polyline, Pos, RectangleRounded, Rot, extrude, loft, make_face, sweep,
)
from cad_common import HEAD_Z0, TILT, named
from cad_head import HEAD_ASSEMBLY, head_inner, led_loop_gap, led_y, led_z_twist
from cad_joints import bundle_d
from cad_printer import head_box
from cad_stem import led_link_points
from cad_wiring import BORE_REST_Z, LEAD_AT, LEAD_ROUTES, LEAD_SERVICE, lead_paths


def rocker_at():
    """Panel centre under the rear curve, behind the stem, in the head frame."""
    x, y = P.ROCKER_FLOOR_AT
    return x, y, HEAD_Z0 - P.ROCKER_POD


def rocker_pod():
    """Rear saddle. The small flat sits just below the floor tangent.
    Grow the cheeks into the HEAD_R round, keeping the leading edge printable
    front down. The rear edge runs into the shell below the lid seam."""
    x, y, z = rocker_at()
    (bw, bh), (fw, fh), _ = rocker_dims()
    t = P.ROCKER_CLIP_ROOM + P.ROCKER_POD_WALL
    w, h = bw + fw + 2*t, bh + fh + 2*t
    sections = [Pos(x,y+shift,z+dz) * RectangleRounded(w+2*side,h+2*grow,r)
                for dz,side,grow,shift,r in [(0,0,0,0,3.6), (1,1,0.6,0.4,4.5),
                                             (4,3.5,1.8,1.1,6), (10,6,3,2,7)]]
    # Its leading edge stops ROCKER_PAD_MARGIN past the bezel, 45 degrees up to the floor's
    # outside, so the stem's flare keeps its 1.0 (scb-o7h4); over that it is inside the floor.
    y_f = y + rocker_dims()[2][1] / 2 + P.ROCKER_PAD_MARGIN
    prof = [(0, y_f - 1, z - 1), (0, y_f + P.ROCKER_POD, HEAD_Z0), (0, y_f + P.ROCKER_POD, HEAD_Z0 + P.HEAD_WALL),
            (0, y_f + 30, HEAD_Z0 + P.HEAD_WALL), (0, y_f + 30, z - 1)]
    lead = extrude(make_face(Polyline(*prof, close=True)), amount=60, both=True, dir=(1, 0, 0))
    return loft(sections, ruled=True) - head_inner() - lead


def head_rocker_cuts():
    """The proven panel opening with clip clearance through the curved back."""
    x, y, z = rocker_at()
    t = P.ROCKER_PANEL
    (bw,bh), (fw,fh), _ = rocker_dims()
    c = P.ROCKER_CLIP_ROOM
    hole = Box(bw+fw,bh+fh,t+2).moved(Pos(x,y,z+t/2))
    depth = P.ROCKER_DEPTH
    # Split the rear bridge into two printable steps. Keep full relief
    # for the first 5 mm inside the panel, then step in by 0.9 mm.
    step, inset = 5.0, 0.9
    room = Box(bw+fw+2*c,bh+fh+2*c,step).moved(Pos(x,y,z+t+step/2))
    room += Box(bw+fw+2*c,bh+fh+2*c-inset,depth-step).moved(
        Pos(x,y+inset/2,z+t+(step+depth)/2))
    return hole + room


def head_rocker():
    """The rocker in place (stage 22): its body up through the panel and
    ROCKER_DEPTH over it, tabs and all, and its bezel and paddle
    ROCKER_BEZEL_T under the pad. (body, bezel), head frame."""
    x, y, z = rocker_at()
    (bw, bh), _, (zw, zh) = rocker_dims()
    deep = P.ROCKER_PANEL + P.ROCKER_DEPTH
    body = Box(bw, bh, deep).moved(Pos(x, y, z + deep / 2))
    bezel = Box(zw, zh, P.ROCKER_BEZEL_T).moved(Pos(x, y, z - P.ROCKER_BEZEL_T / 2))
    return body, bezel


def rocker_dims():
    """Body, fit and bezel sizes in the mounted orientation, each (x, y)."""
    out = []
    for v in (P.ROCKER_BODY, P.ROCKER_FIT, P.ROCKER_BEZEL):
        out.append((v[1], v[0]) if P.ROCKER_TURNED else tuple(v))
    return out


def rocker_handover():
    """Where the rocker's wires (J2's two) leave the stem: their middle at the
    top spigot's face (LEAD_AT["rocker"]). Head frame (x, y, z)."""
    x, y = LEAD_AT["rocker"]
    return x, y, HEAD_Z0 + P.STEM_SPIGOT_L


def rocker_lead_path():
    """Back beside the switch's body in the band under the printer
    (ROCKER_LANE), up behind the hairpin's guide and across the rear cavity
    through the inline connector, then up and back over it (ROCKER_RETURN_Z)
    and down onto the switch's tabs (scb-o7h4: until then it returned behind
    the connector, which took 11 more depth)."""
    hx,hy = LEAD_AT["rocker"]
    px,py,pz = P.ROCKER_PLUG
    x,y,z = rocker_at()
    high = HEAD_Z0+pz
    zb = HEAD_Z0+P.LED_UNDER_Z
    over = HEAD_Z0+P.ROCKER_RETURN_Z
    lx,ly = P.ROCKER_LANE
    turn = px+P.XH_PLUG_L+P.WIRE_BEND_MIN+0.5
    return [(hx,hy,HEAD_Z0+1),(hx,hy,zb),(lx,ly,zb),(lx,py,zb),(lx,py,high),
            (turn,py,high),(turn,py,over),(x,y,over),
            (x,y,z+P.ROCKER_PANEL+P.ROCKER_DEPTH)]


def rocker_lead_lengths():
    """Lengths to each end of the mated connector along the rounded route."""
    pts = rocker_lead_path()
    px,py,pz = P.ROCKER_PLUG
    up = FilletPolyline(*pts[:5], (px,py,HEAD_Z0+pz), radius=P.WIRE_BEND_MIN).length
    return up, FilletPolyline(*pts,radius=P.WIRE_BEND_MIN).length-up-P.XH_PLUG_L


def lead_cut_list():
    """Each lead's whole cut length, from the model's own paths (scb-m2g1):
    {name: (cut, [(part, mm), ...])}, the cut rounded up to a whole mm. A
    group's leads are cut to its longest. J8, J9: the base (to the bore's
    mouth), up the stem's bore, in the head to the printer's plug, LEAD_SLACK
    past it, and LEAD_SERVICE for the lid to come down. J2: the same to the
    rocker's plug in the head, no slack. The rocker's own two wires: from its
    plug to its tabs. The LED link: its route, and the stem's lift onto the
    plate's spigot (STEM_SPIGOT_L)."""
    def run(pts):
        return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))

    def stem_run(key, end):
        xe, ye = LEAD_AT[key]
        via = [(end[0], end[1], 33.0)] if key == "rocker" else []
        return run([end] + via + [(xe, ye, BORE_REST_Z + 0.5), (xe, ye, HEAD_Z0 + 1.0)])

    def longest(ref, key):
        runs = [(run(pts), stem_run(key, pts[-1])) for name, (n, pts) in LEAD_ROUTES.items()
                if name.split(":")[0] == ref]
        return max(runs, key=sum)
    data, power = lead_paths()
    head = {"J8": FilletPolyline(*data[0], radius=P.WIRE_BEND_MIN).length,
            "J9": FilletPolyline(*power[0], radius=P.WIRE_BEND_MIN).length,
            "J2": rocker_lead_lengths()[0]}
    out = {}
    for ref, key in (("J8", "data"), ("J9", "power"), ("J2", "rocker")):
        base, up = longest(ref, key)
        parts = [("base", base), ("stem", up), ("head", head[ref])]
        parts += [("slack past the plug", P.LEAD_SLACK)] if ref != "J2" else []
        parts += [("lid service", LEAD_SERVICE)]
        out[ref] = (math.ceil(sum(v for _, v in parts)), parts)
    on = rocker_lead_lengths()[1]
    out["rocker wires"] = (math.ceil(on), [("plug to tabs", on)])
    link = run(led_link_points())
    out["LED link"] = (math.ceil(link + P.STEM_SPIGOT_L), [("route", link), ("stem lift onto the spigot", P.STEM_SPIGOT_L)])
    return out


def lead_cut_words():
    """The cut lengths and the slacks for the how-to's placeholders: {key: mm}."""
    c = {k: v[0] for k, v in lead_cut_list().items()}
    return {"J8": c["J8"], "J9": c["J9"], "J2": c["J2"], "rocker_wires": c["rocker wires"], "link": c["LED link"],
            "slack": f"{P.LEAD_SLACK:g}", "service": f"{LEAD_SERVICE:g}"}


def lead_cut_markdown():
    """first-base.md's cut-list paragraph; check_build.py keeps the file in step with it."""
    return ("Cut each lead to its whole length, from the board plug's crimp to its far end: "
            "J8's five wires {J8} mm, J9's two {J9} mm, J2's two {J2} mm and the LED link {link} mm. "
            "J8 and J9 include {slack} mm of slack past the printer's plug, and J8, J9 and J2 include {service} mm "
            "for the lid to come down. The rocker's own two wires, from its plug to its tabs, are {rocker_wires} mm."
            ).format(**lead_cut_words())


def head_assembly():
    """HEAD_ASSEMBLY with the cut lengths filled in from the model."""
    words = lead_cut_words()
    return [step.format(**words) for step in HEAD_ASSEMBLY]


def rocker_plug():
    """Mated connector across the rear opening, accessible with the lid off."""
    px,py,pz = P.ROCKER_PLUG
    w,d = P.XH2_HOUSING
    return Box(P.XH_PLUG_L,d,w).moved(Pos(px+P.XH_PLUG_L/2,py,HEAD_Z0+pz))


def rocker_leads_local():
    """The leads and wires as one round bundle along rocker_lead_path():
    (the solid, the path's length). Head frame."""
    pts = rocker_lead_path()
    path = FilletPolyline(*pts, radius=P.WIRE_BEND_MIN)
    s = sweep(Plane(origin=pts[0], z_dir=(0, 0, 1)) * Circle(bundle_d(2) / 2), path=path)
    return s, path.length


def head_rocker_parts():
    """The rocker, its leads and its plug, named, in place (TILT)."""
    body, bezel = head_rocker()
    return [named((body + bezel).moved(TILT), "Power rocker (under the head, on J2)", "stab"),
            named(rocker_leads_local()[0].moved(TILT), "Rocker leads (to J2)", "comp"),
            named(rocker_plug().moved(TILT), "Rocker's XH-2 plug, mated (behind the printer)", "plate")]


def light_points():
    """The strip's LEDs that the shade check looks from, by stretch: (where,
    [(point, the way it faces)]), head frame, about every 2 mm and at three
    places across the strip. The loop faces the wall, and has none in its gap
    (led_loop_gap, as head_loop()); the bend down onto the floor and the
    hairpin's leg face away from the bend's centre, left and down."""
    import numpy as np
    (cx, cy, cz), (w, d, h) = head_box()
    t = P.HEAD_WALL
    i = 0.05                                       # the LEDs' face, off the inside
    hw, hh, rr = w / 2 - t - i, h / 2 - t - i, P.HEAD_R - t - i
    yc = led_y()
    g0, g1 = led_loop_gap()
    loop, bend, leg = [], [], []

    def put(where, x, z, nx, nz):
        for dy in (-P.LED_STRIP_W / 4, 0.0, P.LED_STRIP_W / 4):
            where.append((np.array([x, yc + dy, z]), np.array([nx, 0.0, nz])))
    for s in np.linspace(0, 1, 160, endpoint=False):
        a = 2 * math.pi * s
        dx, dz = math.cos(a), math.sin(a)
        # the rounded rectangle's point in direction a, and its outward normal
        k = min(hw / max(abs(dx), 1e-9), hh / max(abs(dz), 1e-9))
        qx, qz = dx * k, dz * k
        cxr, czr = max(-(hw - rr), min(hw - rr, qx)), max(-(hh - rr), min(hh - rr, qz))
        nx, nz = qx - cxr, qz - czr
        n = math.hypot(nx, nz)
        if n < 1e-9:
            continue
        nx, nz = nx / n, nz / n
        x = cx + cxr + nx * rr
        if nz < 0 and g0 < x < g1:
            continue
        put(loop, x, cz + czr + nz * rr, nx, nz)
    r, z_b = P.LED_FLOOR_BEND_R, HEAD_Z0 + t + i + P.LED_STRIP_T / 2 + P.LED_FLOOR_BEND_R
    for a in np.radians(np.arange(180, 271, 15)):
        c, s = math.cos(a), math.sin(a)
        put(bend, g1 + (r + P.LED_STRIP_T / 2) * c, z_b + (r + P.LED_STRIP_T / 2) * s, c, s)
    for z in np.arange(z_b + 2, led_z_twist() + P.LED_TWIST_L, 2.0):
        put(leg, g1 - r - P.LED_STRIP_T / 2, z, -1.0, 0.0)
    return [("loop", loop), ("bend", bend), ("leg", leg)]


def rocker_light():
    """Does the rocker shade the head's LED band? Rays from the strip's LEDs
    (light_points), every 10 degrees within LED_BEAM of the way each faces, to
    the head's outside: how many meet the rocker's body or bezel. All the
    loop's count. The bend's and the leg's shine across the inside, so only
    those that end on the band do: the shell the loop lights (LED_BEAM through
    HEAD_WALL past the strip's edges), but not the floor's gap. (rays, blocked,
    {where: (rays, blocked)}), head frame. Until scb-o7h4 the rays came from
    all round the loop, its gap too, where there is no strip, and none from
    the bend or the leg."""
    import numpy as np
    (cx, cy, cz), (w, d, h) = head_box()
    t = P.HEAD_WALL
    body, bezel = head_rocker()
    boxes = [(np.array(tuple(b.bounding_box().min)), np.array(tuple(b.bounding_box().max))) for b in (body, bezel)]
    inside = (np.array([cx - w / 2 + t, cy - d / 2 + t, cz - h / 2 + t]),
              np.array([cx + w / 2 - t, cy + d / 2 - t, cz + h / 2 - t]))
    beam = math.radians(P.LED_BEAM)
    lit = P.LED_STRIP_W / 2 + t * math.tan(beam)
    yc = led_y()
    g0, g1 = led_loop_gap()

    def way(p, v, box):
        """How far along v from p the box starts and ends (no v is square to it)."""
        t1, t2 = (box[0] - p) / v, (box[1] - p) / v
        return max(np.minimum(t1, t2)), min(np.maximum(t1, t2))
    out = {}
    for where, pts in light_points():
        rays = blocked = 0
        for p, f in pts:
            side = np.array([f[2], 0.0, -f[0]])
            for a in np.arange(-beam, beam + 1e-9, math.radians(10)):
                for b in np.arange(-beam, beam + 1e-9, math.radians(10)):
                    if a * a + b * b > beam * beam + 1e-9:
                        continue
                    v = f * math.cos(math.hypot(a, b)) + side * math.sin(a) + np.array([0.0, 1.0, 0.0]) * math.sin(b)
                    v = v / np.linalg.norm(v) + 1e-12          # never 0: way() divides by it
                    if where != "loop":
                        e = p + v * way(p, v, inside)[1]
                        if abs(e[1] - yc) > lit or (e[2] < inside[0][2] + 0.01 and g0 < e[0] < g1):
                            continue
                    rays += 1
                    for box in boxes:
                        near, far = way(p, v, box)
                        if far >= max(near, 0.0) and near < 60.0:
                            blocked += 1
                            break
        out[where] = (rays, blocked)
    return sum(r for r, _ in out.values()), sum(b for _, b in out.values()), out


def rocker_finger(side, angle, travel):
    """A 16 mm finger at either end, vertically up or reaching from behind.
    The round tip follows the rocker through its estimated travel. World."""
    from build123d import Sphere
    x,y,z = rocker_at()
    r = P.HAND_FINGER[0]/2
    centre = TILT * Pos(x+side*4, y, z-P.ROCKER_BEZEL_T+travel-r)
    finger = Sphere(r) + Cylinder(r,60-r).moved(Pos(0,0,-(60-r)/2))
    return finger.moved(Rot(-angle,0,0)).moved(Pos(*centre.position))
