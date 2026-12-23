"""Scribe Evolution enclosure — head lid."""
from __future__ import annotations

import params as P
import math
from build123d import Box, Cylinder, Polyline, Pos, Rot, extrude, make_face
from cad_arrows import cut_arrows
from cad_head import head_outer, head_seam, led_y
from cad_plate import beam, slide
from cad_printer import head_box, prn_z


def lid_snap_sizes():
    """The lid's snaps along y and out from the head's middle (stage 17c,
    scb-2aw; stage 21 the one hook, scb-fa4): (y_p the lid's inside face,
    y_top each arm's top, A the rib's lip's inner face, B the rib's inner
    face over the printer, a_out each arm's outer face, y_g where the lip's
    45 degree back face meets its inner face). The hook's back face starts
    0.2 over the arm's underside at its tip (lid_hook_y0) and rises HOOK_BACK
    out, HOOK_PROUD proud, then its tip, then the lead-in back to the arm.
    With the arm bent HOOK_PRELOAD, its back face lies on the lip's. The lip
    is HOOK_PROUD + 0.2 deep, so the hook's tip clears the rib behind it by
    0.3 with the arm straight. Head frame."""
    hx, hz, y_out = head_seam()
    y_p = y_out + P.HEAD_WALL
    y_top = y_p + P.SNAP_SLIT + P.HOOK_ARM + P.SNAP_H
    B = P.PRN_DRAWING_WH[1] / 2 + P.LID_RIB[1]
    A = B - (P.HOOK_PROUD + 0.2) - P.LID_LIP_IN
    a_out = A - P.HOOK_FIT
    y_g = y_top - P.SNAP_H + 0.2 + P.HOOK_FIT + P.HOOK_PRELOAD
    return y_p, y_top, A, B, a_out, y_g


def snap_wall(sz):
    """The head's inside over (sz 1) or under (-1) the printer's middle, which
    the snaps are measured from (scb-o7h4: the printer sits HEAD_PRN_UP over
    the head's middle)."""
    return P.HEAD_BOX[2] / 2 - sz * P.HEAD_PRN_UP - P.HEAD_WALL


def lid_hook_y0():
    """Where each lid hook's back face leaves its arm, y (stage 21)."""
    return lid_snap_sizes()[1] - P.SNAP_H + 0.2


def lid_snap_at():
    """Each snap: (sx, sz, the hook's middle x, the arm's root x, its tip x),
    the top pair then the bottom pair. Each arm runs outwards from its root,
    its hook at its tip (stage 21: the one hook, HOOK_W flush with the tip)."""
    out = []
    for sz in (1, -1):
        for sx in (-1, 1):
            xh = sx * P.LID_SNAP_X
            xt = xh + sx * P.HOOK_W / 2
            out.append((sx, sz, xh, xt - sx * P.HOOK_ARM, xt))
    return out


def hook_profile(a_out, y0, back=None):
    """The one hook in section (stage 21, scb-fa4), as (out, along the push):
    from the arm's outer face a_out, its back face leaving the arm at y0 and
    going HOOK_PROUD out at back degrees from the push (HOOK_BACK), its tip
    HOOK_TIP, then the HOOK_LEAD lead-in back to the arm; 0.3 into the arm.
    Until stage 21 this was 17c's hook: SNAP_HOOK (0.6) proud, 45 and 30."""
    h = P.HOOK_PROUD
    b = P.HOOK_BACK if back is None else back
    y1 = y0 + (h / math.tan(math.radians(b)) if b < 89.99 else 0.0)
    lead = h / math.tan(math.radians(P.HOOK_LEAD))
    return [(a_out - 0.3, y0), (a_out, y0), (a_out + h, y1), (a_out + h, y1 + P.HOOK_TIP),
            (a_out, y1 + P.HOOK_TIP + lead), (a_out - 0.3, y1 + P.HOOK_TIP + lead)]


def lid_hook(sx, sz, xh):
    """One arm's hook, HOOK_W wide round xh, 0.3 into the arm. Head frame."""
    cz = prn_z()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    prof = hook_profile(a_out, lid_hook_y0())
    w = P.HOOK_W
    return extrude(make_face(Polyline(*[(xh - w / 2, y, cz + sz * o) for o, y in prof], close=True)), amount=w,
                   dir=(1, 0, 0))


def lid_arms(hooks=True):
    """The lid's four snap arms on their posts (stage 17c, scb-2aw; stage 21
    the one hook's arm): each HOOK_T thick, HOOK_ARM long from its root to its
    tip, its underside rising 45 degrees from SNAP_SLIT over the lid at the
    root, SNAP_H tall at the tip; its post HOOK_POST along the edge and
    thick, standing on the lid; the hook at its tip. Head frame."""
    cz = prn_z()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    t, ps = P.HOOK_T, P.HOOK_POST
    out = None
    for sx, sz, xh, xr, xt in lid_snap_at():
        y_u = y_p + P.SNAP_SLIT
        prof = [(xr, y_u), (xt, y_u + P.HOOK_ARM), (xt, y_top), (xr - sx * 0.01, y_top), (xr - sx * 0.01, y_u)]
        o0 = a_out - t
        arm = extrude(make_face(Polyline(*[(x, y, cz + sz * o0) for x, y in prof], close=True)), amount=t, dir=(0, 0, sz))
        post = Box(ps, y_top - y_p + 0.01, ps).moved(Pos(xr - sx * ps / 2, (y_top + y_p - 0.01) / 2, cz + sz * (a_out - ps / 2)))
        s = arm + post
        if hooks:
            s += lid_hook(sx, sz, xh)
        out = s if out is None else out + s
    return out


def lid_hooks():
    """The four hooks alone (stage 17c), head frame."""
    out = None
    for sx, sz, xh, xr, xt in lid_snap_at():
        h_ = lid_hook(sx, sz, xh)
        out = h_ if out is None else out + h_
    return out


def lid_snap_forces():
    """The head's lid's snaps: hook_forces() for an arm whose height falls
    from HOOK_ARM + SNAP_H at the root to SNAP_H at the tip (the 45 degree
    underside)."""
    return hook_forces(lambda s: P.SNAP_H + P.HOOK_ARM - s)


def hook_forces(height, back=None):
    """The one hook on an arm height(s) tall s from its root (stage 21,
    scb-fa4): (strain going in, the arm's stiffness at the hook's near end
    N/mm, the force there with the arm bent its overlap N, to pull a hook off
    N, to push it on N, the pull-in its preload gives home N). Going in, the
    arm bends HOOK_PROUD - HOOK_FIT and 0.1 for a catch printed tight, at the
    hook's near end (beam()). Pulled off, the back face (HOOK_BACK, friction
    SNAP_MU) slides over the catch with the arm bent its overlap; pushed on,
    the lead-in (HOOK_LEAD). A square back face does not slide: its pull is
    None. Until stage 21 (snap_forces) the strain was taken over the arm's
    whole length and the force at the hook's middle, 1.0 further out."""
    b = P.HOOK_BACK if back is None else back
    a = P.HOOK_ARM - P.HOOK_W
    over = P.HOOK_PROUD - P.HOOK_FIT
    strain = beam(a, P.HOOK_T, height, over + 0.1)[2]
    k, f, _ = beam(a, P.HOOK_T, height, over)
    r = slide(b)
    return (strain, k, f, None if r is None else f * r, f * slide(P.HOOK_LEAD),
            k * P.HOOK_PRELOAD * slide(b, back=True))


def lid_crush_ribs():
    """Two crush ribs on each of the lid's side edges (LID_CRUSH), at a
    third and two thirds of its height, from 1.0 under its face to its
    inside: each stands LID_CRUSH[0] into the opening's side. Head frame."""
    (cx, cy, cz), _ = head_box()
    hx, hz, y_out = head_seam()
    e, r = P.LID_CRUSH
    out = None
    for sx in (-1, 1):
        for z in (cz - hz / 2, cz + hz / 2):
            c = Cylinder(r, P.HEAD_WALL - 1.0).moved(Rot(90, 0, 0)).moved(
                Pos(sx * (hx + e - r), y_out + 1.0 + (P.HEAD_WALL - 1.0) / 2, z))
            out = c if out is None else out + c
    return out


def snap_ribs():
    """The body's four ribs the lid's hooks click behind (stage 17c, scb-2aw):
    each LID_RIB[0] wide round its hook, rising from the front wall LID_RIB[1]
    over the printer's top (under its bottom) to the lid's inside, where its
    end is the lid's stop. Its back end is a lip HOOK_PROUD + 0.2 deeper,
    which the hook passes, its back face 45 degrees (an overhang as the body
    prints front down). Out from the middle it stops LID_RIB[2] short of the
    strip pocket's skin, and joins the wall in front of the LED rib's gusset.
    Head frame."""
    (cx, cy, cz), (w, d, h) = head_box()
    y_p, y_top, A, B, a_out, y_g = lid_snap_sizes()
    t = P.HEAD_WALL
    pz = prn_z()
    yc = led_y()
    rt, rh = P.LED_RIB
    y_j = yc + P.LED_STRIP_W / 2 + P.LED_CHANNEL_FIT / 2 + rt + rh + 0.5
    y_w = cy + d / 2 - t + 0.5
    rw = P.LID_RIB[0]
    out = None
    for sx, sz, xh, xr, xt in lid_snap_at():
        W = snap_wall(sz)
        S = W - P.LED_SKIN[0] - P.LED_SKIN[1] - P.LID_RIB[2]
        prof = [(y_p, A), (y_g, A), (y_g + (B - A), B), (y_w, B), (y_w, W + 1.0), (y_j, W + 1.0), (y_j, S), (y_p, S)]
        r = extrude(make_face(Polyline(*[(xh - rw / 2, y, pz + sz * o) for y, o in prof], close=True)), amount=rw, dir=(1, 0, 0))
        out = r if out is None else out + r
    return out & head_outer()


def pry_notch():
    """The pry notch (stage 17c): in the body under the lid's bottom edge,
    its middle, LID_PRY wide and deep, from the back face to 1.5 behind the
    lid's inside, so a fingernail or a coin's edge gets behind the lid and
    levers it out on the notch's edge. Out of sight under the head. Head frame."""
    (cx, cy, cz), _ = head_box()
    hx, hz, y_out = head_seam()
    pw, pd = P.LID_PRY
    y1 = y_out + P.HEAD_WALL + 1.5
    return Box(pw, y1 - y_out + 1, pd + 0.01).moved(Pos(cx, (y1 + y_out - 1) / 2, cz - hz - pd / 2 + 0.005))


def head_lid_local():
    """The lid (stage 17c, scb-2aw): the back face's flat, FIT less round,
    HEAD_WALL thick, in the body's opening and flush with it; its four snap
    arms and the crush ribs on its side edges. Nothing is fixed to it (stage
    22, scb-s0v: the rocker went under the head's floor), so it comes off
    free. It prints outer face down, the arms up. Head frame."""
    (cx, cy, cz), _ = head_box()
    hx, hz, y_out = head_seam()
    t, F = P.HEAD_WALL, P.FIT
    lid = Box(2 * hx - 2 * F, t, 2 * hz - 2 * F).moved(Pos(cx, y_out + t / 2, cz))
    lid += lid_crush_ribs()
    return cut_arrows(lid + lid_arms(), "head_lid", "head")    # stage 23 (scb-6cl): A's
