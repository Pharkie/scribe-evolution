"""The Baby Kangaroo switch's drawing sheet (stage 9): front, side, top and
bottom views of model.bk_switch(), projected with hidden lines, and every
size dimensioned in the colour of where it came from (params.py's tags), so
Adam can check each one against the switch in his hand.

Written by model.py's build as out/drawing_switch.svg, an A3 sheet in mm at
5:1; viewer.json lists it for Plynth's Drawings panel.
"""
from __future__ import annotations

import math

import params as P

SCALE = 5.0
SHEET = (420.0, 297.0)
SRC = {  # category: (colour, key text)
    "measured": ("#15803d", "measured by Adam, calipers, 9 Dec 2026"),
    "cherry": ("#1d4ed8", "Cherry MX datasheet"),
    "estimate": ("#c2410c", "estimate (after Cherry's drawing) or guess: please check"),
    "assumed": ("#7e22ce", "assumed: the plate, 1.5 as in Cherry's drawing"),
    "derived": ("#6b7280", "derived from the others, in brackets"),
}
LINE = "#111827"
HIDDEN = "#9ca3af"
PLATE = "#64748b"


def edge_pts(e, n=24):
    ts = (0.0, 1.0) if e.geom_type.name == "LINE" else [i / n for i in range(n + 1)]
    return [(e @ t).X for t in ts], [(e @ t).Y for t in ts]


def f(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


class View:
    """A view: world points (u, v) in the view's plane, drawn at (ox, oy) on
    the sheet, the stem's axis and the plate's top face at (u, v) = 0."""

    def __init__(self, svg, ox, oy):
        self.svg, self.ox, self.oy = svg, ox, oy

    def xy(self, u, v):
        return self.ox + SCALE * u, self.oy - SCALE * v

    def edges(self, shape, viewpoint, up):
        vis, hid = shape.drawing_view(viewpoint, up, look_at=(0, 0, 0))
        for edges, col, dash in ((hid, HIDDEN, ' stroke-dasharray="1.2 0.8"'), (vis, LINE, "")):
            for e in edges:
                us, vs = edge_pts(e)
                pts = " ".join("{:.3f},{:.3f}".format(*self.xy(u, v)) for u, v in zip(us, vs))
                self.svg.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="0.3"{dash}/>')

    def label(self, text, v):
        x, y = self.xy(0, v)
        self.svg.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="4.2" font-weight="bold" '
                        f'text-anchor="middle" fill="{LINE}">{text}</text>')

    def line(self, u0, v0, u1, v1, col=HIDDEN, w=0.25, dash=""):
        (x0, y0), (x1, y1) = self.xy(u0, v0), self.xy(u1, v1)
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.svg.append(f'<line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{col}" '
                        f'stroke-width="{w}"{d}/>')

    def text(self, x, y, s, col, anchor="middle", size=3.2):
        self.svg.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" text-anchor="{anchor}" '
                        f'fill="{col}">{s}</text>')

    def plate(self, half=10.5):
        for v in (0.0, -P.BK_PLATE):
            self.line(-half, v, half, v, PLATE, 0.2, "3 1 0.6 1")

    def hdim(self, u0, u1, v_from, v_at, text, src):
        """A horizontal size from u0 to u1, its line at v_at, extension lines from v_from."""
        col = SRC[src][0]
        if abs(v_at - v_from) > 0.05:
            for u in (u0, u1):
                self.line(u, v_from, u, v_at + math.copysign(0.4, v_at - v_from), col, 0.18)
        self.arrow_line(self.xy(u0, v_at), self.xy(u1, v_at), col)
        if text:
            x, y = self.xy((u0 + u1) / 2, v_at)
            self.text(x, y - 1.0, text, col)

    def vdim(self, v0, v1, u_from, u_at, text, src):
        col = SRC[src][0]
        for v in (v0, v1):
            self.line(u_from, v, u_at + math.copysign(0.4, u_at - u_from), v, col, 0.18)
        self.arrow_line(self.xy(u_at, v0), self.xy(u_at, v1), col)
        if text:
            x, y = self.xy(u_at, (v0 + v1) / 2)
            left = u_at < u_from
            self.text(x + (-2.0 if left else 2.0), y + 1.1, text, col, "end" if left else "start")

    def arrow_line(self, p0, p1, col):
        (x0, y0), (x1, y1) = p0, p1
        self.svg.append(f'<line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{col}" '
                        f'stroke-width="0.25"/>')
        L = math.hypot(x1 - x0, y1 - y0)
        if L < 1e-6:
            return
        dx, dy = (x1 - x0) / L, (y1 - y0) / L
        a = min(2.0, L / 2.5)
        for (px, py), s in (((x0, y0), 1), ((x1, y1), -1)):
            bx, by = px + s * dx * a, py + s * dy * a
            self.svg.append(f'<polygon points="{px:.2f},{py:.2f} {bx - dy * a * 0.3:.2f},{by + dx * a * 0.3:.2f} '
                            f'{bx + dy * a * 0.3:.2f},{by - dx * a * 0.3:.2f}" fill="{col}"/>')

    def leader(self, u, v, x, y, text, src, anchor="start"):
        col = SRC[src][0]
        px, py = self.xy(u, v)
        self.svg.append(f'<line x1="{px:.2f}" y1="{py:.2f}" x2="{x:.2f}" y2="{y:.2f}" stroke="{col}" stroke-width="0.2"/>')
        self.svg.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="0.5" fill="{col}"/>')
        t = 1.5 if anchor == "start" else -1.5                # a short level tail, the text beyond it
        self.svg.append(f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{x + t:.2f}" y2="{y:.2f}" stroke="{col}" stroke-width="0.2"/>')
        self.text(x + t * 1.4, y + 1.1, text, col, anchor)


def sheet(switch, cap_gap, tip_short):
    """The SVG text of the sheet, for bk_switch() (the collar's 7.9 along x).
    cap_gap and tip_short: the cap's underside over the collar top at rest,
    and the cross tip short of the socket's floor, for the notes."""
    W, H = SHEET
    svg = []
    face, collar, tip = P.BK_FACE_Z, P.BK_COLLAR_Z, P.BK_TIP_Z
    below = -P.BK_BELOW
    sh = face - P.BK_TOP_ROUND_H
    t0 = P.BK_FLANGE_T
    z_sk = t0 + P.BK_SKIRT_H
    sx, sy = P.BK_SLIDER
    cl, ct = P.BK_CROSS
    FL, FW = P.BK_FLANGE                                   # 15.9 front to back (y), 15.6 across (x)
    pd, pl, pc = P.BK_POST
    cw, co, ch = P.BK_CLIP
    pt = P.BK_PLATE
    pin_end = below - P.BK_PIN_L
    M, C, E, A, D = (SRC[k][0] for k in ("measured", "cherry", "estimate", "assumed", "derived"))
    title_v = tip + 8.6

    # ---- front: from -y, x to the right
    fr = View(svg, 100, 128)
    fr.edges(switch, (0, -100, 0), (0, 0, 1))
    fr.plate()
    fr.label("FRONT (from -y)", title_v)
    # sizes across, above the part

    fr.hdim(-cl / 2, cl / 2, tip, tip + 5.0, "", "measured")
    fr.text(*fr.xy(cl / 2 + 0.4, tip + 4.8), f"{f(cl)} cross", M, "start")
    fr.hdim(-P.BK_TOP_FACE / 2, P.BK_TOP_FACE / 2, face, tip + 3.4, "", "measured")
    fr.text(*fr.xy(P.BK_TOP_FACE / 2 + 0.4, tip + 3.2), f"{f(P.BK_TOP_FACE)} top face", M, "start")
    fr.hdim(-sx / 2, sx / 2, collar, tip + 1.4, "", "measured")
    fr.text(*fr.xy(P.BK_TOP_FACE / 2 + 0.4, tip + 1.2), f"{f(sx)} collar", M, "start")
    w1 = P.BK_TOP_1MM / 2                                  # 11.5, arrows from outside, at 1 below the face
    fr.arrow_line(fr.xy(-w1 - 2.6, sh), fr.xy(-w1, sh), M)
    fr.arrow_line(fr.xy(w1 + 2.6, sh), fr.xy(w1, sh), M)
    fr.text(*fr.xy(-w1 - 0.3, sh + 0.35), f"{f(P.BK_TOP_1MM)}", M, "end")
    # sizes across, below the part
    fr.hdim(-pd / 2, pd / 2, below - pl, below - pl - 1.0, f"post {f(pd)}", "estimate")
    fr.hdim(-P.BK_BOTTOM / 2, P.BK_BOTTOM / 2, below + P.BK_BOTTOM_TAPER[0], below - 5.6, f"{f(P.BK_BOTTOM)} bottom housing", "measured")
    fr.hdim(-FW / 2, FW / 2, 0, below - 7.2, f"{f(FW)} flange", "measured")
    fr.leader(-1.5, -P.BK_PLATE - 1.4, *fr.xy(-11.0, -11.6), "plate clip,", "estimate", "end")
    fr.text(*fr.xy(-11.2, -12.4), f"{f(cw)} x {f(ch)}, both sides", E, "end")
    # heights, left of the view
    fr.vdim(below, collar, -FW / 2, -13.4, f"{f(P.BK_BOTTOM_TO_COLLAR)}", "cherry")
    fr.vdim(below, 0, -P.BK_BOTTOM / 2, -10.0, f"{f(P.BK_BELOW)}", "cherry")
    fr.vdim(0, face, -FW / 2, -10.0, f"({f(face)})", "derived")
    fr.vdim(face, collar, -sx / 2, -10.0, f"({f(P.BK_SLIDER_H)})", "derived")
    fr.vdim(below, pin_end, -3.81, -10.0, f"{f(P.BK_PIN_L)} pins", "cherry")
    # heights, right of the view
    fr.vdim(collar, tip, cl / 2, 9.8, f"{f(P.BK_CROSS_H)} cross", "measured")
    fr.vdim(face, tip, P.BK_TOP_FACE / 2, 14.0, f"{f(P.BK_TIP_FROM_FACE)}", "measured")
    fr.text(*fr.xy(14.24, (face + tip) / 2 - 0.9), "face to tip", M, "start")
    fr.vdim(sh, face, P.BK_TOP_1MM / 2, 9.8, f"{f(P.BK_TOP_ROUND_H)} rounded edge", "measured")
    fr.vdim(t0, z_sk, P.BK_TOP_BASE / 2, 9.8, f"{f(P.BK_SKIRT_H)} skirt", "estimate")
    fr.vdim(0, t0, FW / 2, 9.8, f"{f(t0)} flange", "estimate")
    fr.vdim(0, -pt, FW / 2, 12.6, f"{f(pt)} plate", "assumed")
    fr.vdim(below, below - pl, pd / 2, 9.8, f"{f(pl)} post", "measured")
    fr.vdim(0, collar, sx / 2, 16.4, f"({f(collar)})", "derived")
    fr.vdim(0, tip, 0.6, 19.4, f"({f(tip)})", "derived")
    # the slider and its opening inside the housing, each its own outline and size
    hx = sx / 2 + P.BK_SLIDER_SLOT
    fr.vdim(face, face - P.BK_OPENING_DEPTH, -hx, -2.6, f"{f(P.BK_OPENING_DEPTH)} opening", "estimate")
    fr.vdim(face, face - P.BK_SLIDER_DEPTH, sx / 2, 2.4, "", "estimate")
    fr.leader(2.4, face - P.BK_SLIDER_DEPTH / 2, *fr.xy(7.6, 2.8), f"{f(P.BK_SLIDER_DEPTH)} slider", "estimate")


    # ---- side: from +x, y to the right
    sd = View(svg, 245, 128)
    sd.edges(switch, (100, 0, 0), (0, 0, 1))
    sd.plate()
    sd.label("SIDE (from +x)", title_v)
    sd.hdim(-ct / 2, ct / 2, tip, tip + 3.4, "", "measured")
    sd.hdim(-P.BK_TOP_BASE / 2, P.BK_TOP_BASE / 2, z_sk, tip + 5.6, f"{f(P.BK_TOP_BASE)} skirt", "measured")
    sd.text(*sd.xy(ct / 2 + 0.4, tip + 3.2), f"{f(ct)} cross bar", M, "start")
    sd.hdim(-sy / 2, sy / 2, collar, tip + 1.6, "", "measured")
    sd.text(*sd.xy(sy / 2 + 0.4, tip + 1.4), f"{f(sy)} collar", M, "start")
    sd.hdim(-FL / 2, FL / 2, 0, below - 7.2, f"{f(FL)} flange", "measured")
    yc = P.BK_BOTTOM / 2
    sd.leader(yc + co, -pt - 0.05, *sd.xy(9.0, 1.2), f"catch {f(co)} out", "estimate")
    sd.vdim(-pt, -pt - P.BK_CLIP_RAMP, yc + co, 10.2, f"ramp {f(P.BK_CLIP_RAMP)}", "estimate")
    sd.vdim(below, below + P.BK_BOTTOM_TAPER[0], yc, 10.2, "", "estimate")
    sd.text(*sd.xy(10.6, below - 1.0), f"taper {f(P.BK_BOTTOM_TAPER[0])} x {f(P.BK_BOTTOM_TAPER[1])}", E, "start")
    sd.leader(P.BK_TOP_BASE / 2 - P.BK_SHOULDER, z_sk, *sd.xy(9.4, 3.4), f"shoulder {f(P.BK_SHOULDER)}", "estimate")
    sd.leader(P.BK_PINS[1][1], pin_end + 0.3, *sd.xy(8.6, pin_end - 0.6), f"pin tips {f(P.BK_PIN_TIP[0])} long", "estimate")
    sd.leader(-pd / 2 + pc / 2, below - pl + pc / 2, *sd.xy(-12.0, below - pl + 1.0), f"chamfer {f(pc)}", "measured", "end")

    # ---- top: from above, x right, y up
    tp = View(svg, 355, 95)
    tp.edges(switch, (0, 0, 100), (0, 1, 0))
    tp.label("TOP (from +z)", (95 - 34.0) / SCALE)
    tp.hdim(-FW / 2, FW / 2, FL / 2, FL / 2 + 1.4, f"{f(FW)} x {f(FL)} flange", "measured")
    tp.vdim(-sy / 2, sy / 2, sx / 2, 9.8, f"{f(sy)}", "measured")
    tp.hdim(-sx / 2, sx / 2, -sy / 2, -FL / 2 - 1.4, f"{f(sx)}", "measured")
    (x0, y0), (x1, y1) = P.BK_PINS
    tp.leader(x0 - P.BK_PIN_D / 2, y0, *tp.xy(-10.0, 4.4), "pin, hidden", "estimate", "end")
    tp.leader(x1 + P.BK_PIN_D / 2, y1, *tp.xy(10.0, 6.8), "pin", "estimate")
    tp.leader(pd / 2, -0.4, *tp.xy(8.6, -1.2), "post", "estimate")
    tp.leader(-P.BK_TOP_BASE / 2 + 0.3, -P.BK_TOP_BASE / 2 + 0.3, *tp.xy(-7.8, -10.6),
              f"corners r {f(P.BK_CORNER_R[0])} / {f(P.BK_CORNER_R[1])}", "estimate")
    tp.leader(hx, -sy / 2 - P.BK_SLIDER_SLOT, *tp.xy(1.0, -10.6), f"opening {f(P.BK_SLIDER_SLOT)} a side", "estimate")

    # ---- bottom: from below (x mirrored)
    bt = View(svg, 355, 230)
    bt.edges(switch, (0, 0, -100), (0, 1, 0))
    bt.label("BOTTOM (from -z)", FL / 2 + 3.6)
    u0, u1 = -x0, -x1                                      # seen from below, x is mirrored
    bt.hdim(0, u0, 0, -9.0, f"{f(abs(x0))}", "estimate")
    bt.text(*bt.xy(u0 + 0.6, -9.6), "pins from the stem", E, "start")
    bt.hdim(0, u1, 0, -10.6, f"{f(abs(x1))}", "estimate")
    bt.vdim(0, y0, u0, 9.4, f"{f(y0)}", "estimate")
    bt.vdim(0, y1, u1, -9.4, f"{f(y1)}", "estimate")
    bt.leader(u1 - 0.5, y1 + 0.5, *bt.xy(-9.6, 6.8), f"pins {f(P.BK_PIN_D)} across", "estimate", "end")
    bt.leader(0.7 * pd / 2, -0.7 * pd / 2, *bt.xy(8.8, -6.0), f"post {f(pd)}", "estimate")
    bt.hdim(-cw / 2, cw / 2, P.BK_BOTTOM / 2, P.BK_BOTTOM / 2 + 1.0, "", "estimate")
    bt.text(*bt.xy(cw / 2 + 0.8, P.BK_BOTTOM / 2 + 1.3), f"clip {f(cw)} wide", E, "start")

    # ---- heading, key, notes
    head = [f'<rect x="0" y="0" width="{W}" height="{H}" fill="white"/>',
            f'<rect x="5" y="5" width="{W - 10}" height="{H - 10}" fill="none" stroke="{LINE}" stroke-width="0.5"/>',
            f'<text x="12" y="17" font-size="7" font-weight="bold" fill="{LINE}">Baby Kangaroo switch (MX, plate mount): '
            f'the model, to check against the switch</text>',
            f'<text x="12" y="24.5" font-size="3.6" fill="{LINE}">Scribe Evolution enclosure. '
            f"mm, drawn at 5:1. The plate's top face is 0. Every size is coloured by where it came from. "
            f'Grey dashed: hidden edges. Dash-dot: the switch plate.</text>']
    ky = 236
    head.append(f'<text x="14" y="{ky}" font-size="4" font-weight="bold" fill="{LINE}">Key</text>')
    for i, (col, txt) in enumerate(SRC.values()):
        y = ky + 6.5 + 5.6 * i
        head.append(f'<rect x="14" y="{y - 3.2}" width="8" height="3.8" fill="{col}"/>')
        head.append(f'<text x="25" y="{y}" font-size="3.4" fill="{col}">{txt}</text>')
    notes = [
        "The flange's 15.9 lies at right angles to the collar's 7.9 (Adam, 9 Dec). Which way the",
        "switch sits in the plate is free; the travel check runs it both ways round.",
        "The collar and the stem are one light-green piece and move together (Adam, 9 Dec).",
        "Which side is the front is not known for the pins: drawn to Cherry's footprint.",
        "Inside the housing (estimates): the slider, and the opening it travels down.",
        f"In the enclosure the cap's underside sits {f(cap_gap)} over the collar at rest, and the",
        f"cross's tip stops {f(tip_short)} short of the cap socket's floor (the sofa's tip was 10.4).",
    ]
    for i, n in enumerate(notes):
        head.append(f'<text x="128" y="{ky + 4 + 5.4 * i}" font-size="3.2" fill="{LINE}">{n}</text>')
    body = "\n".join(head + svg)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}" '
            f'font-family="Helvetica, Arial, sans-serif">\n{body}\n</svg>\n')


# ---------------------------------------------------------------- the printer (stage 13, 17)
PSRC = {  # the printer sheet's own key, on SRC's colours
    "measured": "approximate measurements of the white A4L, 17 Dec 2026",
    "cherry": "the maker's drawing (CSN-A4L manual, p6)",
    "estimate": "estimate from a drawing, photo or similar printer",
    "assumed": "the model's decision",
    "derived": "derived from the others, in brackets",
}


class PView(View):
    """A view at its own scale: u across, v up, drawn at (ox, oy)."""

    def __init__(self, svg, ox, oy, s):
        super().__init__(svg, ox, oy)
        self.s = s

    def xy(self, u, v):
        return self.ox + self.s * u, self.oy - self.s * v

    def rect(self, u0, v0, u1, v1, col=LINE, dash=""):
        for a, b, c, d in ((u0, v0, u1, v0), (u1, v0, u1, v1), (u1, v1, u0, v1), (u0, v1, u0, v0)):
            self.line(a, b, c, d, col, 0.35, dash)


def printer_sheet():
    """The CSN-A4L as the model draws it (model.printer_parts, stage 17): the
    bezel, its body's side grooves, the screws turned from behind and the
    clear wedge brackets, the plugs on its back face; and the one size (A)
    still to measure, the only estimate the checks depend on (scb-5oz)."""
    W, H = SHEET
    svg = []
    C, E, A, D = (SRC[k][0] for k in ("cherry", "estimate", "assumed", "derived"))
    bw, bh = P.PRN_BODY_WH
    L, bt = P.PRN_BODY_L, P.PRN_BEZEL_T
    zw, zh = P.PRN_BODY[0], P.PRN_BODY[1]
    dw, dh, dt = P.PRN_DOOR
    nw, nh = P.PRN_DOOR_NOTCH
    tw, tz = P.PRN_TEAR
    bd, bx, bz = P.PRN_BUTTON
    gw, gd = P.PRN_GROOVE
    sdia, hd, hh = P.PRN_SCREW
    xs = bw / 2 - P.PRN_SCREW_IN
    t_, h0, h1, bl = P.PRN_BRACKET
    uh, ud = P.PRN_BRACKET_U
    kh, ki, kl = P.PRN_BRACKET_BLOCK
    panel = P.HEAD_WALL
    s = 1.4
    # ---- front: from the front, x to the right (the drawing's front view turned the right way up)
    fr = PView(svg, 80, 100, s)
    fr.rect(-zw / 2, -zh / 2, zw / 2, zh / 2)
    fr.rect(-bw / 2, -bh / 2, bw / 2, bh / 2, HIDDEN, "1.2 0.8")
    fr.rect(-dw / 2, -dh / 2, dw / 2, dh / 2, E, "2 1")
    fr.rect(-tw / 2, zh / 2 - tz - 0.6, tw / 2, zh / 2 - tz + 0.6, E)
    fr.rect(-nw / 2, -dh / 2 + 2.0, nw / 2, -dh / 2 + 2.0 + nh, E, "2 1")
    fr.svg.append('<circle cx="{:.2f}" cy="{:.2f}" r="{:.2f}" fill="none" stroke="{}" stroke-width="0.35"/>'.format(
        *fr.xy(bx, bz), s * bd / 2, E))
    fr.label("FRONT", zh / 2 + 11)
    fr.hdim(-zw / 2, zw / 2, zh / 2, zh / 2 + 6, f"{f(zw)} bezel", "cherry")
    fr.hdim(-bw / 2, bw / 2, -bh / 2, -zh / 2 - 6, f"{f(bw)} body (hidden)", "measured")
    fr.vdim(-zh / 2, zh / 2, -zw / 2, -zw / 2 - 6, f"{f(zh)}", "cherry")
    fr.vdim(-bh / 2, bh / 2, bw / 2, zw / 2 + 6, f"{f(bh)} body", "measured")
    fr.leader(-tw / 2 + 4, zh / 2 - tz, *fr.xy(-zw / 2 + 5, zh / 2 + 2), f"tear bar {f(tw)}", "estimate")
    fr.leader(bx, bz, *fr.xy(zw / 2 - 4, zh / 2 + 2), f"feed button {f(bd)}", "estimate", "end")
    fr.text(*fr.xy(0, -dh / 2 + 2.0 + nh / 2), f"finger notch {f(nw)} x {f(nh)}", E)
    fr.text(*fr.xy(0, -dh / 2 - 3.4), f"door {f(dw)} x {f(dh)}, hinge edge unconfirmed", E)
    # ---- back: from behind, x to the right (the head frame's), z up
    bk = PView(svg, 224, 100, s)
    bk.rect(-bw / 2, -bh / 2, bw / 2, bh / 2)
    bk.rect(-zw / 2, -zh / 2, zw / 2, zh / 2, HIDDEN, "1.2 0.8")
    for x_, z_, w_, h_, what in (P.PRN_POWER + ("power",), P.PRN_SERIAL + ("TTL data",),
                                 P.PRN_USB + ("mini USB",)):
        bk.rect(x_ - w_ / 2, z_ - h_ / 2, x_ + w_ / 2, z_ + h_ / 2, E)
        if what == "mini USB":
            bk.leader(x_ + w_ / 2, z_, *bk.xy(-14, z_ - 5), what, "estimate")
        else:
            bk.leader(x_, z_ + h_ / 2, *bk.xy(x_ * 0.6, zh / 2 + 4), what, "estimate",
                      "end" if x_ < 0 else "start")
    for sg in (-1, 1):
        bk.svg.append('<circle cx="{:.2f}" cy="{:.2f}" r="{:.2f}" fill="none" stroke="{}" stroke-width="0.35"/>'.format(
            *bk.xy(sg * xs, 0), s * (hd / 2 + 0.5), E))
        bk.svg.append('<circle cx="{:.2f}" cy="{:.2f}" r="{:.2f}" fill="none" stroke="{}" stroke-width="0.35"/>'.format(
            *bk.xy(sg * xs, 0), s * hd / 2, E))
    bk.label("BACK", zh / 2 + 16)
    bk.hdim(0, xs, 0, -bh / 2 - 6, f"{f(xs)} screw centre", "estimate")
    bk.hdim(0, P.PRN_POWER[0], P.PRN_POWER[1], -bh / 2 - 12, f"{f(P.PRN_POWER[0])}", "estimate")
    bk.hdim(P.PRN_SERIAL[0], 0, P.PRN_SERIAL[1], -bh / 2 - 12, f"{f(abs(P.PRN_SERIAL[0]))}", "estimate")
    bk.text(*bk.xy(0, -bh / 2 - 19), f"Screw heads {f(hd)} across, centres {f(P.PRN_SCREW_IN)} from each side", E)
    bk.text(*bk.xy(0, -bh / 2 - 23), "Check the socket and screw centres against the body centre", E)
    # ---- right side: from the right, the front to the right, z up
    sd = PView(svg, 363, 100, s)
    sd.rect(0, -zh / 2, bt, zh / 2)
    sd.rect(-L, -bh / 2, 0, bh / 2)
    sd.line(-L + (L - P.PRN_SEAM_L), -bh / 2, -L + (L - P.PRN_SEAM_L), bh / 2, LINE, 0.25)
    y_g = -P.PRN_BOSS[1]
    sd.rect(-L, -gw / 2, y_g, gw / 2, E, "2 1")
    yf = -panel                                       # the bracket's wide end on the panel's back face
    y0 = yf - bl
    sd.line(yf, -h0 / 2, yf, -uh / 2, A, 0.35)
    sd.line(yf, uh / 2, yf, h0 / 2, A, 0.35)
    sd.line(yf, h0 / 2, y0, h1 / 2, A, 0.35)
    sd.line(yf, -h0 / 2, y0, -h1 / 2, A, 0.35)
    sd.line(y0, -h1 / 2, y0, h1 / 2, A, 0.35)
    sd.line(yf, uh / 2, yf - ud + uh / 2, uh / 2, A, 0.35)
    sd.line(yf, -uh / 2, yf - ud + uh / 2, -uh / 2, A, 0.35)
    sd.svg.append('<path d="M {:.2f} {:.2f} A {:.2f} {:.2f} 0 0 0 {:.2f} {:.2f}" fill="none" stroke="{}" stroke-width="0.35"/>'.format(
        *sd.xy(yf - ud + uh / 2, uh / 2), s * uh / 2, s * uh / 2, *sd.xy(yf - ud + uh / 2, -uh / 2), A))
    sd.rect(y0, -kh / 2, y0 + kl, kh / 2, E, "1 0.6")
    yh = -L + P.PRN_SCREW_HEAD_Y
    sd.rect(yh, -hd / 2, yh + hh, hd / 2, E)
    sd.rect(yh + hh, -sdia / 2, y0 + P.PRN_SCREW_TIP, sdia / 2, E)
    sd.line(-panel, -zh / 2 - 3, -panel, zh / 2 + 3, PLATE, 0.3, "3 1 0.6 1")
    sd.label("RIGHT SIDE", zh / 2 + 11)
    sd.vdim(-h0 / 2, h0 / 2, yf, yf + 8, f"{f(h0)}", "estimate")
    sd.vdim(-h1 / 2, h1 / 2, y0, -L - 3, f"{f(h1)}", "estimate")
    sd.hdim(y0, yf, h0 / 2, h0 / 2 + 6, f"wedge {f(bl)}", "estimate")
    sd.hdim(-L, 0, -bh / 2, -zh / 2 - 6, f"{f(L)} body", "measured")
    sd.hdim(-P.PRN_SEAM_L, 0, -bh / 2, -zh / 2 - 12, f"{f(P.PRN_SEAM_L)} to the back cover", "estimate")
    sd.leader(yh + hh / 2, hd / 2, *sd.xy(-L - 4, zh / 2 + 3), f"screw head, {f(P.PRN_SCREW_HEAD_Y)} in", "estimate", "end")
    sd.leader(y0 + kl / 2, -kh / 2, *sd.xy(6, -zh / 2 + 7), f"block {f(kl)} long", "estimate")
    sd.leader(-panel, zh / 2 + 2, *sd.xy(6, zh / 2 + 6), f"wall {f(panel)}", "assumed")
    sd.text(*sd.xy(-L / 2, -zh / 2 - 19), f"groove {f(gw)} wide, {f(gd)} deep, from {f(-y_g)} behind the bezel", E)
    # ---- top: from above, x to the right, the front (+y) up the sheet
    tp = PView(svg, 110, 214, s)
    tp.rect(-zw / 2, 0, zw / 2, bt)
    tp.rect(-bw / 2, -L, bw / 2, 0)
    for sg in (-1, 1):
        tp.rect(sg * bw / 2, yf - bl, sg * (bw / 2 + t_), yf, A)
        tp.line(sg * xs, -L + P.PRN_SCREW_HEAD_Y, sg * xs, yf - bl + P.PRN_SCREW_TIP, E, 0.35, "2 1")
    tp.line(-zw / 2 - 4, -panel, zw / 2 + 4, -panel, PLATE, 0.3, "3 1 0.6 1")
    for x_, _, w_, _ in (P.PRN_POWER, P.PRN_SERIAL):
        tp.rect(x_ - w_ / 2, -L - P.PRN_PLUG_OUT, x_ + w_ / 2, -L, A)
    tp.label("TOP (the brackets stand out to the bezel's edge)", bt + 10)
    tp.hdim(bw / 2, bw / 2 + t_, yf, yf + 9, f"{f(t_)}", "estimate")
    tp.vdim(-panel, 0, -zw / 2, -zw / 2 - 5, f"panel {f(panel)}", "assumed")
    tp.vdim(-L - P.PRN_PLUG_OUT, -L, P.PRN_POWER[0] + 4, P.PRN_POWER[0] + 9, f"{f(P.PRN_PLUG_OUT)} reserved", "assumed")
    # ---- detail: the one size to measure (scb-5oz), the right side's front end at 3:1
    dv = PView(svg, 378, 239, 2.8)
    g = 2.0                                          # drawn gap: what is asked
    dv.rect(0, -16.5, bt, 16.5)
    dv.line(-27, -15, 0, -15, LINE, 0.35)
    dv.line(-27, 15, 0, 15, LINE, 0.35)
    for a_, b_ in (((-g, -h0 / 2), (-g, -uh / 2)), ((-g, uh / 2), (-g, h0 / 2)),
                   ((-g, h0 / 2), (-g - bl, h1 / 2)), ((-g, -h0 / 2), (-g - bl, -h1 / 2)),
                   ((-g - bl, -h1 / 2), (-g - bl, h1 / 2)), ((-g, uh / 2), (-g - ud + uh / 2, uh / 2)),
                   ((-g, -uh / 2), (-g - ud + uh / 2, -uh / 2))):
        dv.line(*a_, *b_, LINE, 0.5)
    svg.append('<path d="M {:.2f} {:.2f} A {:.2f} {:.2f} 0 0 0 {:.2f} {:.2f}" fill="none" stroke="{}" stroke-width="0.5"/>'.format(
        *dv.xy(-g - ud + uh / 2, uh / 2), 2.8 * uh / 2, 2.8 * uh / 2, *dv.xy(-g - ud + uh / 2, -uh / 2), LINE))
    for v_ in (-16.5, 16.5):
        dv.line(0, v_, 0, v_ + (-2 if v_ < 0 else 6), LINE, 0.25)
    dv.line(-g, h0 / 2, -g, 22, LINE, 0.25)
    for u0_, u1_ in ((-g - 5, -g), (0, 5)):          # arrows from outside: the gap is small
        dv.line(u0_, 20, u1_, 20, A, 0.5)
    for u_, sg in ((-g, -1), (0, 1)):
        x_, y_ = dv.xy(u_, 20)
        svg.append(f'<polygon points="{x_:.2f},{y_:.2f} {x_ + sg * 4:.2f},{y_ - 1.6:.2f} {x_ + sg * 4:.2f},{y_ + 1.6:.2f}" fill="{A}"/>')

    def badge(x, y, ch):
        svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="5" fill="{A}"/>'
                   f'<text x="{x:.2f}" y="{y + 2.6:.2f}" font-size="7.5" font-weight="bold" '
                   f'text-anchor="middle" fill="white">{ch}</text>')
    badge(*dv.xy(9, 20), "A")
    sd.hdim(-panel, 0, -h0 / 2, -h0 / 2 - 4, "", "assumed")
    badge(*sd.xy(-panel / 2, -h0 / 2 - 9), "A")
    dv.text(*dv.xy(-g - 14, 16.4), "printer body side", LINE, "middle", 3.4)
    dv.leader(-g - 9, -6, *dv.xy(-25, -17), "clear wedge bracket", "assumed", "start")
    dv.leader(-g, -12, *dv.xy(-11, -17), "its wide end", "assumed", "start")
    dv.leader(bt / 2, -17, *dv.xy(2, -17), "front lip (bezel)", "assumed", "start")
    svg.append('<text x="{:.2f}" y="{:.2f}" font-size="4.2" font-weight="bold" text-anchor="middle" fill="{}">'
               'DETAIL: RIGHT SIDE, FRONT END, 2.8:1</text>'.format(dv.ox - 3 * 10, 175, LINE))
    notes = [
        ("Measure A on each side. Printer unplugged, calipers only.", 4.4, True),
        ("1. At the back, turn each side screw so its clear wedge moves", 3.6, False),
        ("    towards the front lip. Stop at the first resistance: do not force it.", 3.6, False),
        ("2. Measure the gap A, lip\u2019s back face to the wedge\u2019s wide end,", 3.6, False),
        ("    with the calipers\u2019 inside jaws or depth rod. Touching is 0.", 3.6, False),
        ("3. Send both numbers: A left, A right (left as seen from the front).", 3.6, False),
        (f"A up to {f(panel)} mm: the head\u2019s {f(panel)} mm front wall fits.", 3.6, False),
        (f"Over {f(panel)} mm: the wall must be thicker where the wedges press.", 3.6, False),
    ]
    head = [f'<rect x="0" y="0" width="{W}" height="{H}" fill="white"/>',
            f'<rect x="5" y="5" width="{W - 10}" height="{H - 10}" fill="none" stroke="{LINE}" stroke-width="0.5"/>',
            f'<text x="12" y="17" font-size="7" font-weight="bold" fill="{LINE}">CSN-A4L printer: '
            f'one measurement left, A</text>',
            f'<text x="12" y="24.5" font-size="3.6" fill="{LINE}">Scribe Evolution enclosure. '
            f'mm, drawn at 1.4:1 unless said. Every size is coloured by where it came from. Grey dashed: hidden '
            f'edges. Dash-dot: the head&#8217;s front wall.</text>']
    for i, (n, size, bold) in enumerate(notes):
        head.append(f'<text x="175" y="{178 + 6.2 * i + (2 if i else 0)}" font-size="{size}" '
                    f'font-weight="{"bold" if bold else "normal"}" fill="{LINE}">{n}</text>')
    ky = 244
    head.append(f'<text x="175" y="{ky}" font-size="4" font-weight="bold" fill="{LINE}">Key</text>')
    for i, (k, txt) in enumerate(PSRC.items()):
        y = ky + 6.5 + 5.6 * i
        head.append(f'<rect x="175" y="{y - 3.2}" width="8" height="3.8" fill="{SRC[k][0]}"/>')
        head.append(f'<text x="186" y="{y}" font-size="3.4" fill="{SRC[k][0]}">{txt}</text>')
    body = "\n".join(head + svg)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}" '
            f'font-family="Helvetica, Arial, sans-serif">\n{body}\n</svg>\n')


def stabiliser_sheet():
    """scb-dlj / scb-qn4. Location and mating features from the model.
    The enlarged opening is schematic because the model's estimated window
    actually breaks out through both sides of the housing."""
    ink, blue, orange = LINE, "#18588d", SRC["estimate"][0]
    grey, pale = "#455e75", "#e1ecf4"
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" viewBox="0 0 420 297">',
           '<rect width="420" height="297" fill="white"/>',
           '<g font-family="Arial, Helvetica, sans-serif">']
    v = View(svg, 0, 0)

    def txt(x, y, s, size=5, col=ink, anchor="start", bold=False):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
                   f'font-weight="{700 if bold else 400}" fill="{col}">{s}</text>')

    def rect(x, y, w, h, fill, stroke=ink, r=0):
        svg.append(f'<rect x="{x-w/2}" y="{y-h/2}" width="{w}" height="{h}" rx="{r}" '
                   f'stroke="{stroke}" stroke-width=".6" fill="{fill}"/>')

    def cross(x, y, w, h, a, b, fill):
        svg.append(f'<path transform="translate({x} {y})" fill="{fill}" stroke="{ink}" stroke-width=".55" '
                   f'd="M{-a/2} {-h/2}h{a}V{-b/2}H{w/2}v{b}H{a/2}V{h/2}h{-a}V{b/2}H{-w/2}v{-b}H{-a/2}Z"/>')

    def rule(x, y, xx, yy, col="#bbcad6", width=.45):
        svg.append(f'<path d="M{x} {y}L{xx} {yy}" stroke="{col}" stroke-width="{width}"/>')

    txt(12, 13, "SCRIBE EVOLUTION     /     KEYCAP FIT     /     GATERON 2U", 4.4, blue, bold=True)
    txt(408, 13, "mm    ·    SCHEMATIC    ·    DO NOT SCALE", 4, grey, "end")
    txt(12, 28, "Which opening does the keycap fit into?", 9, bold=True)
    rule(12, 35, 408, 35, ink)
    rule(196, 41, 196, 253)
    txt(12, 48, "1    Lift off one keycap", 6.5, bold=True)
    txt(12, 58, "Look straight down. Choose either outer stabiliser.", 4.9)
    cl, ct = P.BK_CROSS
    (sx, st), (tt, ty) = P.STAB_CROSS
    sw, sl, _, sa = P.STAB_HOUSING
    for i in (-1, 0, 1):
        x = 103 + i * P.STAB_OFFSET_2U * 4
        if i:
            rect(x, 97, sw*4, (sl-2)*4, pale, blue, 1)
            rect(x, 97, P.STAB_SLIDER*4, P.STAB_SLIDER*4, "white")
        else:
            rect(x, 97, P.BK_FLANGE[1]*4, P.BK_FLANGE[0]*4, "#f2f4f6", grey, 2)
            rect(x, 97, 43, 43, "white", grey, 3)
        cross(x, 97, *[v*4 for v in ((sx, ty, tt, st) if i else (cl, cl, ct, ct))], ink)
        txt(x, 138, "STABILISER" if i else "SWITCH", 4.4, blue if i else grey, "middle", True)
    rule(12, 146, 183, 146)
    txt(12, 159, "2    Turn the cap over", 6.5, bold=True)
    txt(12, 169, "Each outer cross fits into a round plastic socket.", 4.9)
    fit = P.STAB_STEM_FIT
    (w, b), (a, h) = P.STEM_CROSS
    for x, d, label in [(57, P.STEM_BOSS_D, "CENTRE"), (141, P.STAB_BOSS_D, "OUTER")]:
        svg.append(f'<circle cx="{x}" cy="202" r="{d*4}" fill="{pale}" stroke="{blue}" stroke-width=".8"/>')
        cross(x, 202, (w+fit)*8, (h+fit)*8, (a+fit)*8, (b+fit)*8, "white")
        txt(x, 237, f"{label}   Ø{d:g}", 5, blue, "middle", True)
    txt(12, 249, "Same cross socket. Thicker wall on the two outer bosses.", 4.8)
    txt(209, 48, "3    Stabiliser fit", 6.5, bold=True)
    txt(209, 58, "The real housing has four separate pillars.", 4.9)
    txt(209, 68, "Top view of the CAD approximation", 4.4, grey)
    rect(295, 151, 118, 124, pale, blue, 4)
    rect(295, 151, 86, 86, "white")
    rect(295, 151, 56, 56, "#f0f3f6", grey, 1)
    cross(295, 151, sx*11, ty*11, tt*11, st*11, ink)
    for x in (252, 338):
        rule(x, 108, x, 81, orange)
        rule(x, 108, x, 194, orange, 1.1)
    for y in (108, 194):
        rule(338, y, 371, y, orange)
        rule(252, y, 338, y, orange, 1.1)
    v.arrow_line((252, 84), (338, 84), orange)
    v.arrow_line((366, 108), (366, 194), orange)
    txt(295, 80, "A   Inside width", 5.3, orange, "middle", True)
    txt(373, 150, "B", 6, orange, bold=True)
    txt(373, 157, "Front", 4.6, orange)
    txt(373, 163, "to back", 4.6, orange)
    txt(295, 205, "FIXED HOUSING", 4.1, blue, "middle", True)
    txt(209, 226, "A  ≈ 4.4 mm          B  ≈ 5.2 mm", 6, orange, bold=True)
    txt(209, 238, "Approximate spans between the pillars.", 4.8)
    txt(209, 248, "These do not form a continuous rectangular opening.", 4.6)
    rule(12, 257, 408, 257, ink)
    txt(12, 269, f"Unverified CAD estimate     A and B = {P.MX_STEM_WINDOW:.1f} mm", 5.2, orange, bold=True)
    txt(12, 280, f"The model has a {sw:.1f} mm housing, so its assumed opening", 4.6)
    txt(12, 288, "runs through both sides. The outline above is illustrative.", 4.6)
    txt(209, 269, "Physical fit confirmed on 13 Dec 2026", 5.2, blue, bold=True)
    txt(209, 280, "The 59 test cap pressed freely. Both outer bosses", 4.6)
    txt(209, 288, "are Ø5.9 mm. The centre switch stays at Ø5.5 mm.", 4.6)
    return "\n".join(svg + ["</g></svg>"])
