"""Test print how-to sheets, drawn from the printed pieces (stage 23, scb-1ov).

Test prints 10's how-to was a scratch script outside the repo, drawn from
out/test_pairs/assembly.glb with matplotlib, and it drew the head's lid as a
frame with a void where the printed lid is solid (Adam, 10 Dec: "your
diagram of head lid doesn't represent the part"). Now the build draws each
sheet itself, one per plate, from the very meshes the plate is made of: each
piece's print file, moved back from where it lies on the bed to where it
sits in the model, home and then pulled apart along its push. model.py
checks every drawn piece against its print file and its solid
(test_howtos), so a piece that isn't printed can't be drawn.

This file only draws: an orthographic z-buffer renderer in numpy (so a part
in front is always in front, which matplotlib's painter's sort got wrong) and
the sheet's layout in Pillow. Each piece is labelled with its printed label,
pointing at where the label is cut into it.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# piece colours by their number in the joint (1, 2, 3), and the real parts' (the board)
PIECE_RGB = {1: (0.93, 0.55, 0.18), 2: (0.70, 0.72, 0.76), 3: (0.30, 0.55, 0.85)}
REAL_RGB = (0.25, 0.55, 0.32)
EDGE_RGB = (0.13, 0.13, 0.15)
PUSH_RGB = (24, 110, 220)
INK = (25, 25, 28)
GREY_INK = (95, 95, 100)


def basis(view, up=(0.0, 0.0, 1.0)):
    """The camera's right, up and towards-the-camera unit vectors for a view
    direction (from the model towards the camera), world z up."""
    d = np.asarray(view, float)
    d /= np.linalg.norm(d)
    u = np.asarray(up, float)
    if abs(d @ u) > 0.98:
        u = np.array([0.0, 1.0, 0.0])
    r = np.cross(u, d)
    r /= np.linalg.norm(r)
    return r, np.cross(d, r), d


class View:
    """An orthographic view of a set of points, fitted into w x h pixels
    with pad round it: project() takes world points to pixels (x right,
    y down) and a depth (larger is further)."""

    def __init__(self, view, pts, w, h, pad=24):
        self.r, self.u, self.d = basis(view)
        sx, sy = pts @ self.r, pts @ self.u
        self.x0, self.y1 = sx.min(), sy.max()
        span = max((sx.max() - sx.min()) / (w - 2 * pad), (sy.max() - sy.min()) / (h - 2 * pad))
        self.k = 1.0 / span
        self.ox = pad + ((w - 2 * pad) - (sx.max() - sx.min()) * self.k) / 2
        self.oy = pad + ((h - 2 * pad) - (sy.max() - sy.min()) * self.k) / 2
        self.w, self.h = w, h

    def project(self, p):
        p = np.atleast_2d(np.asarray(p, float))
        x = (p @ self.r - self.x0) * self.k + self.ox
        y = (self.y1 - p @ self.u) * self.k + self.oy
        return np.c_[x, y, -(p @ self.d)]


def raster(tri, w, h, chunk=3_000_000):
    """Z-buffer the screen triangles tri (n, 3, 3: x, y px, depth) at each
    pixel's centre: (depth, triangle index; -1 where none)."""
    zbuf = np.full(w * h, np.inf)
    ibuf = np.full(w * h, -1, dtype=np.int64)
    x, y, z = tri[:, :, 0], tri[:, :, 1], tri[:, :, 2]
    x0 = np.clip(np.ceil(x.min(1) - 0.5), 0, w - 1).astype(np.int64)
    x1 = np.clip(np.floor(x.max(1) - 0.5), 0, w - 1).astype(np.int64)
    y0 = np.clip(np.ceil(y.min(1) - 0.5), 0, h - 1).astype(np.int64)
    y1 = np.clip(np.floor(y.max(1) - 0.5), 0, h - 1).astype(np.int64)
    det = (y[:, 1] - y[:, 2]) * (x[:, 0] - x[:, 2]) + (x[:, 2] - x[:, 1]) * (y[:, 0] - y[:, 2])
    ok = (x1 >= x0) & (y1 >= y0) & (np.abs(det) > 1e-12)
    ids = np.nonzero(ok)[0]
    nx, ny = (x1 - x0 + 1)[ids], (y1 - y0 + 1)[ids]
    cnt = nx * ny
    ends = np.cumsum(cnt)
    start = 0
    while start < len(ids):
        stop = int(np.searchsorted(ends, (ends[start - 1] if start else 0) + chunk, side="right"))
        stop = max(stop, start + 1)
        sel = ids[start:stop]
        c = cnt[start:stop]
        t = np.repeat(sel, c)
        off = np.arange(c.sum()) - np.repeat(np.cumsum(c) - c, c)
        nxs = np.repeat(nx[start:stop], c)
        px = x0[t] + off % nxs
        py = y0[t] + off // nxs
        cx, cy = px + 0.5, py + 0.5
        dt = det[t]
        l1 = ((y[t, 1] - y[t, 2]) * (cx - x[t, 2]) + (x[t, 2] - x[t, 1]) * (cy - y[t, 2])) / dt
        l2 = ((y[t, 2] - y[t, 0]) * (cx - x[t, 2]) + (x[t, 0] - x[t, 2]) * (cy - y[t, 2])) / dt
        l3 = 1.0 - l1 - l2
        e = -1e-6
        inside = (l1 >= e) & (l2 >= e) & (l3 >= e)
        dep = (l1 * z[t, 0] + l2 * z[t, 1] + l3 * z[t, 2])[inside]
        flat = (py * w + px)[inside]
        tt = t[inside]
        order = np.lexsort((dep, flat))
        fs = flat[order]
        first = np.r_[True, fs[1:] != fs[:-1]]
        win = order[first]
        f, dd, ti = flat[win], dep[win], tt[win]
        better = dd < zbuf[f]
        zbuf[f[better]] = dd[better]
        ibuf[f[better]] = ti[better]
        start = stop
    return zbuf.reshape(h, w), ibuf.reshape(h, w)


def render(meshes, view, w, h, ss=2, fit=None, pad=24):
    """Draw meshes [(vertices, faces, rgb), ...], world mm, from view (a
    direction towards the camera), w x h pixels, supersampled ss times.
    fit: the points the view is fitted to (default every vertex), so two
    pictures can share one frame. Returns (an RGB image, its View at w x h,
    which mesh each pixel shows: an h x w array, -1 for none)."""
    pts = np.vstack([v for v, _, _ in meshes]) if fit is None else fit
    vw = View(view, pts, w * ss, h * ss, pad * ss)
    tris, cols, nrm, piece = [], [], [], []
    for k, (v, f, rgb) in enumerate(meshes):
        t = v[f]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        ln = np.linalg.norm(n, axis=1)
        keep = ln > 1e-12
        t, n = t[keep], n[keep] / ln[keep, None]
        front = n @ vw.d > -1e-3                    # a closed mesh's back faces are always hidden
        t, n = t[front], n[front]
        tris.append(vw.project(t.reshape(-1, 3)).reshape(-1, 3, 3))
        nrm.append(n)
        cols.append(np.repeat(np.array(rgb, float)[None], len(t), 0))
        piece.append(np.full(len(t), k))
    tri, nrm, col, piece = np.vstack(tris), np.vstack(nrm), np.vstack(cols), np.concatenate(piece)
    W, H = w * ss, h * ss
    zb, ib = raster(tri, W, H)
    hit = ib >= 0
    n = np.zeros((H, W, 3))
    n[hit] = nrm[ib[hit]]
    light = -0.35 * vw.r + 0.55 * vw.u + 0.75 * vw.d
    light /= np.linalg.norm(light)
    lam = np.clip(n @ light, 0, 1)
    face = np.clip(n @ vw.d, 0, 1)
    shade = 0.42 + 0.48 * lam + 0.12 * face
    img = np.ones((H, W, 3))
    img[hit] = col[ib[hit]] * shade[hit][:, None]
    # edges: where the piece changes, the surface folds, or the depth jumps
    pid = np.where(hit, piece[np.clip(ib, 0, None)], -1)
    pix = 1.0 / vw.k
    edge = np.zeros((H, W), bool)
    for a, b in (((slice(None), slice(1, None)), (slice(None), slice(None, -1))),
                 ((slice(1, None), slice(None)), (slice(None, -1), slice(None)))):
        dp = pid[a] != pid[b]
        fold = (n[a] * n[b]).sum(-1) < 0.82
        both = hit[a] & hit[b]
        nd = np.maximum(np.minimum(face[a], face[b]), 0.15)
        with np.errstate(invalid="ignore"):        # inf - inf off the parts: not both, so not an edge
            jump = np.abs(zb[a] - zb[b]) > pix * (2.5 + np.sqrt(1 - nd ** 2) / nd)
        e = dp | (both & (fold | jump))
        edge[a] |= e
        edge[b] |= e
    img[edge] = EDGE_RGB
    img = img.reshape(h, ss, w, ss, 3).mean((1, 3))
    out = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
    return out, View(view, pts, w, h, pad), pid[ss // 2::ss, ss // 2::ss]


def seen(pid, vw, at, k, r=3):
    """Whether mesh k shows at the world point at, within r pixels, in a
    picture render() drew (its View vw and pixels' meshes pid)."""
    x, y = vw.project(at)[0, :2]
    x, y = int(round(x)), int(round(y))
    win = pid[max(y - r, 0):y + r + 1, max(x - r, 0):x + r + 1]
    return bool((win == k).any())


def font(size, bold=False):
    """Pillow's own FreeType font, so the sheet draws the same on any machine."""
    return ImageFont.load_default(size=size)


def tag(draw, xy, text, rgb, size=26):
    """A label in a filled box, its colour the piece's, centred on xy."""
    f = font(size)
    l, t, r, b = draw.textbbox((0, 0), text, font=f)
    x, y = xy
    pw, ph = (r - l) / 2 + 7, (b - t) / 2 + 5
    fill = tuple(int(255 * c) for c in rgb)
    draw.rounded_rectangle((x - pw, y - ph, x + pw, y + ph), radius=6, fill=fill, outline=INK, width=2)
    draw.text((x - (r - l) / 2 - l, y - (b - t) / 2 - t), text, fill=INK, font=f)
    return pw, ph


def arrow(draw, p0, p1, rgb=PUSH_RGB, width=7, head=22):
    """A thick arrow from p0 to p1 (pixels)."""
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    v = p1 - p0
    L = np.linalg.norm(v)
    if L < 1:
        return
    u = v / L
    nrm = np.array([-u[1], u[0]])
    base = p1 - u * head
    draw.line([tuple(p0), tuple(base)], fill=rgb, width=width)
    draw.polygon([tuple(p1), tuple(base + nrm * head * 0.55), tuple(base - nrm * head * 0.55)], fill=rgb)


def wrap(text, f, width, draw):
    """text broken into lines no wider than width pixels."""
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split():
            t = (cur + " " + word).strip()
            if draw.textlength(t, font=f) <= width or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def callouts(draw, vw, origin, items, avoid_box=None):
    """Each (label, rgb, the label's middle in the world) as a tag off to the
    side, a leader to where the label is cut. Tags go outwards from origin
    (pixels), so they sit beside the drawing rather than on it."""
    for text, rgb, at in items:
        p = vw.project(at)[0, :2]
        v = p - np.asarray(origin, float)
        n = np.linalg.norm(v)
        v = v / n if n > 1 else np.array([1.0, 0.0])
        q = p + v * 70
        q[0] = min(max(q[0], 40), vw.w - 40)
        q[1] = min(max(q[1], 26), vw.h - 26)
        draw.line([tuple(p), tuple(q)], fill=INK, width=2)
        draw.ellipse((p[0] - 4, p[1] - 4, p[0] + 4, p[1] + 4), fill=INK)
        tag(draw, q, text, rgb)


def sheet(title, subtitle, rows, path, panel=(620, 470), text_w=560):
    """A how-to sheet: a title, then one row a joint, each its pieces pulled
    apart, home, and its steps. rows: [{"title", "steps", "legend": [(label,
    rgb, what)], "apart": (image, View, callouts, push (from, to) world),
    "home": (image, View, callouts)}]. Writes path (PNG)."""
    pw, ph = panel
    head_h = 120
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    f22 = font(22)

    def text_h(row):
        """The legend's and the steps' height, so the row holds all of it."""
        h = sum(max(40, 26 * len(wrap(what, f22, text_w - 90, probe)) + 14) for _, _, what in row["legend"])
        return h + 6 + 27 * len(wrap(row["steps"], f22, text_w - 10, probe))
    row_hs = [max(ph + 70, 56 + text_h(row) + 16) for row in rows]
    W = 2 * pw + text_w + 60
    H = head_h + sum(row_hs) + 20
    im = Image.new("RGB", (W, H), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.text((24, 18), title, fill=INK, font=font(44))
    dr.text((26, 74), subtitle, fill=GREY_INK, font=font(24))
    for i, row in enumerate(rows):
        y = head_h + sum(row_hs[:i])
        dr.line([(20, y - 6), (W - 20, y - 6)], fill=(210, 210, 214), width=2)
        dr.text((24, y + 4), row["title"], fill=INK, font=font(34))
        for j, key in enumerate(("apart", "home")):
            img, vw, items = row[key][:3]
            x = 20 + j * (pw + 10)
            im.paste(img, (x, y + 52))
            sub = ImageDraw.Draw(im)
            dr.text((x + 6, y + 52 + ph - 28), "pulled apart" if key == "apart" else "home",
                    fill=GREY_INK, font=font(22))
            if key == "apart" and row[key][3] is not None:
                a, b = row[key][3]
                pa, pb = vw.project(a)[0, :2] + (x, y + 52), vw.project(b)[0, :2] + (x, y + 52)
                arrow(sub, pa, pb)
            tile = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            callouts(ImageDraw.Draw(tile), vw, (pw / 2, ph / 2), items)
            im.paste(tile, (x, y + 52), tile)
        tx = 20 + 2 * (pw + 10) + 10
        ty = y + 56
        for lab, rgb, what in row["legend"]:
            pw_, ph_ = tag(dr, (tx + 34, ty + 16), lab, rgb, size=24)
            for k, line in enumerate(wrap(what, font(22), text_w - 90, dr)):
                dr.text((tx + 80, ty + 3 + 26 * k), line, fill=INK, font=font(22))
            ty += max(40, 26 * len(wrap(what, font(22), text_w - 90, dr)) + 14)
        ty += 6
        for line in wrap(row["steps"], font(22), text_w - 10, dr):
            dr.text((tx, ty), line, fill=INK, font=font(22))
            ty += 27
    im.save(path)
    return path
