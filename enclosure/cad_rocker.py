"""Scribe Evolution enclosure — rocker."""
from __future__ import annotations

import params as P
import math
from build123d import Box, Circle, Cylinder, FilletPolyline, Plane, Pos, RectangleRounded, Rot, loft, sweep
from cad_common import HEAD_Z0, TILT, named
from cad_head import head_inner, led_y
from cad_joints import bundle_d
from cad_printer import head_box
from cad_wiring import LEAD_AT


def rocker_at():
    """Panel centre under the rear curve, behind the stem, in the head frame."""
    x, y = P.ROCKER_FLOOR_AT
    return x, y, HEAD_Z0 - P.ROCKER_POD


def rocker_pod():
    """Rear saddle. The small flat sits just below the floor tangent.
    Grow the cheeks into the R14 round, keeping the leading edge printable
    front down. The rear edge runs into the shell below the lid seam."""
    x, y, z = rocker_at()
    (bw, bh), (fw, fh), _ = rocker_dims()
    t = P.ROCKER_CLIP_ROOM + P.ROCKER_POD_WALL
    w, h = bw + fw + 2*t, bh + fh + 2*t
    sections = [Pos(x,y+shift,z+dz) * RectangleRounded(w+2*side,h+2*grow,r)
                for dz,side,grow,shift,r in [(0,0,0,0,3.6), (1,1,0.6,0.4,4.5),
                                             (4,3.5,1.8,1.1,6), (10,6,3,2,7)]]
    return loft(sections, ruled=True) - head_inner()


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
    """Rise ahead of the switch. Cross the rear cavity through the inline
    connector, then return above the switch and turn down onto its tabs."""
    hx,hy = LEAD_AT["rocker"]
    px,py,pz = P.ROCKER_PLUG
    x,y,z = rocker_at()
    high = HEAD_Z0+pz
    zb = HEAD_Z0+P.LED_UNDER_Z
    back = P.ROCKER_RETURN_Y
    turn = px+P.XH_PLUG_L+P.WIRE_BEND_MIN+0.5
    return [(hx,hy,HEAD_Z0+1),(hx,hy,zb),(hx,py,zb),(hx,py,high),
            (turn,py,high),(turn,back,high),(x,back,high),
            (x,back,z+P.ROCKER_PANEL+P.ROCKER_DEPTH)]


def rocker_lead_lengths():
    """Lengths to each end of the mated connector along the rounded route."""
    pts = rocker_lead_path()
    px,py,pz = P.ROCKER_PLUG
    up = FilletPolyline(*pts[:4], (px,py,HEAD_Z0+pz), radius=P.WIRE_BEND_MIN).length
    return up, FilletPolyline(*pts,radius=P.WIRE_BEND_MIN).length-up-P.XH_PLUG_L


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


def rocker_light():
    """Does the rocker shade the head's LED band? Rays from the strip's LEDs
    round its loop (they face the wall, outwards), every 10 degrees within
    LED_BEAM of the way each faces, to the head's outside: how many meet the
    rocker's body or bezel. (rays, blocked), head frame."""
    import numpy as np
    (cx, cy, cz), (w, d, h) = head_box()
    t = P.HEAD_WALL
    i = 0.05                                       # the LEDs' face, off the inside
    hw, hh, rr = w / 2 - t - i, h / 2 - t - i, P.HEAD_R - t - i
    body, bezel = head_rocker()
    boxes = [(np.array(tuple(b.bounding_box().min)), np.array(tuple(b.bounding_box().max))) for b in (body, bezel)]
    pts = []                                       # (point, facing) round the loop in the plane y = led_y()
    yc = led_y()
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
        for dy in (-P.LED_STRIP_W / 4, 0.0, P.LED_STRIP_W / 4):
            pts.append((np.array([cx + cxr + nx * rr, yc + dy, cz + czr + nz * rr]), np.array([nx, 0.0, nz])))
    rays = blocked = 0
    beam = math.radians(P.LED_BEAM)
    for p, f in pts:
        side = np.array([f[2], 0.0, -f[0]])
        for a in np.arange(-beam, beam + 1e-9, math.radians(10)):
            for b in np.arange(-beam, beam + 1e-9, math.radians(10)):
                if a * a + b * b > beam * beam + 1e-9:
                    continue
                v = f * math.cos(math.hypot(a, b)) + side * math.sin(a) + np.array([0.0, 1.0, 0.0]) * math.sin(b)
                v /= np.linalg.norm(v)
                rays += 1
                L = 60.0
                for lo, hi in boxes:               # slab test, 0 < t < L
                    with np.errstate(divide="ignore", invalid="ignore"):
                        t1, t2 = (lo - p) / v, (hi - p) / v
                    tmin = np.nanmax(np.where(v != 0, np.minimum(t1, t2), np.where((p >= lo) & (p <= hi), -np.inf, np.inf)))
                    tmax = np.nanmin(np.where(v != 0, np.maximum(t1, t2), np.where((p >= lo) & (p <= hi), np.inf, -np.inf)))
                    if tmax >= max(tmin, 0.0) and tmin < L:
                        blocked += 1
                        break
    return rays, blocked


def rocker_finger(side, angle, travel):
    """A 16 mm finger at either end, vertically up or reaching from behind.
    The round tip follows the rocker through its estimated travel. World."""
    from build123d import Sphere
    x,y,z = rocker_at()
    r = P.HAND_FINGER[0]/2
    centre = TILT * Pos(x+side*4, y, z-P.ROCKER_BEZEL_T+travel-r)
    finger = Sphere(r) + Cylinder(r,60-r).moved(Pos(0,0,-(60-r)/2))
    return finger.moved(Rot(-angle,0,0)).moved(Pos(*centre.position))
