"""Scribe Evolution enclosure — arrows."""
from __future__ import annotations

import params as P
import math
from build123d import Cylinder, Plane, Polyline, Pos, Vector, extrude, make_face
from cad_base import base, corbel_rs, corbel_xy
from cad_common import HEAD_Z0, PLATE_BOT, PLATE_TOP, POLE_TOP, TILT, vol
from cad_printer import head_box, prn_z


# ---------------------------------------------------------------- which way round (stage 23)
def arrows():
    """Every push fit's two orientation arrows (stage 23, scb-6cl; Adam, 10
    Dec 2026: a block arrow on both parts, pointing the same way and lined
    up when the joint is home, where it won't be seen once assembled). Each
    (joint, part, frame, length, width, origin, along, normal, deep, r,
    where): cut deep into part's face whose outward normal is normal,
    centred on origin and pointing along along; frame "head" is the head's
    own (TILT takes it to the world); r, the face's round about the z axis
    (the stem's pole), else the face is flat. arrow_axes() gives each
    joint's push. Every arrow but A's on the head's lid is on an upright face as it
    prints or on a top face: one pointing up has 45 degree ceilings, one
    across has ceilings ARROW_DEEP wide (bridges)."""
    from cad_head_lid import lid_snap_sizes
    from cad_lid import ballast_top
    D, d = P.ARROW_DEEP, P.ARROW_DEEP_THIN
    t = math.radians(90.0 + P.SPLIT_TURN)              # the front corbel's split (80 degrees)
    u, v = (math.cos(t), math.sin(t), 0.0), (-math.sin(t), math.cos(t), 0.0)
    r_c = corbel_rs(90.0 + P.SPLIT_TURN)[0] + 0.7 + 7.5 / 2
    z_c = P.LID_FLOOR + 4.5
    # (6.5 long: at 7.5 the arrow's tail left 0.7 of the corbel's inner end, a thin wall (scb-21j); now 1.2)

    def at(r, side=0.0, z=0.0):
        return (r * u[0] + side * v[0], r * u[1] + side * v[1], z)
    k = (math.cos(math.radians(P.KEY_ANGLE)), math.sin(math.radians(P.KEY_ANGLE)), 0.0)
    rk = P.SPIGOT_R + 1.0                              # the key's face
    L = P.STEM_SPIGOT_L
    (cx, cy, cz), _ = head_box()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    x_r = -(P.LID_SNAP_X - P.LID_RIB[0] / 2)           # the bottom left rib's inner face (from behind)
    r_sl = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    up = (0.0, 0.0, 1.0)
    W, H = "world", "head"
    pole = (P.POLE_R * k[0], P.POLE_R * k[1], (PLATE_TOP + POLE_TOP) / 2)
    if P.STEM_FOOT == "A":
        # The foot is on the plate, so C's moves out from under it, and F's change places: the plate's is on
        # the pole, where the stem's was, and the stem's on its own key. No H: a half's end is a ring 3.5
        # wide, too narrow for one, and its 45 degree seat has no flat.
        from cad_stem_options import seat_root
        foot = [
            ("C", "plate", W, 7.4, 6.0, at(33.0, 0.0, PLATE_TOP), u, up, d, None,
             "on the plate's top on the front split, out from the stem's foot, pointing at the front corbel "
             "(12 o'clock); under the caps"),
            ("F", "plate", W, 9.0, 5.0, pole, up, k, D, P.POLE_R,
             "on the foot's upright side under its socket's key slot, pointing up; behind the caps, which go "
             "on after the stem"),
            ("F", "stem", W, 10.0, 2.8, (rk * k[0], rk * k[1], seat_root() - L / 2), up, k, d, None,
             "on the key of the stem's bottom end, pointing up; in the foot's socket")]
    else:
        foot = [
            ("C", "plate", W, 7.4, 6.0, at(20.3, 0.0, PLATE_TOP), u, up, d, None,
             "on the plate's top on the front split, from the spigot out, pointing at the front corbel "
             "(12 o'clock); under the stem's pole"),
            ("F", "plate", W, 10.0, 2.8, (rk * k[0], rk * k[1], PLATE_TOP + L / 2), up, k, d, None,
             "on the plate's spigot's key, pointing up; in the stem's socket"),
            ("F", "stem", W, 9.0, 5.0, pole, up, k, D,
             P.POLE_R, "on the stem's pole over its socket's key slot, pointing up; behind the caps (5 wide: the "
             "stem's seam is at y 3, so the arrow stays whole on the back half)"),
            # joint H, the stem's two halves (stage 25c): on the foot's flat underside, hidden once the stem is on the
            # plate, each half's arrow pointing at the seam, the tips 1.0 apart (the build cuts both into the whole
            # stem; the seam, 0.2 wide, falls between them)
            ("H", "stem", W, 6.0, 3.0, (18.0, P.SEAM_Y + 0.8 + 3.0, PLATE_TOP), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0), D,
             None, "on the front half's underside, 18 out at +x, pointing at the seam; hidden by the plate"),
            ("H", "stem", W, 6.0, 3.0, (18.0, P.SEAM_Y - 0.8 - 3.0, PLATE_TOP), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0), D,
             None, "on the back half's underside, 18 out at +x, pointing at the seam; hidden by the plate")]
    return foot + [
        ("A", "head_lid", H, 14.0, 9.0, (x_r, y_p, prn_z() - a_out + P.HOOK_T + 10.0), up, (0.0, 1.0, 0.0), D, None,
         "on the lid's inside face, bottom left seen from behind, over the bottom left arm, pointing up; "
         "inside the head once the lid is on"),
        ("A", "head", H, 8.5, 6.0, (x_r, y_g - 3.5, prn_z() - A - 0.9 - 4.25), up, (1.0, 0.0, 0.0), D, None,
         "on the bottom left rib's inner face, just in from the opening, pointing up; under the printer"),
        ("B", "lid", W, 7.4, 6.5, at(32.5, 0.0, ballast_top()), u, up, D, None,
         "on the lid's front ballast rim, in front of the board's flat, pointing out at the front corbel's "
         "foot (12 o'clock); inside the base once the lid is on"),
        ("B", "base", W, 6.5, 5.5, at(r_c, -P.CORBEL_W / 2, z_c), u, (-v[0], -v[1], 0.0), D, None,
         "on the front corbel's right side (from above, the front away), low, pointing out (12 o'clock); inside "
         "the base, between the lid and the switch plate"),
        # scb-xyet: read this from above before inserting the plate. The
        # 4 x 6 support keeps 0.85 at each end and is hidden once seated.
        ("C", "base", W, 2.3, 3.0, (*corbel_xy(90.0 + P.SPLIT_TURN), PLATE_BOT), u, up, D, None,
         "on top of the front switch plate support, pointing out at 12 o'clock; covered by the plate"),
        ("G", "stem", H, 10.0, 2.8, (rk * k[0], rk * k[1], HEAD_Z0 + L / 2), up, k, d, None,
         "on the stem's top spigot's key, pointing up; in the head's sleeve"),
        ("G", "head", H, 8.0, 3.6, (r_sl, -0.5, HEAD_Z0 + P.HEAD_WALL + 1.1 + 4.0), up, (1.0, 0.0, 0.0), D,
         r_sl, "on the sleeve's outside beside its key slot (stage 25c: the hairpin's guide slot now runs where "
         "it was, y 2 to 5, and the sleeve is trimmed to 13.8 over the spigot), inside the head, pointing up; "
         "seen through the open back while the head goes on, under the printer once it is in"),
    ]


ARROWS_MEET = ("H",)    # joints whose two arrows point at each other (the guide, 13 Dec), not the same way


def arrow_axes():
    """Each push fit's axis, world (point, direction): the way its arrows
    line up (stage 23). A, the head's lid, pushes in along the head's y."""
    o = TILT * Pos(0, 0, 0)
    (cx, cy, cz), _ = head_box()

    def tilt(v):
        return (TILT * Pos(*v)).position - o.position
    z = Vector(0, 0, 1)
    axes = {"A": ((TILT * Pos(cx, 0, cz)).position, tilt((0, 1, 0))), "B": (Vector(0, 0, 0), z),
            "C": (Vector(0, 0, 0), z), "F": (Vector(0, 0, 0), z), "H": (Vector(0, 0, 0), Vector(0, -1, 0)),
            "G": ((TILT * Pos(0, 0, HEAD_Z0)).position, tilt((0, 0, 1)))}
    if P.STEM_FOOT == "A":                     # no H: see arrows()
        del axes["H"]
    return axes


def arrow_cut(length, width, origin, along, normal, deep, r=None, out=0.5, inn=None):
    """A block arrow (stage 23): a 90 degree head width across, its shaft half
    as wide, length from tail to tip along along, centred on origin; the solid
    from out over its face to inn into it (inn None: deep). On a round face
    (r, about the z axis) both are taken square to the face."""
    inn = deep if inn is None else inn
    n, a = Vector(*normal).normalized(), Vector(*along).normalized()
    h, s = width / 2, width / 4
    x0, x1 = -length / 2, length / 2
    pts = [(x0, -s), (x1 - h, -s), (x1 - h, -h), (x1, 0), (x1 - h, h), (x1 - h, s), (x0, s)]
    o = Vector(*origin)
    if r is None:
        pl = Plane(origin=o + n * out, x_dir=a, z_dir=n)
        return extrude(pl * make_face(Polyline(*pts, close=True)), amount=out + inn, dir=tuple(-n))
    sag = r - math.sqrt(r * r - h * h)
    pl = Plane(origin=o + n * (out + 0.01), x_dir=a, z_dir=n)
    prism = extrude(pl * make_face(Polyline(*pts, close=True)), amount=out + inn + sag + 0.02, dir=tuple(-n))
    return prism & (Cylinder(r + out, 400) - Cylinder(r - inn, 401))


def cut_arrows(part, name, frame="world", joints=None):
    """part with its arrows (arrows()) cut in, joints' only if given; frame,
    the part's own."""
    for j, p, f, *spec, _ in arrows():
        if p == name and (joints is None or j in joints):
            c = arrow_cut(*spec)
            part -= c.moved(TILT) if f == "head" and frame == "world" else c
    return part


def arrow_checks(fast=False):
    """Stage 23 (scb-6cl): each push fit has an arrow on both its parts, the
    two pointing the same way (within 11 degrees) and lined up: at the same
    angle round the joint's axis (within 15) if they point along the push,
    else on one line (within 5) seen along it. Unless fast, each lies wholly
    in its face: its floor 0.3 deep and a rim round it solid, the 0.5 over
    it clear. Returns (fails, notes)."""
    from cad_head import head_local
    from cad_lid import lid
    from cad_plate import plate
    from cad_stem import stem
    fails, notes = [], []
    if P.KEY_ANGLE != 0.0:
        fails.append("arrows: G's on the head's sleeve is on its flat at +x, so KEY_ANGLE must be 0")
    o = TILT * Pos(0, 0, 0)

    def world(f, c, v):
        if f != "head":
            return Vector(*c), Vector(*v)
        return (TILT * Pos(*c)).position, (TILT * Pos(*v)).position - o.position
    got = {}
    for j, p, f, ln, w, c, a, n, dp, r, where in arrows():
        got.setdefault(j, []).append((p, *world(f, c, a)))
        notes.append(f"arrow {j} ({ln:g} x {w:g}, {dp:g} deep): {where}")
    for j, (pt, ax) in arrow_axes().items():
        two = got.get(j, [])
        if len(two) != 2:
            fails.append(f"arrows: joint {j} has {len(two)} arrows, not one on each part")
            continue
        (p1, c1, d1), (p2, c2, d2) = two
        d1, d2, ax = d1.normalized(), d2.normalized(), ax.normalized()
        want = -1.0 if j in ARROWS_MEET else 1.0
        if want * d1.dot(d2) < 0.98:
            fails.append(f"arrows: {j}'s on the {p1} and the {p2} point {math.degrees(math.acos(max(-1, min(1, d1.dot(d2))))):.0f} "
                         f"degrees apart (they should {'meet, tips to tips' if j in ARROWS_MEET else 'point the same way'})")
        if abs(d1.dot(ax)) > 0.9:
            e1, e2 = c1 - pt, c2 - pt
            e1, e2 = e1 - ax * e1.dot(ax), e2 - ax * e2.dot(ax)
            off = math.degrees(math.acos(max(-1.0, min(1.0, e1.normalized().dot(e2.normalized())))))
            if off > 15.0:
                fails.append(f"arrows: {j}'s on the {p1} and the {p2} are {off:.0f} degrees apart round its axis")
        else:
            e = c2 - c1
            e -= ax * e.dot(ax)
            dd = (d1 - ax * d1.dot(ax)).normalized()
            off = (e - dd * e.dot(dd)).length
            if off > 5.0:
                fails.append(f"arrows: {j}'s on the {p1} and the {p2} are {off:.1f} off one line, seen along its push")
    if fast:
        return fails, notes
    body, hl = head_local()
    shapes = {"base": (base()[0], "world"), "lid": (lid()[0], "world"), "plate": (plate()[0], "world"),
              "stem": (stem()[0], "world"), "head": (body, "head"), "head_lid": (hl, "head")}
    for j, p, f, ln, w, c, a, n, dp, r, where in arrows():
        s, frame = shapes[p]

        def piece(length, width, out, inn):
            q = arrow_cut(length, width, c, a, n, dp, r, out, inn)
            return q.moved(TILT) if f == "head" and frame == "world" else q
        clear = vol(piece(ln, w, 0.5, -0.05) & s)
        floor = piece(ln, w, -(dp + 0.02), dp + 0.3)
        rim = piece(ln + 0.8, w + 0.8, -0.05, dp) - piece(ln, w, 0.0, dp + 0.1)
        f_in, r_in = vol(floor & s) / vol(floor), vol(rim & s) / vol(rim)
        if clear > 0.01 or f_in < 0.99 or r_in < 0.99:
            fails.append(f"arrows: {j}'s on the {p} is not wholly in its face ({clear:.2f} mm3 over it, "
                         f"{100 * f_in:.0f}% of its floor and {100 * r_in:.0f}% of its rim solid)")
    return fails, notes
