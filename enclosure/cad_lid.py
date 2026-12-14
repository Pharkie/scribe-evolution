"""Scribe Evolution enclosure — lid."""
from __future__ import annotations

import params as P
import math
import sys
from build123d import Axis, Box, Circle, Cone, Cylinder, Plane, Polyline, Pos, Rectangle, Rot, extrude, make_face
from cad_arrows import cut_arrows
from cad_base import CORBEL_ANGLES, corbel_rs, ell_r, oval
from cad_common import BOARD_TOP, BOARD_Z, HERE, WALL, cached, ell_ab, ell_loft, named
from cad_head_lid import hook_profile
from cad_pcb import pcb_box, pcb_xy, pin_field


def lid_floor_and_lip():
    """The lid's floor, the base's outside from the bed to LID_FLOOR, and its
    lip, a ring from WALL + FIT to 2.0 further in, up to z 4.5: (floor, lip)."""
    outer = ell_loft([0.0, 2.05, 4.0], 0.0) & Box(200, 200, P.LID_FLOOR).moved(Pos(0, 0, P.LID_FLOOR / 2))
    lip_z1 = 4.5
    lip = ell_loft([P.LID_FLOOR, lip_z1], WALL + P.FIT) - ell_loft([P.LID_FLOOR - 1, lip_z1 + 1], WALL + P.FIT + 2.0)
    return outer, lip


def lid(whole=True):
    """The base's lid; not whole, without its ballast pockets and the feet's
    recesses (Test prints 10's D, stage 21: cut short, a recess's roof hung
    out over the bed). Built once per change to what it is made from, then read
    from the shape cache (cached; scb-0m9s: every check that took lid() rebuilt it, 15 s each)."""
    shell = cached("lid", lid_whole_shell) if whole else cached("lid_part", lid_part_shell)
    return [named(shell, "Lid with PCB bosses", "white")]


def lid_whole_shell():
    return lid_shell(True)


def lid_part_shell():
    return lid_shell(False)


def lid_shell(whole):
    outer, lip = lid_floor_and_lip()
    plate_ = outer + lip
    bosses = None
    for n, (hx, hy) in P.PCB_HOLES.items():
        x, y = pcb_xy(hx, hy)
        plate_ += boss(x, y)
        b = Cylinder(P.BOSS_D / 2, 10).moved(Pos(x, y, 5))
        bosses = b if bosses is None else bosses + b
    # the ballast pockets' walls (stage 18, scb-apk), cut off the pins' fields below
    if whole:
        fill, raised = ballast_solids()
        v0 = plate_.volume
        plate_ += raised
        if plate_.volume < v0:              # a fuse that fails leaves a fragment (stage 18: 22 mm3 of lid)
            sys.exit(f"lid: the ballast pockets' walls did not fuse ({v0:.0f} to {plate_.volume:.0f} mm3)")
    # stage 6: the board sits 1.15 lower (rocker option R1), so the floor is
    # let down LID_RELIEF under each connector's pins, and the bosses' 45
    # degree feet cut back where pins come near (J1's legs, 4.8 from H4)
    for f in P.PCB_PIN_FIELDS.values():
        plate_ -= pin_field(f, P.LID_RELIEF_MARGIN, P.LID_FLOOR - P.LID_RELIEF, P.LID_RELIEF + 1.6) - bosses
    # stage 22 (scb-21j): and between two reliefs that come within two lines of each other,
    # which left a ridge of floor under two lines (whole only: Test prints 10's D stays as it is)
    for g in pin_gaps() if whole else ():
        plate_ -= extrude(Plane.XY.offset(P.LID_FLOOR - P.LID_RELIEF) * g, P.LID_RELIEF + 1.6) - bosses
    if whole:
        plate_ -= fill                      # the pockets, open upwards (they print so)
    # the board's fixing (stage 21, scb-aeh): a peg on each boss, in a groove for its root's
    # round, and four hooks over its edge in their slots (until then a screw into an insert)
    pg, grooves = pegs()
    plate_ = plate_ - grooves + pg
    arms_b, slots_b = board_hooks()
    plate_ = plate_ - slots_b + arms_b
    # the feet's recesses (scb-wza)
    for ang in P.FOOT_ANGLES if whole else ():
        x, y = foot_xy(ang)
        plate_ -= Cylinder(P.FOOT[0] / 2 + 0.2, P.FOOT_RECESS + 1).moved(Pos(x, y, (P.FOOT_RECESS - 1) / 2))
    # the snaps (stage 19, scb-yx3): the lip and the floor cut away round each
    # arm, the arms put in standing on the bed, and the pry notch at the back
    slots, rooms = base_snap_rooms()
    plate_ -= slots + rooms
    plate_ += base_lid_arms()
    plate_ -= base_pry_notch()
    if whole:                               # stage 23 (scb-6cl): B's, on the ballast's rim
        plate_ = cut_arrows(plate_, "lid")
    return plate_


# ---------------------------------------------------------------- the base's lid snaps (stage 19)
def base_snap_heights():
    """The base's lid's snaps' heights (stage 19, scb-yx3): (z_g, h0, z_lead).
    Each catch's face rises from the base's foot to z_g, then its top goes 45
    degrees back into the wall; each hook's back face starts at h0 on the
    arm's outer face, HOOK_FIT + HOOK_PRELOAD under z_g, so with the arm
    bent the preload it lies on the catch's top (17c's y_g); its lead-in
    meets the arm again at z_lead."""
    z_g = P.LID_FLOOR + P.BASE_CATCH[2]
    h0 = z_g - P.HOOK_FIT - P.HOOK_PRELOAD
    return z_g, h0, hook_profile(0.0, h0)[-1][1]


def wall_r(z, phi):
    """The base wall's inside at height z and polar angle phi (radians)."""
    a, b = ell_ab(z)
    return ell_r((a - WALL, b - WALL), phi)


def catch_r(phi):
    """A catch's face at polar angle phi (radians): BASE_CATCH[1] inside the
    wall's inside at the hook's top, where the wall leans in most over the
    hook. The arm's outer face is HOOK_FIT inside it."""
    return wall_r(base_snap_heights()[2], phi) - P.BASE_CATCH[1]


def base_snap_at():
    """Each snap (stage 19): (degrees, turn, then radians: its hook's middle,
    the arm's tip, its root, its post's far end, the slot's end SNAP_END past
    the tip), from BASE_SNAP_ANGLES and BASE_SNAP_TURN, along the arm's outer
    face. The one hook (stage 21): HOOK_W flush with the tip, HOOK_ARM from
    the root."""
    out = []
    for ang, sd in zip(P.BASE_SNAP_ANGLES, P.BASE_SNAP_TURN):
        ph = math.radians(ang)
        r = catch_r(ph) - P.HOOK_FIT
        tip = ph + sd * P.HOOK_W / 2 / r
        root = tip - sd * P.HOOK_ARM / r
        out.append((ang, sd, ph, tip, root, root - sd * P.HOOK_POST / r, tip + sd * P.SNAP_END / r))
    return out


def arc_face(t0, t1, r_in, r_out):
    """A face between radii r_in(phi) and r_out(phi) (functions or numbers),
    polar angles t0 to t1 (radians), sampled about every 0.5 mm."""
    lo, hi = min(t0, t1), max(t0, t1)
    n = max(4, int((hi - lo) * 100) + 1)
    ri = r_in if callable(r_in) else (lambda t: r_in)
    ro = r_out if callable(r_out) else (lambda t: r_out)
    ts = [lo + (hi - lo) * i / n for i in range(n + 1)]
    pts = [(ro(t) * math.cos(t), ro(t) * math.sin(t)) for t in ts] + \
          [(ri(t) * math.cos(t), ri(t) * math.sin(t)) for t in reversed(ts)]
    return make_face(Polyline(*pts, close=True))


def arc_band(t0, t1, r_in, r_out, z0, z1):
    """arc_face() from z0 to z1."""
    return extrude(Plane.XY.offset(z0) * arc_face(t0, t1, r_in, r_out), z1 - z0)


def arm_out(t):
    """A base lid's arm's outer face at polar angle t: HOOK_FIT inside its catch's."""
    return catch_r(t) - P.HOOK_FIT


def arm_back(t):
    """The room behind an arm, HOOK_ROOM inside it: where the slot and the lip's gap start."""
    return arm_out(t) - P.HOOK_T - P.HOOK_ROOM


def base_hook(ph):
    """The one hook on the arm at polar angle ph (radians), HOOK_W wide."""
    h0 = base_snap_heights()[1]
    prof = hook_profile(arm_out(ph), h0)
    hk = extrude(make_face(Polyline(*[(r, 0, z) for r, z in prof], close=True)), amount=P.HOOK_W / 2, both=True,
                 dir=(0, 1, 0))
    return hk.moved(Rot(0, 0, math.degrees(ph)))


def base_lid_hooks():
    """The base's lid's four hooks alone (stage 19)."""
    out = None
    for snap in base_snap_at():
        hk = base_hook(snap[2])
        out = hk if out is None else out + hk
    return out


def peg(x, y, d):
    """A peg d across on the boss at (x, y) (stage 21, scb-aeh), from the
    boss's top up through the board's hole to PEG_TIP over the board, its
    tip a PEG_CHAMFER 45 degree chamfer, its root a PEG_FILLET round in a
    groove as wide and deep let into the boss's top, so the board sits flat
    on the boss. It prints standing. Returns (peg, groove)."""
    from build123d import Torus
    r, f, c = d / 2, P.PEG_FILLET, P.PEG_CHAMFER
    z0, z1 = BOARD_Z - f, BOARD_TOP + P.PEG_TIP
    g = Cylinder(r + f, f + 0.01).moved(Pos(x, y, BOARD_Z - f / 2 + 0.005))
    pg = Cylinder(r, z1 - c - z0).moved(Pos(x, y, z0 + (z1 - c - z0) / 2))
    pg += Cone(r, r - c, c).moved(Pos(x, y, z1 - c / 2))
    pg += Cylinder(r + f, f).moved(Pos(x, y, z0 + f / 2)) - Torus(r + f, f).moved(Pos(x, y, BOARD_Z))
    return pg, g


def pegs():
    """The board's pegs (stage 21, scb-aeh): peg() on each boss, PEG_D
    across. Returns (pegs, grooves)."""
    pegs_ = grooves = None
    for hx, hy in P.PCB_HOLES.values():
        pg, g = peg(*pcb_xy(hx, hy), P.PEG_D)
        pegs_ = pg if pegs_ is None else pegs_ + pg
        grooves = g if grooves is None else grooves + g
    return pegs_, grooves


def boss(x, y):
    """A board boss on the lid's floor at (x, y): BOSS_D across, BOSS_H tall,
    on a 45 degree foot 1.5 out."""
    b = Cylinder(P.BOSS_D / 2, P.BOSS_H).moved(Pos(x, y, P.LID_FLOOR + P.BOSS_H / 2))
    return b + Cone(P.BOSS_D / 2 + 1.5, P.BOSS_D / 2, 1.5).moved(Pos(x, y, P.LID_FLOOR + 0.75))


def board_hook_at():
    """The board's hooks (stage 21, scb-aeh), from BOARD_HOOKS, in the board's
    frame (its centre at the origin): for each, (kind, (the arm's inner face,
    out from the centre or the flat's y), and the arm's span along the edge:
    (its tip, root, post's far end, the slot's end), radians on the round
    edge or x on the flat; the hook's middle; its turn)."""
    out = []
    for kind, at, sd in P.BOARD_HOOKS:
        if kind == "arc":
            a_in = P.PCB_R + P.HOOK_FIT
            u = 1.0 / a_in
            ph = math.radians(at)
        else:
            a_in = P.PCB_FLAT + P.HOOK_FIT
            u = 1.0
            ph = at
        tip = ph + sd * P.HOOK_W / 2 * u
        root = tip - sd * P.HOOK_ARM * u
        out.append((kind, a_in, (tip, root, root - sd * P.HOOK_POST * u, tip + sd * P.SNAP_END * u), ph, sd))
    return out


def board_hook_band(kind, t0, t1, r0, r1, z0, z1):
    """A band of the board's edge (stage 21), board frame then moved to the
    world: between t0 and t1 along the edge (radians round it, or x along
    the flat) and r0 to r1 out (from its centre, or y)."""
    if kind == "arc":
        s = arc_band(t0, t1, r0, r1, z0, z1)
    else:
        lo, hi = min(t0, t1), max(t0, t1)
        s = Box(hi - lo, r1 - r0, z1 - z0).moved(Pos((lo + hi) / 2, (r0 + r1) / 2, (z0 + z1) / 2))
    return s.moved(Pos(*pcb_xy(0, 0), 0))


def board_hook(kind, a_in, ph):
    """The one hook on a board hook's arm, HOOK_W wide round ph, over the
    board's edge: its back face, 45 degrees from the push, an underside as
    the lid prints, leaves the arm HOOK_FIT + HOOK_PRELOAD under the board's
    top, so with the arm bent the preload it lies on the board's top edge
    and holds it down. World frame."""
    y0 = BOARD_TOP - P.HOOK_FIT - P.HOOK_PRELOAD
    prof = [(a_in - o, z) for o, z in hook_profile(0.0, y0)]
    w = P.HOOK_W
    if kind == "arc":
        hk = extrude(make_face(Polyline(*[(r, 0, z) for r, z in prof], close=True)), amount=w / 2, both=True,
                     dir=(0, 1, 0)).moved(Rot(0, 0, math.degrees(ph)))
    else:
        hk = extrude(make_face(Polyline(*[(ph - w / 2, y, z) for y, z in prof], close=True)), amount=w,
                     dir=(1, 0, 0))
    return hk.moved(Pos(*pcb_xy(0, 0), 0))


def board_hooks(hooks=True):
    """The lid's four hooks over the board's edge (stage 21, scb-aeh): each
    arm HOOK_T thick, HOOK_FIT outside the board's edge, HOOK_ARM from its
    root to its tip, standing on the bed to BOARD_HOOK_TOP in a slot through
    the floor, from BASE_SNAP_OUT under the board's edge to HOOK_ROOM behind
    the arm, and on HOOK_POST past its root on the floor. World frame.
    Returns (arms with their hooks, slots)."""
    arms = slots = None
    for kind, a_in, (tip, root, post, end), ph, sd in board_hook_at():
        a_out = a_in + P.HOOK_T
        arm = board_hook_band(kind, post, tip, a_in, a_out, 0.0, P.BOARD_HOOK_TOP)
        if hooks:
            arm += board_hook(kind, a_in, ph)
        sl = board_hook_band(kind, root, end, a_in - P.BASE_SNAP_OUT, a_out + P.HOOK_ROOM, -1.0,
                             P.LID_FLOOR + 0.01)
        arms = arm if arms is None else arms + arm
        slots = sl if slots is None else slots + sl
    return arms, slots


def board_hook_rooms():
    """Each board hook's arm, post, slot and the room behind it, from the bed
    up to BOARD_HOOK_TOP: what the ballast pockets keep clear of (stage 21)."""
    out = None
    for kind, a_in, (tip, root, post, end), ph, sd in board_hook_at():
        r = board_hook_band(kind, post, end, a_in - P.BASE_SNAP_OUT, a_in + P.HOOK_T + P.HOOK_ROOM, 0.0,
                            P.BOARD_HOOK_TOP)
        out = r if out is None else out + r
    return out


def base_lid_arms(hooks=True):
    """The base's lid's four snap arms (stage 19, scb-yx3; stage 21 the one
    hook's): each a piece of the lid's lip, HOOK_T thick, HOOK_FIT inside its
    catch's face, HOOK_ARM from its root to its tip; it stands on the bed in
    its slot through the floor, up to BASE_SNAP_TOP, and goes on HOOK_POST
    past its root as its post, on the floor and against the lip's end; the
    hook at its tip."""
    out = None
    for ang, sd, ph, tip, root, post, end in base_snap_at():
        s = arc_band(post, tip, lambda t: arm_out(t) - P.HOOK_T, arm_out, 0.0, P.BASE_SNAP_TOP)
        if hooks:
            s += base_hook(ph)
        out = s if out is None else out + s
    return out


def base_snap_rooms():
    """(slots, rooms): what is cut from the lid round each arm (stage 19). The
    slot through the floor, from HOOK_ROOM inside the arm to BASE_SNAP_OUT
    outside it, from its root to SNAP_END past its tip, so the arm stands on
    the bed free but at its root; and the lip over the same span, from the
    room behind the arm outwards, where the catch comes down past the arm."""
    slots = rooms = None
    for ang, sd, ph, tip, root, post, end in base_snap_at():
        s = arc_band(root, end, arm_back, lambda t: arm_out(t) + P.BASE_SNAP_OUT, -1.0, P.LID_FLOOR + 0.01)
        r = arc_band(root, end, arm_back, 70.0, P.LID_FLOOR, 10.0)
        slots = s if slots is None else slots + s
        rooms = r if rooms is None else rooms + r
    return slots, rooms


def base_catches():
    """The base's four catches (stage 19, scb-yx3), 17c's ribs' lips: each
    BASE_CATCH[0] wide round its hook, a block on the wall's inside from the
    base's foot (on the bed), its face at catch_r() straight up to z_g, then
    its top 45 degrees back into the wall. Kept 1.0 inside the base's outside."""
    z0 = P.LID_FLOOR
    z_g = base_snap_heights()[0]
    out = None
    for ang, sd, ph, *_ in base_snap_at():
        r = catch_r(ph)
        prof = [(r, z0), (r, z_g), (r + 6, z_g + 6), (r + 6, z0)]
        c = extrude(make_face(Polyline(*[(x, 0, z) for x, z in prof], close=True)), amount=P.BASE_CATCH[0] / 2,
                    both=True, dir=(0, 1, 0)).moved(Rot(0, 0, ang))
        out = c if out is None else out + c
    zs = [z0] + [row[0] for row in P.BASE_ELLIPSES if z0 + 0.5 < row[0] < 12.0] + [12.0]
    return out & ell_loft(zs, 1.0)


def base_pry_notch():
    """The pry notch (stage 19): in the lid's rim at BASE_PRY[2] (the back),
    BASE_PRY[0] wide and [1] deep, from 0.1 inside the base wall's inside
    (the lip's outside at its foot, which it leaves whole) out through the
    rim, under the base's foot: a coin in it levers the lid down off it."""
    w, d, ang = P.BASE_PRY
    r_in = wall_r(P.LID_FLOOR, math.radians(ang)) - 0.1
    return Box(20, w, d + 1).moved(Pos(r_in + 10, 0, P.LID_FLOOR - d + (d + 1) / 2)).moved(Rot(0, 0, ang))


_BALLAST = {}


def ballast_top():
    """The pockets' rim and the epoxy's level: BALLAST_BOARD_CLEAR under the board."""
    return BOARD_Z - P.BALLAST_BOARD_CLEAR


def antenna_box():
    """The ESP32-S3-MINI-1's antenna: the last ANTENNA_L of U5 at its +y end
    (over the board's flat), world (x0, y0, x1, y1)."""
    x0, y0, _, x1, y1, _ = pcb_box("U5")
    return x0, y1 - P.ANTENNA_L, x1, y1


def pin_face(f, grow):
    """A connector's pins under the board (PCB_PIN_FIELDS) in plan, as the
    rounded box round its pads, grown by grow (pin_field's outline)."""
    x0, y0, x1, y1, r = f
    r += grow
    (x0, y0), (x1, y1) = pcb_xy(x0, y0), pcb_xy(x1, y1)
    s = Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(x1 - x0 + 2 * r, y1 - y0 + 0.001) if y1 > y0 else None
    if x1 > x0:
        q = Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(x1 - x0, y1 - y0 + 2 * r)
        s = q if s is None else s + q
    for x in {x0, x1}:
        for y in {y0, y1}:
            c = Pos(x, y) * Circle(r)
            s = c if s is None else s + c
    return s


def closing_gaps(shapes):
    """Where two of shapes (faces in plan) come within a little over THIN
    of each other (stage 22, scb-21j): the pieces a closing by a disc that
    wide adds between them, each a face. Whatever is left between them is
    narrower than two lines, so it goes too."""
    from build123d import Kind, offset
    sys.path.insert(0, str(HERE))
    from slicecheck import THIN
    d = THIN / 2 + 0.05
    grown = [f_ for s_ in shapes for f_ in offset(s_, d, kind=Kind.ARC).faces()]
    merged, kept = grown[0], shapes[0]
    for f_ in grown[1:]:
        merged = merged + f_                       # those that now overlap shrink back as one
    for s_ in shapes[1:]:
        kept = kept + s_
    gaps = offset(merged.clean(), -d, kind=Kind.ARC) - kept
    return [f_ for f_ in gaps.faces() if f_.area > 0.05]     # the closing's own rounding aside


def pin_gaps():
    """closing_gaps of the pins' reliefs under the board (stage 22, scb-21j:
    between J11's and J12's, and J1's and J12's, a ridge of the lid's floor
    0.6 wide and LID_RELIEF tall was left)."""
    if "pin_gaps" not in _BALLAST:
        _BALLAST["pin_gaps"] = closing_gaps([pin_face(f, P.LID_RELIEF_MARGIN) for f in P.PCB_PIN_FIELDS.values()])
    return _BALLAST["pin_gaps"]


def ballast_faces():
    """The lid's ballast pockets in plan (stage 18, scb-apk), as (void, wall):
    void, where the filler goes, is everything inside the lid's lip (at the
    pockets' rim, BALLAST_WALL in) that keeps BALLAST_WALL from the board's
    pins (and their LID_RELIEF_MARGIN), the lid's bosses, the base's corbels
    (FIT past them), the snaps (stage 19: their arms, posts and rooms), and ANTENNA_KEEPOUT from the antenna;
    wall is the rest of the region, raised to the rim but where the lid must
    stay down (the pins, the corbels, the snaps). Under the board and round
    it."""
    if "faces" in _BALLAST:
        return _BALLAST["faces"]
    from build123d import offset
    top = ballast_top()
    a, b = ell_ab(top)
    lip = WALL + 2 * P.FIT + 2.0                    # the lid's lip's inside (lid_lip_room)
    region = oval(a - lip, b - lip)
    w = P.BALLAST_WALL
    keep_void, keep_wall = [], []

    for f in P.PCB_PIN_FIELDS.values():
        keep_void.append(pin_face(f, P.LID_RELIEF_MARGIN + w))
        keep_wall.append(pin_face(f, P.LID_RELIEF_MARGIN))
    boss_r = P.BOSS_D / 2 + 1.5 + 0.3                # past the boss's 45 degree foot (on its edge, the fuse fails)
    bosses = None
    for hx, hy in P.PCB_HOLES.values():
        c = Pos(*pcb_xy(hx, hy)) * Circle(boss_r)
        bosses = c if bosses is None else bosses + c
        keep_void.append(Pos(*pcb_xy(hx, hy)) * Circle(boss_r + 0.01))
    for ang in CORBEL_ANGLES:                       # the corbels' pillars come down to the lid
        r_in, r_p, c = corbel_rs(ang)
        r0 = max(r_in, r_p) - P.FIT
        rect = Rot(0, 0, ang) * Pos((r0 + 70) / 2, 0) * Rectangle(70 - r0, P.CORBEL_W + 2 * P.FIT)
        keep_void.append(offset(rect, w))
        keep_wall.append(rect)
    for ang, sd, ph, tip, root, post, end in base_snap_at():     # stage 19: each snap's arm, post and room
        room = arc_face(post, end, arm_back, 70.0)
        keep_void.append(offset(room, w))
        keep_wall.append(room)
    for face_ in board_hook_rooms().faces().filter_by(Axis.Z):      # stage 21: the board's hooks
        if face_.center().Z < 0.01:
            room = face_
            keep_void.append(offset(room, w))
            keep_wall.append(room)
    x0, y0, x1, y1 = antenna_box()
    keep_void.append(offset(Pos((x0 + x1) / 2, (y0 + y1) / 2) * Rectangle(x1 - x0, y1 - y0), P.ANTENNA_KEEPOUT))
    void = offset(region, -w)
    for k in keep_void:
        void = void - k
    # the walls: all the rest of the region, but where the lid must stay
    # down (an offset of void, with its holes, came out wrong: walls missing
    # round J7's, J8's and J9's pins)
    wall = region
    for k in keep_wall:
        wall = wall - k
    # stage 22 (scb-21j): where two of those come within two lines of each other they left a
    # sliver of wall between them, under two lines (0.57 between J11's and J12's pins, 0.60
    # between J1's and J12's, the thin-wall scan): the wall there is two lines or none
    for g in closing_gaps(keep_wall):
        wall = wall - g
    wall = wall.fix()                       # its cuts can leave an invalid face, which no fuse takes
    if not (void.is_valid and wall.is_valid):
        sys.exit("ballast: the pockets' outline is not a valid face")
    _BALLAST["faces"] = (void, wall)
    return void, wall


def ballast_solids():
    """(fill, raised): the shot and epoxy in the pockets, from BALLAST_FLOOR
    over the bed to ballast_top(), the floor kept over each foot's recess;
    and the pockets' walls, up from the lid's floor to the same rim."""
    if "solids" in _BALLAST:
        return _BALLAST["solids"]
    void, wall = ballast_faces()
    top = ballast_top()
    fill = extrude(Plane.XY.offset(P.BALLAST_FLOOR) * void, top - P.BALLAST_FLOOR)
    for ang in P.FOOT_ANGLES:
        x, y = foot_xy(ang)
        fill -= Cylinder(P.FOOT[0] / 2 + 0.2 + P.BALLAST_FLOOR, P.FOOT_RECESS + P.BALLAST_FLOOR).moved(
            Pos(x, y, (P.FOOT_RECESS + P.BALLAST_FLOOR) / 2))
    raised = extrude(Plane.XY.offset(P.LID_FLOOR - 0.01) * wall, top - P.LID_FLOOR + 0.01)
    _BALLAST["solids"] = (fill, raised)
    return fill, raised


def lid_hardware():
    """The feet, for the viewer and the checks: each bumper in its recess
    (stage 19: the six magnets went, scb-yx3), a dome FOOT[0] across at its
    flat base, stuck to the recess's floor, and FOOT[1] tall (stage 22, the
    ordered bumpers' listing; until then a cylinder)."""
    from build123d import Sphere
    feet = None
    fd, fh = P.FOOT
    R = ((fd / 2) ** 2 + fh * fh) / (2 * fh)       # the dome's sphere
    for ang in P.FOOT_ANGLES:
        x, y = foot_xy(ang)
        f = Sphere(R).moved(Pos(x, y, P.FOOT_RECESS - fh + R)) & \
            Box(fd + 2, fd + 2, fh).moved(Pos(x, y, P.FOOT_RECESS - fh / 2))
        feet = f if feet is None else feet + f
    return [named(feet, f"Feet ({len(P.FOOT_ANGLES)} clear domed bumpers, {fd:g} x {fh:g})", "comp")]


def foot_xy(ang):
    t = math.radians(ang)
    r = ell_r(ell_ab(0.0), t) - P.FOOT_RIM - P.FOOT[0] / 2 - 0.2
    return r * math.cos(t), r * math.sin(t)


def LID_FLOOR_PLAIN_GAP():
    return BOARD_Z - P.PCB_UNDER_MAX - P.LID_FLOOR
