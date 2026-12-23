"""Scribe Evolution enclosure — samples."""
from __future__ import annotations

import params as P
from pathlib import Path
import copy
import json
import math
import re
import plynth_plates
import sys
from build123d import (
    Box, Compound, Cylinder, Ellipse, Location, Plane, Polyline, Pos, Rot, Vector, export_gltf, extrude,
    make_face,
)
from cad_arrows import cut_arrows
from cad_base import base, ell_r, outside_r, oval, plate_outline, port_sector
from cad_cache import fresh_shape
from cad_caps import cap
from cad_common import (
    CAP_U, HEAD_Z0, LED_W_THICK, PLATE_BOT, PLATE_TOP, TILT, WALL, cap_frame, ell_ab, ell_loft, laid, named,
    vol,
)
from cad_head import head_local, head_seam
from cad_head_lid import lid_arms, lid_crush_ribs, lid_snap_sizes
from cad_lid import base_lid_arms, base_pry_notch, base_snap_rooms, boss, lid, lid_floor_and_lip, peg
from cad_lighting import led_path
from cad_pcb import pcb_xy, pin_field, ref_pcb
from cad_plate import plate, plate_hook_sizes, plate_slots
from cad_printer import head_box, prn_z
from cad_stem import head_flare_z, stem
from cad_stem_halves import stem_halves
from cad_switches import switch_dummies


# ---------------------------------------------------------------- test print
def test_print():
    pieces, mated, labels, locations = _samples()
    for target, values in ((TEST_MATED, mated), (TEST_LABELS, labels), (TEST_LAID, locations)):
        target.clear()
        target.update(values)
    return pieces


@fresh_shape
def _samples():
    pieces = _make_samples()
    return pieces, TEST_MATED.copy(), TEST_LABELS.copy(), TEST_LAID.copy()


def _make_samples():
    """The button test (stage 3): key 1's window of the real switch plate, with
    its MX hole, both stabiliser cutouts and the wire's slot, and one real cap.
    Fit one Baby Kangaroo and one 2U Gateron stabiliser.

    The plate piece prints TOP FACE DOWN, so the bed gives the face the switch
    and stabilisers sit on, and the 1.5 clip thickness is exact. A skirt grows
    up from its edge (down, in use) so it stands on the table with the
    switch's pins and the stabiliser housings clear, and holds the 1.5 plate
    flat. The cap prints on its flat underside, dome up, as the real ones.
    Returns [(name, laid solid)], each with its lowest point on z 0. Stage 23:
    TEST_MATED, TEST_LABELS and TEST_LAID are filled afresh, and this piece
    is cut from the plate without its arrows, so it stays as printed."""
    TEST_MATED.clear()
    TEST_LABELS.clear()
    TEST_LAID.clear()
    pl = plate(with_arrows=False)[0]
    u = 2 * (P.STAB_OFFSET_2U + P.TEST_MARGIN_U)
    v0, v1 = P.SW_R - P.TEST_MARGIN_V[0], P.SW_R + P.TEST_MARGIN_V[1]
    win = Box(u, v1 - v0, P.PLATE_CLIP_T + 0.02).moved(Pos(0, (v0 + v1) / 2, (PLATE_TOP + PLATE_BOT) / 2))
    q = (pl & win.moved(cap_frame(0))).moved(cap_frame(0).inverse())      # back in the key's frame
    # the skirt, under the plate in use: along the inner edge, both ends and
    # (stage 6) the outer edge, which follows the plate's real edge now that
    # the plate is 4.0 past the MX hole there (stages 3 to 5: 1.4, no room).
    # Kept inside the plate's outline, so in the print every wall stands on
    # the plate.
    sk_h = P.MX_BELOW + P.MX_PINS + P.TEST_FOOT_CLEAR - P.PLATE_CLIP_T
    t = P.TEST_SKIRT_T
    walls = Box(u, t, sk_h).moved(Pos(0, v0 + t / 2, 0))
    for sgn in (-1, 1):
        walls += Box(t, v1 - v0, sk_h).moved(Pos(sgn * (u - t) / 2, (v0 + v1) / 2, 0))
    foot = extrude(Plane.XY.offset(-sk_h) * oval(*plate_outline()), 2 * sk_h)
    walls = walls.moved(Pos(0, 0, PLATE_BOT - sk_h / 2)) & foot.moved(Pos(0, 0, PLATE_BOT)).moved(cap_frame(0).inverse())
    pa, pb = plate_outline()
    ring = extrude(Plane.XY.offset(PLATE_BOT - sk_h) * oval(pa, pb), sk_h) - \
        extrude(Plane.XY.offset(PLATE_BOT - sk_h - 1) * oval(pa - t, pb - t), sk_h + 2)
    walls += ring.moved(cap_frame(0).inverse()) & Box(u, v1 - v0, 3 * sk_h).moved(Pos(0, (v0 + v1) / 2, PLATE_BOT))
    q += walls
    # check: the switch and stabiliser (key 1, in this frame) clear the piece
    for d in switch_dummies(stems=False)[:2]:
        hit = vol(q & d.moved(cap_frame(0).inverse()))
        if hit > 0.01:
            sys.exit(f"test print: {d.label} hits the plate piece ({hit:.1f} mm3)")
    # lay it: top face down
    q = q.moved(Pos(0, -(v0 + v1) / 2, -PLATE_TOP)).moved(Rot(180, 0, 0))
    # Retain Test prints 5 as printed before the 59 comparison (scb-qn4).
    c = cap(0, stab_d=5.5).moved(Rot(0, 0, -(P.SW_ANGLE + P.KEY_TURN - 90))).moved(Pos(0, 0, -CAP_U))
    out = []
    for name, part in (("test_switch_plate", q), ("test_cap", c)):
        bb = part.bounding_box()
        part = part.moved(Pos(-round(bb.center().X), -round(bb.center().Y), -bb.min.Z))
        out.append((name, part))
    # (stage 18: the rocker panel test, printed and passed on Test prints 3, left
    # with the rocker's pad. Stage 22: the head's pod has the same opening and
    # panel, printed the same way up, so it has no test piece of its own)
    return out + [("test_led_channel", test_led_channel())] + socket_ladder() + joint_coupons() \
        + head_lid_test() + base_lid_test() + plate_test() + board_test() + peg_ladder() + seam_test()


def seam_test():
    """Test prints 11 (stage 25c, scb-4zi): the stem's seam. A length of both
    halves, z 60 to 106 up the neck, as they print: upright on the cut, the
    seam face vertical. H1 (the front half, on its side at the front) and H2
    (the back half) carry the ribs, the groove and tongue, two snap arms
    each side (roots at 66 and 90) and the strip's housing; H1 pushes onto
    H2 along y until all four click. Returns [(name, laid solid)]."""
    z0, z1 = 60.0, 106.0
    win = Box(80, 80, z1 - z0).moved(Pos(0, 0, (z0 + z1) / 2))
    front, back = (h & win for h in stem_halves())
    rn = P.STEM_D / 2
    zl = (z0 + z1) / 2
    out = []
    for piece, sol, text, th in (("test_seam_front", front, "H1", 45.0), ("test_seam_back", back, "H2", -45.0)):
        t = math.radians(th)
        n = (math.cos(t), math.sin(t), 0.0)
        sol = test_label(piece, sol, text, 3.5, (rn * n[0], rn * n[1], zl), (-n[1], n[0], 0.0), n, deep=0.6, inside=0.7)
        out.append(sol)
    front, back = out
    TEST_MATED["H"] = [("test_seam_front", "the stem's front half", front, (0, 30, 0)),
                       ("test_seam_back", "the stem's back half", back, (0, 0, 0))]
    return [("test_seam_front", lay("test_seam_front", front)), ("test_seam_back", lay("test_seam_back", back))]


def socket_ladder():
    """The socket fit ladder (9 Dec, after Test prints 3): for each fit in
    TEST_SOCKET_FITS, a square block with cap 1's switch socket cut up into
    it from the underside, STEM_DEPTH deep, as the cap has it. It prints the
    way the cap does, underside down, so the socket's mouth is the first
    layer. The fit is cut 0.4 into its top face ("25" is 0.25), so it reads
    from above. Returns [(name, laid solid)]."""
    w, roof = P.TEST_SOCKET_BLOCK
    h = P.STEM_DEPTH + roof
    out = []
    for fit in P.TEST_SOCKET_FITS:
        b = Box(w, w, h).moved(Pos(0, 0, h / 2))
        for bx, by in P.STEM_CROSS:                  # as cap(): each bar plus the fit
            b -= Box(bx + fit, by + fit, P.STEM_DEPTH + 0.01).moved(Pos(0, 0, P.STEM_DEPTH / 2 - 0.01))
        label = f"{round(fit * 100):d}"
        txt = extrude(engraving(label, 7.0), 0.4)
        # centred: 0.8 of roof stays over the socket
        txt = txt.moved(Pos(0, -0.2, h - 0.4))
        b = engraved(f"test_socket_{label}", b, txt, label, 0.98 * vol(txt))
        out.append((f"test_socket_{label}", laid(b)))
    return out


def joint_coupons():
    """Test prints 6 (scb-sjo): the stem's two snap joints, each as two short
    pieces cut from the real parts, as little plastic as tests the click.
    Joint F (joint 1 until stage 23), stem to base: the switch plate's spigot
    on a disc of the plate (it prints as the plate does, flat, the spigot
    up), and the stem's foot cut to a ring round its socket, SLEEVE_WALL past
    its groove and over its roof (it prints as the stem does, upright, the
    socket's mouth on the bed). Joint G (joint 2), stem to head: the stem's
    top from under its tilted face (upright, as the stem), and the head's
    sleeve on a square of its floor, on its side as the head body prints
    (stage 17c; until then the socket's mouth was on the bed, and that piece
    passed Test prints 6). Stage 23 (scb-wmy): each piece is labelled, F1
    and F2, G1 and G2, side by side when home: F1 on the disc, now wide
    enough to show beside the foot's ring, reading in towards it, and F2
    on from it up the ring's side (its top, on the flare, is 4.7 wide);
    G1 up the stem's flank, which goes 10 further down for it, G2 up the
    sleeve's flat, both over the key. The plate's spigot, the stem's top
    and the sleeve carry their joint's arrows, as the real parts do; the
    foot's is on the pole, outside the ring. Returns [(name, laid
    solid)]."""
    L = P.STEM_SPIGOT_L
    roof_top = L + 0.5 + P.SPIGOT_R + P.FIT - P.CABLE_BORE / 2       # above the socket's mouth
    z_top = PLATE_TOP + roof_top + P.SLEEVE_WALL
    r_ring = P.SPIGOT_R + P.FIT + P.SNAP_HOOK + 0.2 + P.SLEEVE_WALL + 0.2
    r_disc = r_ring + 6.4                                           # stage 23: was SPIGOT_R + 5.2
    a1 = biggest(plate(with_arrows=False)[0] & Cylinder(r_disc, L + 10).moved(Pos(0, 0, PLATE_TOP + (L + 10) / 2 - 3)))
    a1 = cut_arrows(a1, "plate", joints="F")
    a1 = test_label("test_joint1_plate", a1, "F1", 4.5, (-(r_ring + r_disc + 0.5) / 2, 0, PLATE_TOP), (1, 0, 0),
                    (0, 0, 1))
    a2 = stem(led=False)[0] & Cylinder(r_ring, z_top - PLATE_TOP + 1).moved(Pos(0, 0, (z_top + PLATE_TOP - 1) / 2))
    a2 = test_label("test_joint1_foot", a2, "F2", 6.0, (-r_ring, 0, PLATE_TOP + 7.5), (0, 0, 1), (-1, 0, 0),
                    deep=0.6, inside=0.8)                  # round (r 15): 0.45 deep at its edges
    z_b1 = HEAD_Z0 - 15.0                                           # stage 23: was 4.6 under HEAD_Z0
    b1 = stem(led=False)[0] & Box(80, 80, 60).moved(Pos(0, 0, z_b1 + 30))
    zg = z_b1 + 5.0                                                 # G1's middle, up the flare at +x
    rg, slope = flare_r(zg), (flare_r(zg + 0.5) - flare_r(zg - 0.5))
    nrm = Vector(1.0, 0.0, -slope).normalized()
    b1 = test_label("test_joint2_stem", b1, "G1", 3.5, (rg, 0, zg), Vector(slope, 0.0, 1.0).normalized(), nrm,
                    deep=0.6, inside=0.75)
    sl_top = HEAD_Z0 + L + 2
    r_sl = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    # stage 17c (scb-2aw): the head body prints front down, so its sleeve prints on its side; the
    # piece is the sleeve, its buttress and a square of the floor, laid as the body, standing on
    # the buttress's cut (the window stops short of the strip's pocket on the floor)
    win = Box(2 * (r_sl + 0.4), 2 * (r_sl + 1), sl_top + 1 - (HEAD_Z0 - 1)).moved(Pos(0, 0, (sl_top + HEAD_Z0) / 2))
    b2 = head_local(guide=False, rim=False)[0] & win     # its inner fin would come 0.9 into the window
    # G2 on the sleeve's flat at +x (sleeve_solid), beside G's arrow, reading up the sleeve
    b2 = test_label("test_joint2_head", b2.moved(TILT), "G2", 4.5,
                    (TILT * Pos(r_sl, 8.75, HEAD_Z0 + P.HEAD_WALL + 6.3)).position, tilted((0, 0, 1)),
                    tilted((1, 0, 0)))
    up = tilted((0, 0, 30))
    TEST_MATED["F"] = [("test_joint1_plate", "the plate's spigot", a1, (0, 0, -30)),
                       ("test_joint1_foot", "the stem's foot", a2, (0, 0, 0))]
    TEST_MATED["G"] = [("test_joint2_stem", "the stem's top", b1, (-up.X, -up.Y, -up.Z)),
                       ("test_joint2_head", "the head's sleeve", b2, (0, 0, 0))]
    return [("test_joint1_plate", lay("test_joint1_plate", a1)), ("test_joint1_foot", lay("test_joint1_foot", a2)),
            ("test_joint2_stem", lay("test_joint2_stem", b1)),
            ("test_joint2_head", lay("test_joint2_head", b2, TILT.inverse(), Rot(-90, 0, 0)))]


def tilted(v):
    """A direction in the head's frame, in the world's (TILT turns it)."""
    return (TILT * Pos(*v)).position - (TILT * Pos(0, 0, 0)).position


def flare_r(z):
    """The stem's outside radius at height z on the head's flare (UC_HEAD_FLARE),
    from its sections, ignoring their lean back (under 2.2)."""
    pts = [(head_flare_z(zu), r) for zu, r, _ in P.UC_HEAD_FLARE]
    for (z0, r0), (z1, r1) in zip(pts, pts[1:]):
        if z0 <= z <= z1:
            return r0 + (r1 - r0) * (z - z0) / (z1 - z0)
    sys.exit(f"flare_r: z {z:.2f} is off the head's flare ({pts[0][0]:.2f} to {pts[-1][0]:.2f})")


def engraving(text, size):
    """The flat shape of text as test pieces are engraved, about as tall as
    Arial Bold at size. Relief SingleLine (OFL), a one-stroke font that comes
    with build123d, its strokes drawn LABEL_STROKE of size wide: the same file
    on every machine. A font asked for by name is whatever the machine has, and
    GitHub's runners drew labels wider than the Mac (scb-l1n2)."""
    from build123d import Text
    txt = Text(text, font_size=P.LABEL_SCALE * size, font="Relief SingleLine Clean",
               single_line_width=P.LABEL_STROKE * size)
    if txt.font != "Relief SingleLine Clean":        # OCC takes another in its place, silently
        sys.exit(f"test label: build123d's Relief SingleLine font is missing, got {txt.font}")
    return txt


def mark(text, size, x, y, z, turn=0.0, deep=0.4):
    """A mark to cut into a test piece's top face at z (stage 21): text, size
    tall, bold, centred on (x, y), turned turn degrees, deep into it."""
    txt = extrude(engraving(text, size), deep)
    return txt.moved(Rot(0, 0, turn)).moved(Pos(x, y, z - deep))


# Each test pair as it goes together, in the model's frame, filled by the test pieces' builders
# (stage 21; stage 23 adds each piece's print file, None for a bought part, the real board):
# {joint: [(piece, what, solid, the way it pulls off), ...]}. The how-tos draw them (test_howtos)
TEST_MATED = {}
# Each test piece's label (stage 23, scb-wmy; Adam, 10 Dec 2026: "if part A and another part go
# together... they should be called A1 and A2... if three parts go together, C1, C2, C3"): a
# letter for the joint, a number for the piece, the two side by side and lined up when the joint
# is home. {piece: [(label, its middle, its up, its face's normal), ...]}, model frame, by test_label()
TEST_LABELS = {}
# Each test piece's way from the model's frame to its print file's, filled by lay() (stage 23)
TEST_LAID = {}
# Test pieces from before the rule, with why each has no label; a reprint labels it first
TEST_UNLABELLED = {
    "test_switch_plate": "Test prints 3's switch plate piece, passed (9 Dec); on no plate, kept as printed",
    "test_led_channel": "Unplated front section for geometry checks. Profile F has no physical pass. Label before plating.",
    "test_cap": "Test prints 5's cap, passed (9 Dec, scb-bni.1); kept as printed",
    **{f"test_socket_{round(f * 100)}": "Test prints 4's socket fit ladder, which set 0.25 (9 Dec); on no "
       "plate, kept as printed, its fit its mark" for f in P.TEST_SOCKET_FITS},
}


def test_label(piece, solid, text, size, origin, x_dir, normal, deep=0.4, inside=0.98):
    """solid with piece's label cut in (stage 23, scb-wmy): text, size tall,
    bold, deep into the face whose outward normal is normal, centred on
    origin and reading along x_dir, model frame. At least inside of it must
    be in the solid (less on a round face). Kept in TEST_LABELS."""
    n, x = Vector(*normal).normalized(), Vector(*x_dir).normalized()
    o = Vector(*origin)
    mk = mark_on(text, size, (o.X, o.Y, o.Z), (x.X, x.Y, x.Z), (n.X, n.Y, n.Z), deep)
    held = vol(mk & copy.deepcopy(solid))           # a copy: a boolean can alter its arguments (scb-l1n2)
    if held < inside * vol(mk):
        sys.exit(f"test label: {piece}'s {text} is only {held:.1f} of {vol(mk):.1f} mm3 in it")
    o2 = o + n * 0.5                                # the 0.45 over it, off the face: nothing may stand there
    over = mark_on(text, size, (o2.X, o2.Y, o2.Z), (x.X, x.Y, x.Z), (n.X, n.Y, n.Z), 0.45)
    hidden = vol(over & copy.deepcopy(solid))
    if hidden > (1.0 - inside + 0.02) * vol(over):
        sys.exit(f"test label: {piece}'s {text} is covered: {hidden:.1f} of the {vol(over):.1f} mm3 "
                 "over it is solid")
    TEST_LABELS.setdefault(piece, []).append((text, o, n.cross(x), n))
    # the cutter stands 0.05 proud: one starting on a round face's tangent left a skin over H's stroke
    o3 = o + n * 0.05
    cutter = mark_on(text, size, (o3.X, o3.Y, o3.Z), (x.X, x.Y, x.Z), (n.X, n.Y, n.Z), deep + 0.05)
    return engraved(piece, solid, cutter, text, inside * vol(mk))


def engraved(piece, solid, cutter, text, least):
    """solid less cutter, having seen that the cut took at least least mm3 out:
    the kernel has dropped a whole letter without an error (scb-l1n2)."""
    cut = solid - cutter
    took = vol(solid) - vol(cut)
    if took < least:
        sys.exit(f"test label: {piece}'s {text} did not all cut: {took:.1f} mm3 came out, under {least:.1f}")
    return cut


def lay(piece, solid, *turns):
    """solid laid as piece prints: turned by each of turns in order, then
    laid() (its lowest point on z 0, centred on whole millimetres). The way
    from the model's frame goes in TEST_LAID (stage 23)."""
    q, way = solid, Location()
    for t in turns:
        q, way = q.moved(t), t * way
    bb = q.bounding_box()
    t = Pos(-round(bb.center().X), -round(bb.center().Y), -bb.min.Z)
    TEST_LAID[piece] = t * way
    return q.moved(t)


def test_label_checks(pieces):
    """Stage 23 (scb-wmy): every test piece written has one label, but those
    in TEST_UNLABELLED; no two share one; each is a joint's letter and the
    piece's number, the numbers 1 up; a joint's printed pieces are its
    TEST_MATED's, and two that go together have their labels side by side
    when home (within 30) and the same way up (within 40 degrees); each
    TEST_PRINTS label starts with its piece's. [failure, ...]"""
    from cad_manifest import TEST_HELD, TEST_PRINTS
    fails = []
    seen = {}
    for n in [n for n, _ in pieces if n not in TEST_HELD]:
        labs = TEST_LABELS.get(n, [])
        if n in TEST_UNLABELLED:
            if labs:
                fails.append(f"test labels: {n} is in TEST_UNLABELLED but has {labs[0][0]}")
            continue
        if len(labs) != 1:
            fails.append(f"test labels: {n} has {len(labs)} labels ({', '.join(t for t, *_ in labs) or 'none'}), "
                         "not one")
            continue
        t = labs[0][0]
        if not re.fullmatch(r"[A-Z][1-9]", t):
            fails.append(f"test labels: {n}'s {t!r} is not a joint's letter and the piece's number")
        if t in seen:
            fails.append(f"test labels: {n} and {seen[t]} are both {t}")
        seen[t] = n
    for j in sorted({t[0] for t in seen}):
        nums = sorted(int(t[1:]) for t in seen if t[0] == j)
        if nums != list(range(1, len(nums) + 1)):
            fails.append(f"test labels: joint {j}'s pieces are numbered {nums}, not 1 up")
    for j, ps in TEST_MATED.items():
        printed = [q for q, _, _, _ in ps if q is not None]
        for q in printed:
            if TEST_LABELS.get(q) and TEST_LABELS[q][0][0][0] != j:
                fails.append(f"test labels: {q} goes with joint {j} but is labelled {TEST_LABELS[q][0][0]}")
        for a, b in zip(printed, printed[1:]):
            if not TEST_LABELS.get(a) or not TEST_LABELS.get(b):
                continue
            (ta, ca, ua, _), (tb, cb, ub, _) = TEST_LABELS[a][0], TEST_LABELS[b][0]
            if (ca - cb).length > 30.0:
                fails.append(f"test labels: {ta} and {tb} are {(ca - cb).length:.0f} apart home, not side by side")
            if ua.normalized().dot(ub.normalized()) < math.cos(math.radians(40.0)):
                fails.append(f"test labels: {ta} and {tb} are not the same way up home")
    for e in TEST_PRINTS:
        n = e["name"]
        if TEST_LABELS.get(n) and not e["label"].startswith(TEST_LABELS[n][0][0] + ":"):
            fails.append(f"test labels: {n}'s TEST_PRINTS label {e['label']!r} does not start "
                         f"{TEST_LABELS[n][0][0]}:")
    return fails


def write_test_pairs(folder):
    """Each test pair mated and pulled apart, for the instructions' pictures
    (stage 21): a group "<pair> mated" and "<pair> apart" each, the first
    piece orange and the second white. plynth shot --isolate draws one."""
    folder.mkdir(parents=True, exist_ok=True)
    groups = []
    x = 0.0
    for key, pieces in TEST_MATED.items():
        bb = Compound(children=[q for _, _, q, _ in pieces]).bounding_box()
        dx = x - bb.min.X
        for state, k in (("mated", 0.0), ("apart", 1.0)):
            kids = []
            for i, (piece, what, q, (px, py, pz)) in enumerate(pieces):
                lab = TEST_LABELS[piece][0][0] if TEST_LABELS.get(piece) else key
                kids.append(named(q.moved(Pos(dx + k * px, k * py + (0 if k == 0 else bb.size.Y + 60),
                                              k * pz)), f"{lab}: {what} ({state})", "test" if i == 0 else "white"))
            groups.append(Compound(children=kids, label=f"{key} {state}"))
        x += bb.size.X + 40
    export_gltf(Compound(children=groups, label="Test pairs"), str(folder / "assembly.glb"), binary=True)
    (folder / "viewer.json").write_text(json.dumps({"title": "Scribe Evolution test pairs", "floor_z": 0,
                                                    "storage_prefix": "scribe-test-pairs"}))


# Where each joint's how-to pictures look from: a direction towards the camera, model frame,
# chosen so both labels show in both pictures (stage 23, scb-1ov; test_howtos fails the build
# if one is hidden). A joint not here is seen from over its labels' faces (howto_view)
HOWTO_VIEW = {
    "A": (-0.55, 1.0, 0.35),        # from inside the head: A1 on the lid's inside, A2 on the rib's inner face
    "B": (0.45, -0.45, 0.77),       # down across the ring to B1 and B2 at its back left
    "C": (0.0, -0.34, 0.94),        # almost straight down, from the front: C2 hides in the others
    "D": (-0.95, -0.25, 0.17),      # low from the left, the one side D1 shows from, home and apart
    "E": (0.95, -0.25, 0.17),       # low from the right: E4 on the ladder shows home and apart
    "F": (-0.6, -0.45, 0.75),       # from the left, over F1 on the disc and F2 on the foot's ring
    "G": (1.0, 0.45, 0.3),          # from the key's side, where G1 and G2 are
    "H": (1.0, 0.0, 0.35),          # from the right: H1 on the front half's side, H2 on the back half's
}


def howto_view(joint):
    """HOWTO_VIEW's direction for joint; for one not there, from over its
    labels' faces and a little from the front left (stage 23)."""
    import numpy as np
    if joint in HOWTO_VIEW:
        return np.array(HOWTO_VIEW[joint], float)
    n = np.zeros(3)
    for q, *_ in TEST_MATED[joint]:
        if TEST_LABELS.get(q):
            v = TEST_LABELS[q][0][3]
            n += (v.X, v.Y, v.Z)
    return n / max(np.linalg.norm(n), 1e-9) + np.array([-0.3, -0.45, 0.5])


def loc_np(loc):
    """A Location as numpy (R, t): a point p goes to R @ p + t."""
    import numpy as np
    o = (loc * Pos(0, 0, 0)).position
    R = np.column_stack([[d.X, d.Y, d.Z] for d in ((loc * Pos(*e)).position - o
                                                   for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1)))])
    return R, np.array([o.X, o.Y, o.Z])


def plate_meshes(path):
    """{print file's name: (vertices, faces)} for each part of a plate's
    3MF as plynth plates wrote it (stage 23): its mesh in its own frame
    there, centred on x and y, its z kept. A part the 3MF moves within its
    object fails the build: nothing here guesses how."""
    import zipfile
    import xml.etree.ElementTree as ET
    import numpy as np
    m3 = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
    with zipfile.ZipFile(path) as z:
        model = ET.fromstring(z.read("3D/3dmodel.model"))
        cfg = ET.fromstring(z.read("Metadata/model_settings.config"))
    mesh = {}
    for ob in model.iter(m3 + "object"):
        me = ob.find(m3 + "mesh")
        if me is not None:
            mesh[ob.get("id")] = (
                np.array([[float(x.get(k)) for k in "xyz"] for x in me.iter(m3 + "vertex")]),
                np.array([[int(x.get(k)) for k in ("v1", "v2", "v3")] for x in me.iter(m3 + "triangle")]))
    out = {}
    for part in cfg.iter("part"):
        meta = {m.get("key"): m.get("value") for m in part.findall("metadata")}
        name = Path(meta["name"]).stem
        if [float(x) for x in meta["matrix"].split()] != [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]:
            sys.exit(f"how-tos: {path.name} moves {name} within its object ({meta['matrix']}), which "
                     "plate_meshes does not undo")
        if part.get("id") not in mesh:
            sys.exit(f"how-tos: {path.name}'s {name} has no mesh")
        out[name] = mesh[part.get("id")]
    return out


def test_howtos(folder, pieces):
    """A how-to sheet for each test plate (stage 23, scb-1ov; Adam, 10 Dec
    2026: "your diagram of head lid doesn't represent the part"), drawn
    from the plate's own meshes: plynth plates writes each plate's 3MF, as
    it is sent to the printer, and each joint whose pieces are on it is
    drawn from those meshes, moved from the bed back to where each sits in
    the model (TEST_LAID), pulled apart along its push and home, each
    piece tagged with its printed label where it is cut. A real part that
    goes with a joint, the RevA board, is drawn from its model and named
    as not printed. The build fails if a drawn piece is not the one
    printed (its box off its laid solid's or its place in the model by
    0.05, or its volume by 1%), if a joint is on no test plate, or if a
    label is hidden in either picture. pieces: write_test_print's.
    Returns ([{"file", "title"}, ...], fails, notes)."""
    from cad_manifest import TEST_PRINTS
    import numpy as np
    import howto
    fails, notes, sheets = [], [], []
    try:
        report = plynth_plates.plates(folder, "--no-slice")
    except plynth_plates.PlatesError as e:
        return [], [f"how-tos: {e}"], []
    plates = [p for p in report["plates"] if p.get("test")]
    laid = dict(pieces)
    drawn = {}                                   # piece: (plate, vertices in the model's frame, faces)
    for p in plates:
        for q, (v, f) in plate_meshes(folder / p["file"]).items():
            if q not in laid or q not in TEST_LAID:
                continue
            bb = laid[q].bounding_box()
            v = v + (bb.center().X, bb.center().Y, 0.0)
            lo, hi = np.array([bb.min.X, bb.min.Y, bb.min.Z]), np.array([bb.max.X, bb.max.Y, bb.max.Z])
            off = max(np.abs(v.min(0) - lo).max(), np.abs(v.max(0) - hi).max())
            t = v[f]
            mv = abs(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum()) / 6.0
            if off > 0.05 or abs(mv / vol(laid[q]) - 1.0) > 0.01:
                fails.append(f"how-tos: {p['name']}'s {q} is not its print file: its box is {off:.2f} off, its "
                             f"volume {mv:.0f} against {vol(laid[q]):.0f} mm3")
                continue
            R, tt = loc_np(TEST_LAID[q].inverse())
            drawn[q] = (p, v @ R.T + tt, f)
    for j, ps in TEST_MATED.items():
        for q, what, s, _ in ps:
            if q is None:
                continue
            if q not in drawn:
                fails.append(f"how-tos: joint {j}'s {q} is on no test plate, so it cannot be drawn")
                continue
            v = drawn[q][1]
            bb = s.bounding_box()
            off = max(np.abs(v.min(0) - (bb.min.X, bb.min.Y, bb.min.Z)).max(),
                      np.abs(v.max(0) - (bb.max.X, bb.max.Y, bb.max.Z)).max())
            if off > 0.05:
                fails.append(f"how-tos: {q} drawn from its plate is {off:.2f} off where it sits in the model")
    if fails:
        return [], fails, notes
    for old in folder.glob("howto_*.png"):
        old.unlink()
    for p in plates:
        rows = []
        for j, ps in TEST_MATED.items():
            if not any(q is not None and drawn[q][0] is p for q, *_ in ps):
                continue
            meshes, tags, legend, push = [], [], [], None
            for k, (q, what, s, pull) in enumerate(ps):
                pull = np.array(pull, float)
                if q is None:
                    vt, ft = s.tessellate(0.1, 0.3)
                    v, f, rgb = np.array([[a.X, a.Y, a.Z] for a in vt]), np.array(ft), howto.REAL_RGB
                    legend.append(("RevA", rgb, f"{what}, not printed"))
                else:
                    _, v, f = drawn[q]
                    lab, at, _, _ = TEST_LABELS[q][0]
                    rgb = howto.PIECE_RGB[1 + (int(lab[1:]) - 1) % 3]   # E4, E5: a ladder runs past 3
                    tags.append((lab, rgb, np.array([at.X, at.Y, at.Z]), pull, len(meshes)))
                    legend.append((lab, rgb, f"{what}: {q}" + ("" if drawn[q][0] is p else
                                                                f", on {drawn[q][0]['name']}")))
                if np.linalg.norm(pull) > 0:
                    c = (v.min(0) + v.max(0)) / 2
                    push = (c + pull * 0.85, c + pull * 0.2)
                meshes.append((v, f, rgb, pull))
            view = howto_view(j)
            fit = np.vstack([np.vstack([v, v + pl]) for v, _, _, pl in meshes])
            pics = {}
            for key, k in (("apart", 1.0), ("home", 0.0)):
                img, vw, pid = howto.render([(v + k * pl, f, rgb) for v, f, rgb, pl in meshes], view, 620, 470,
                                            fit=fit)
                items = [(lab, rgb, at + k * pl) for lab, rgb, at, pl, _ in tags]
                for lab, rgb, at, pl, i in tags:
                    if not howto.seen(pid, vw, at + k * pl, i):
                        fails.append(f"how-tos: {lab} is hidden in joint {j}'s {key} picture; turn HOWTO_VIEW['{j}']")
                pics[key] = (img, vw, items) + ((push,) if key == "apart" else ())
            steps = " ".join(e["note"] for q, *_ in ps for e in TEST_PRINTS if e["name"] == q)
            rows.append({"title": f"Joint {j}", "steps": steps, "legend": legend, **pics})
            notes.append(f"how-to: joint {j} drawn on {p['name']} from {', '.join(q for q, *_ in ps if q)}")
        if not rows:
            notes.append(f"how-to: {p['name']} has no joint to draw ({', '.join(x['name'] for x in p['parts'])})")
            continue
        out = folder / f"howto_{p['id']}.png"
        howto.sheet(f"How-to: {p['name']}", f"Drawn from {p['file']}, the meshes sent to the printer. "
                    "The arrow is the push.", rows, out)
        sheets.append({"file": out.name, "title": f"How-to: {p['name']}"})
    return sheets, fails, notes


def mark_on(text, size, origin, x_dir, normal, deep=0.4):
    """A mark cut deep into a face whose outward normal is normal, centred
    on origin, its text running along x_dir (stage 21)."""
    pl = Plane(origin=origin, x_dir=x_dir, z_dir=normal)
    txt = pl * engraving(text, size)
    return extrude(txt, amount=deep, dir=tuple(-c for c in normal))


def biggest(shape):
    """The largest solid of shape (a window cut from a part can leave crumbs)."""
    return max(shape.solids(), key=lambda q: q.volume)


def base_lid_test():
    """Test prints 10, B (stage 21, scb-fa4): the base's lid's snaps whole, as
    the guide asks after Test prints 9's lone hooks slid apart. The lid's rim
    all round: its floor whole TEST_RIM in from the outside, TEST_WEB thick
    inside that (the lid's whole floor keeps it round), the lip, the four arms
    in their slots and the pry notch; underside down as the lid prints. And
    the base's foot all round, up to the LED band's shelf at its full
    thickness, which stiffens the ring as it does the base: its wall, its
    four catches and the corbels' feet, the back's openings closed so the
    ring is whole; bottom down as the base prints. B is cut into each at 135
    degrees, the rim's on its floor inside the lip, the band's on its top:
    set the two marks together and the arms meet their catches.
    Returns [(name, laid solid)]."""
    outer, lip = lid_floor_and_lip()
    a, b_ = ell_ab(P.LID_FLOOR)
    r = P.TEST_RIM
    rim = outer - extrude(Plane.XY.offset(P.TEST_WEB) * Ellipse(a - r, b_ - r), 5.0) + lip
    slots, rooms = base_snap_rooms()
    rim = rim - slots - rooms + base_lid_arms() - base_pry_notch()
    z_top = P.LED_BAND_Z[0] - 1.2                     # the channel floor's underside: the shelf in full
    band = base()[0] & Box(200, 200, z_top - P.LID_FLOOR).moved(Pos(0, 0, (z_top + P.LID_FLOOR) / 2))
    zs = [P.LID_FLOOR + i * (z_top - P.LID_FLOOR) / 4 for i in range(5)]
    band += (ell_loft(zs, 0.0) - ell_loft([P.LID_FLOOR - 1] + zs[1:-1] + [z_top + 1], WALL)) & \
        port_sector(P.LID_FLOOR, z_top)
    band = biggest(band)
    t = math.radians(135.0)
    along = (math.cos(t - math.pi / 2), math.sin(t - math.pi / 2), 0.0)   # each reads round, its top out
    w_in = WALL + P.FIT + 2.0                          # the lip's inner face, in from the outside
    r_m = ell_r((a - (w_in + r) / 2, b_ - (w_in + r) / 2), t)
    rim = test_label("test_base_lid_rim", rim, "B1", 5.5, (r_m * math.cos(t), r_m * math.sin(t), P.LID_FLOOR),
                     along, (0, 0, 1))
    a9, b9 = ell_ab(z_top)
    r_b = ell_r((a9 - LED_W_THICK / 2, b9 - LED_W_THICK / 2), t)
    band = test_label("test_base_lid_band", band, "B2", 7.0, (r_b * math.cos(t), r_b * math.sin(t), z_top),
                      along, (0, 0, 1))
    TEST_MATED["B"] = [("test_base_lid_rim", "the lid's rim", rim, (0, 0, -25)),
                       ("test_base_lid_band", "the base's foot", band, (0, 0, 0))]
    return [("test_base_lid_rim", lay("test_base_lid_rim", rim)), ("test_base_lid_band", lay("test_base_lid_band", band))]


def plate_test(*, depth=3.0):
    """Test prints 10, C (stage 21, scb-aeh): the switch plate's snaps whole.
    The real plate, bottom down as it prints, its six arms standing on the
    bed; and a band of the base round all three corbels' catches and the
    back's tongue slots, from depth below the plate (3.0 on the original C2, deeper for
    fitted switches in plate_fit.py) to 0.6 over
    the lintels, bottom down as the base prints, the back's openings closed
    so the ring is whole. Stage 23 (scb-wmy): C1 is cut into the plate's
    top on the front split, past C's arrow, and C2 into the top of a tab on
    the band's outside there, standing on the bed (the band's own top is
    1.7 wide), so the two sit side by side home. Returns [(name, laid
    solid)]."""
    pl = plate()[0]
    r_c, a_out, z_h, z_c = plate_hook_sizes()
    z0, z1 = PLATE_BOT - depth, z_c + P.PLATE_LINTEL + 0.6
    band = base()[0] & Box(200, 200, z1 - z0).moved(Pos(0, 0, (z0 + z1) / 2))
    zs = [z0 + i * (PLATE_BOT - z0) / 3 for i in range(4)]
    band += ((ell_loft(zs, 0.0) - ell_loft([z0 - 1] + zs[1:-1] + [PLATE_BOT + 1], WALL)) &
             port_sector(z0, PLATE_BOT)) - plate_slots()
    t = math.radians(90.0 + P.SPLIT_TURN)              # the front split, C's arrow's
    u, along = (math.cos(t), math.sin(t)), (math.sin(t), -math.cos(t), 0.0)   # each reads round, its top out
    r0, r1 = min(outside_r(z0, t), outside_r(z1, t)) - 0.6, outside_r(z1, t) + 9.0
    tab = Box(r1 - r0, 14.0, z1 - z0).moved(Pos((r0 + r1) / 2, 0, (z0 + z1) / 2)).moved(Rot(0, 0, math.degrees(t)))
    band = biggest(band + (tab - ell_loft([z0 - 1, (z0 + z1) / 2, z1 + 1], WALL)))
    pl = test_label("test_plate", pl, "C1", 7.0, (34.0 * u[0], 34.0 * u[1], PLATE_TOP), along, (0, 0, 1))
    rm = (outside_r(z1, t) + r1) / 2
    band = test_label("test_plate_band", band, "C2", 6.0, (rm * u[0], rm * u[1], z1), along, (0, 0, 1))
    TEST_MATED["C"] = [("test_plate", "the switch plate", pl, (0, 0, 30)),
                       ("test_plate_band", "the base's band", band, (0, 0, 0))]
    return [("test_plate", lay("test_plate", pl)), ("test_plate_band", lay("test_plate_band", band))]


def board_test():
    """Test prints 10, D (stage 21, scb-aeh): the board on the lid. The lid's
    floor under the board and TEST_BOARD_MARGIN past its edge, with the four
    bosses and their pegs (PEG_D), the four hooks in their slots and the
    pins' reliefs; no ballast pockets or feet's recesses; underside down as
    the lid prints. The real RevA board goes on it. D is cut into the
    floor's top under the board. Returns [(name, laid solid)]."""
    m = P.TEST_BOARD_MARGIN
    cx, cy = pcb_xy(0, 0)
    keep = Cylinder(P.PCB_R + m, 40).moved(Pos(cx, cy, 15)) - \
        Box(200, 100, 50).moved(Pos(cx, cy + P.PCB_FLAT + m + 50, 15))
    w = WALL + P.FIT + 2.0                                      # inside the lid's lip
    (a0, b0), (a1, b1) = ell_ab(P.LID_FLOOR), ell_ab(4.5)
    keep &= extrude(Plane.XY.offset(-1) * Ellipse(min(a0, a1) - w - 0.2, min(b0, b1) - w - 0.2), 40)
    jig = biggest(lid(whole=False)[0] & keep)
    jig = test_label("test_board_jig", jig, "D1", 12.0, (*test_board_mark_xy(), P.LID_FLOOR), (1, 0, 0), (0, 0, 1))
    TEST_MATED["D"] = [(None, "the real RevA board", ref_pcb()[0], (0, 0, 30)),
                       ("test_board_jig", "the lid's floor", jig, (0, 0, 0))]
    return [("test_board_jig", lay("test_board_jig", jig))]


def test_board_mark_xy():
    """Where D goes on the jig's floor (stage 21): under the board, 12 in
    front of its middle, clear of the pins' reliefs and the bosses."""
    return pcb_xy(0.0, -12.0)


def peg_ladder():
    """Test prints 10, E (stage 21, scb-aeh): the board's peg fit, one bar a
    size in PEG_LADDER. Each bar is the lid's floor from H1 to H2, their two
    bosses and a peg on each (64.1 apart, as the board's holes), the pins'
    reliefs let into it; it prints as the lid, underside down. Each size,
    "3.05", is cut into the bar's top between H1's boss and J10's relief.
    Returns [(name, laid solid)]."""
    (x1, y1), (x2, y2) = pcb_xy(*P.PCB_HOLES["H1"]), pcb_xy(*P.PCB_HOLES["H2"])
    L, ang = math.hypot(x2 - x1, y2 - y1), math.degrees(math.atan2(y2 - y1, x2 - x1))
    w = P.BOSS_D + 3.0                               # the bosses' feet
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    out = []
    for d in P.PEG_LADDER:
        bar = Box(L + w, w, P.LID_FLOOR).moved(Rot(0, 0, ang)).moved(Pos(mx, my, P.LID_FLOOR / 2))
        bosses = None
        for x, y in ((x1, y1), (x2, y2)):
            bar += boss(x, y)
            b = Cylinder(P.BOSS_D / 2, 10).moved(Pos(x, y, 5))
            bosses = b if bosses is None else bosses + b
        for f in P.PCB_PIN_FIELDS.values():
            bar -= pin_field(f, P.LID_RELIEF_MARGIN, P.LID_FLOOR - P.LID_RELIEF, P.LID_RELIEF + 1.6) - bosses
        for x, y in ((x1, y1), (x2, y2)):
            pg, g = peg(x, y, d)
            bar = bar - g + pg
        u = math.radians(ang)                        # J10's pins' relief is the bar's middle
        mk = mark(f"{d:.2f}", 6.0, mx - 19.0 * math.cos(u), my - 19.0 * math.sin(u), P.LID_FLOOR, ang)
        held = vol(mk & copy.deepcopy(bar))
        if held < 0.98 * vol(mk):
            sys.exit(f"peg ladder: its {d:.2f} is only {held:.1f} of {vol(mk):.1f} mm3 in the bar")
        bar = engraved(f"test_pegs_{round(d * 100)}", bar, mk, f"{d:.2f}", 0.98 * vol(mk))
        name = f"test_pegs_{round(d * 100)}"         # stage 23 (scb-wmy): E1 to E5, past J10's relief
        bar = test_label(name, bar, f"E{len(out) + 1}", 6.0, (mx + 19.0 * math.cos(u), my + 19.0 * math.sin(u),
                                                              P.LID_FLOOR), (math.cos(u), math.sin(u), 0), (0, 0, 1))
        if round(d * 100) == round(P.PEG_D * 100):
            TEST_MATED["E"] = [(None, "the real RevA board", ref_pcb()[0], (0, 0, 30)), (name, f"the {d:.2f} bar", bar,
                                                                                        (0, 0, 0))]
        out.append((name, lay(name, bar)))
    if "E" not in TEST_MATED:
        sys.exit(f"peg ladder: PEG_D {P.PEG_D} is none of its bars {P.PEG_LADDER}")
    return out


def head_lid_test():
    """Test prints 10, A (stage 21, scb-fa4): the head's lid's snaps whole.
    The lid, its arms and its crush ribs, TEST_LID_THIN taken off its inside
    face away from the arms' posts; no rocker opening (the rocker moves to
    the head's underside, scb-s0v); outer face down as it prints. And the
    body's back round the opening, cut 1.0 in front of the arms' tops: the
    back's rounds, the walls, the four ribs and their lips, the pry notch;
    the socket's sleeve left out over the floor; front down (its cut face on
    the bed) as the body prints. Each hook's rib is held by the back it
    joins, as in the body. Stage 23 (scb-wmy): A1 is cut into the lid's
    inside, bottom right seen from behind (5 in from the rib, so a wider
    font stays on the thinned part), and A2 into the bottom right
    rib's inner face, so A1 stands over A2 home (until then an A on each,
    the frame's on its right side's outside). Returns [(name, laid solid)]."""
    (cx, cy, cz), (w, d, h) = head_box()
    hx, hz, y_out = head_seam()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    y_cut = y_top + 1.0
    frame = head_local(guide=False)[0] & Box(w + 2, y_cut - y_out + 1, h + 2).moved(
        Pos(cx, (y_cut + y_out - 1) / 2, cz))
    r_sl = P.SPIGOT_R + P.FIT + P.SLEEVE_WALL
    frame -= Box(2 * (r_sl + 1.5), 200, P.STEM_SPIGOT_L + 4).moved(
        Pos(0, 0, HEAD_Z0 + P.HEAD_WALL + 0.01 + (P.STEM_SPIGOT_L + 4) / 2))  # the sleeve, over the floor
    frame = biggest(frame)
    t, F = P.HEAD_WALL, P.FIT
    lid_ = Box(2 * hx - 2 * F, t, 2 * hz - 2 * F).moved(Pos(cx, y_out + t / 2, cz)) + lid_crush_ribs()
    thin = P.TEST_LID_THIN
    lid_ -= Box(2 * (hx - 5.0), thin + 1, 2 * 21.0).moved(Pos(cx, y_p - thin + (thin + 1) / 2, cz))
    lid_ += lid_arms()
    # A1 on the lid's thinned inside, A2 on the bottom right rib's inner face (from behind: x
    # +; A's arrow on the real parts is on the left), each reading from the front, its top up
    x_r = P.LID_SNAP_X - P.LID_RIB[0] / 2
    lid_ = test_label("test_head_lid", lid_, "A1", 12.0, (x_r - 5.0, y_p - thin, prn_z() - a_out + P.HOOK_T + 13.0),
                      (-1, 0, 0), (0, 1, 0))
    frame = test_label("test_head_lid_frame", frame, "A2", 6.0, (x_r, y_g - 4.0, prn_z() - A - 0.9 - 3.0),
                       (0, -1, 0), (-1, 0, 0))
    TEST_MATED["A"] = [("test_head_lid", "the lid", lid_, (0, -40, 0)),
                       ("test_head_lid_frame", "the body's back", frame, (0, 0, 0))]
    # laid as each prints: Rot(90) takes (x, y, z) to (x, -z, y), the lid's outer face down;
    # Rot(-90) takes them to (x, z, -y), the body's front down
    return [("test_head_lid", lay("test_head_lid", lid_, Rot(90, 0, 0))),
            ("test_head_lid_frame", lay("test_head_lid_frame", frame, Rot(-90, 0, 0)))]


def test_led_channel():
    """Front arc with the production shelf and full-height F backing.
    Print bottom down. Insert from above with the lenses facing out.
    """
    b = base()[0]
    z_strip = P.LED_BAND_Z[0] + P.LED_STRIP_W / 2
    lo = P.LED_BAND_Z[0]
    z0 = P.LID_FLOOR
    z1 = lo + P.LED_STRIP_W + 2.0
    mid = 45.0 + P.SPLIT_TURN                      # between two corbels, which turn with the splits
    c = math.radians(mid)
    r = ell_r(ell_ab(z_strip), c) - P.LED_F_COVER - .22
    h = P.TEST_LED_ARC / 2 / r
    R = 80
    wedge = extrude(Plane.XY.offset(z0) * make_face(Polyline(
        (0, 0), (R * math.cos(c - h), R * math.sin(c - h)), (R * math.cos(c), R * math.sin(c)),
        (R * math.cos(c + h), R * math.sin(c + h)), close=True)), z1 - z0)
    piece = b & wedge
    strip = led_path()[0] & wedge
    if vol(piece & strip) > 0.001:
        sys.exit(f"LED channel test: the strip does not fit the channel ({vol(piece & strip):.2f} mm3)")
    return laid(piece.moved(Rot(0, 0, -mid)))
