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
            f'<text x="12" y="24.5" font-size="3.6" fill="{LINE}">Scribe Evolution enclosure, stage 9, 9 Dec 2026. '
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


# ---------------------------------------------------------------- the printer (stage 13)
PSRC = {  # the printer sheet's own key, on SRC's colours
    "cherry": "the maker's drawing (CSN-A4L manual, p6)",
    "estimate": "scaled off the maker's drawing, or a guess: please measure",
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
    """The CSN-A4L as the model draws it (model.printer_parts), with what
    Adam could measure to settle its guesses: the panel its side clips take,
    the clips' place, its two sockets on the back and the door's hinge."""
    W, H = SHEET
    svg = []
    C, E, A, D = (SRC[k][0] for k in ("cherry", "estimate", "assumed", "derived"))
    bw, bh = P.PRN_BODY_WH
    L, bt = P.PRN_BODY_L, P.PRN_BEZEL_T
    zw, zh = P.PRN_BODY[0], P.PRN_BODY[1]
    co, cl, chh = P.PRN_CLIP
    px, pz, pw, ph, pd = P.PRN_PLUGS
    dw, dh, dt = P.PRN_DOOR
    s = 1.4
    # ---- front: from the front, x to the right, z up
    fr = PView(svg, 75, 100, s)
    fr.rect(-zw / 2, -zh / 2, zw / 2, zh / 2)
    fr.rect(-bw / 2, -bh / 2, bw / 2, bh / 2, HIDDEN, "1.2 0.8")
    fr.rect(-dw / 2, -dh / 2, dw / 2, dh / 2, E, "2 1")
    fr.label("FRONT", zh / 2 + 11)
    fr.hdim(-zw / 2, zw / 2, zh / 2, zh / 2 + 6, f"{f(zw)} bezel", "cherry")
    fr.hdim(-bw / 2, bw / 2, -bh / 2, -zh / 2 - 6, f"{f(bw)} body (hidden)", "cherry")
    fr.vdim(-zh / 2, zh / 2, -zw / 2, -zw / 2 - 6, f"{f(zh)}", "cherry")
    fr.vdim(-bh / 2, bh / 2, bw / 2, zw / 2 + 6, f"{f(bh)} body", "cherry")
    fr.hdim(-dw / 2, dw / 2, dh / 2, dh / 2 - 4, f"door {f(dw)} x {f(dh)}", "estimate")
    fr.text(*fr.xy(0, -dh / 2 + 3), "MEASURE: which edge does the door hinge on?", E)
    fr.text(*fr.xy(0, -dh / 2 - 1.5), "(the model checks it open 100 degrees both ways)", E)
    # ---- top: from above, x to the right, the front (+y) up the sheet
    tp = PView(svg, 235, 128, s)
    tp.rect(-zw / 2, 0, zw / 2, bt)
    tp.rect(-bw / 2, -L, bw / 2, 0)
    for sg in (-1, 1):
        tp.rect(sg * bw / 2, -cl, sg * (bw / 2 + co), -P.PRN_PANEL_T, E)
    tp.rect(px - pw / 2, -L - pd, px + pw / 2, -L, E)
    tp.label("TOP (the clips stand out of the sides)", bt + 12)
    tp.hdim(-zw / 2, zw / 2, bt, bt + 5, f"{f(zw)}", "cherry")
    tp.vdim(0, bt, zw / 2, zw / 2 + 5, f"{f(bt)} bezel", "cherry")
    tp.vdim(-L, 0, -bw / 2, -zw / 2 - 5, f"{f(L)} body", "cherry")
    tp.vdim(-P.PRN_PANEL_T, 0, bw / 2 + co, bw / 2 + co + 7, f"{f(P.PRN_PANEL_T)}: MEASURE the bezel to the clip&#8217;s catch", "estimate")
    tp.text(*tp.xy(bw / 2 + co + 9.5, -6), "(the panel it grips: PRN_PANEL_T,", E, "start")
    tp.text(*tp.xy(bw / 2 + co + 9.5, -10), "the head's wall is thinned to it)", E, "start")
    tp.vdim(-cl, 0, bw / 2 + co, bw / 2 + co + 30, f"{f(cl)} clip's reach", "estimate")
    tp.hdim(bw / 2, bw / 2 + co, -cl, -cl - 5, f"{f(co)} out", "estimate")
    tp.hdim(px - pw / 2, px + pw / 2, -L - pd, -L - pd - 5, f"{f(pw)}", "estimate")
    tp.vdim(-L - pd, -L, px + pw / 2, px + pw / 2 + 6, f"{f(pd)} out", "estimate")
    tp.hdim(0, px, -L, -L - pd - 12, f"{f(abs(px))} left of the middle", "estimate")
    tp.text(*tp.xy(0, -L - pd - 19), "MEASURE: where the two sockets are on the back face, and how", E)
    tp.text(*tp.xy(0, -L - pd - 23), "far each plug, with its lead bent down, stands out behind it", E)
    # ---- side: from the right, the front to the right, z up
    sd = PView(svg, 100, 228, s)
    sd.rect(0, -zh / 2, bt, zh / 2)
    sd.rect(-L, -bh / 2, 0, bh / 2)
    sd.rect(-cl, -chh / 2, -P.PRN_PANEL_T, chh / 2, E)
    sd.rect(-L - pd, pz - ph / 2, -L, pz + ph / 2, E)
    sd.label("RIGHT SIDE", zh / 2 + 8)
    sd.text(*sd.xy(-(cl + P.PRN_PANEL_T) / 2, chh / 2 + 2), f"clip, {f(chh)} tall, at mid height", E)
    sd.vdim(pz - ph / 2, pz + ph / 2, -L - pd, -L - pd - 5, f"plugs {f(ph)}", "estimate")
    head = [f'<rect x="0" y="0" width="{W}" height="{H}" fill="white"/>',
            f'<rect x="5" y="5" width="{W - 10}" height="{H - 10}" fill="none" stroke="{LINE}" stroke-width="0.5"/>',
            f'<text x="12" y="17" font-size="7" font-weight="bold" fill="{LINE}">CSN-A4L printer: '
            f'the model, and what to measure</text>',
            f'<text x="12" y="24.5" font-size="3.6" fill="{LINE}">Scribe Evolution enclosure, stage 13, 9 Dec 2026. '
            f'mm, drawn at 1.4:1. Every size is coloured by where it came from. Grey dashed: hidden edges.</text>']
    ky = 255
    head.append(f'<text x="250" y="{ky}" font-size="4" font-weight="bold" fill="{LINE}">Key</text>')
    for i, (k, txt) in enumerate(PSRC.items()):
        y = ky + 6.5 + 5.6 * i
        head.append(f'<rect x="250" y="{y - 3.2}" width="8" height="3.8" fill="{SRC[k][0]}"/>')
        head.append(f'<text x="261" y="{y}" font-size="3.4" fill="{SRC[k][0]}">{txt}</text>')
    body = "\n".join(head + svg)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}" '
            f'font-family="Helvetica, Arial, sans-serif">\n{body}\n</svg>\n')
