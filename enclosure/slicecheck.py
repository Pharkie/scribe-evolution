"""What Bambu Studio will say about a part, before it gets there (sp-mfn, 2026-12-01).

*** WHY THIS EXISTS. *** The cable key reached Bambu Studio printed top face
down and Bambu said "floating cantilever": its click's arm sat above its slit,
so the arm's lowest edge started 9 mm out over air with only its root holding
it. support_faces() had passed it, because every face of it was 45 degrees. A
check of face angles cannot see where an overhang STARTS. A slicer can,
because it compares each layer with the one below, so this does the same.

*** COPIED FROM BAMBU STUDIO, NOT INVENTED. *** Bambu Studio v02.09.02.62
(github.com/bambulab/BambuStudio, tag v02.09.02.62, released 2026-11-24):

  src/libslic3r/PrintObject.cpp 6787-6801, is_support_necessary(): the
      warning "It seems object X has floating regions" when detect_overhangs()
      found any sharp tail, else "floating cantilever" when a cantilever
      reaches more than 6 mm (cantilevel_dist_thresh = scale_(6)). Nothing
      else warns: "large overhangs" is in the message table (1350-1352) but
      is_support_necessary() never returns it.
  src/libslic3r/Support/TreeSupport.cpp 890-1381, detect_overhangs(true):
      1119    each layer is first made "extrudable": what is left after an
              opening by half a line width, grown by a line width, back
              inside the slice (anything thinner than a line goes)
      924-926 the threshold angle is support_threshold_angle + 1, so 31
      1241    a layer may stand out lower_layer->height / tan(31) = 0.333 past
              the one below before it is an overhang
      1289-1323 a SHARP TAIL ("floating regions"): an island of this layer
              that, grown by 0.1 of a line, touches nothing of the layer below
              nor of the one below that, under 10 x 10 mm2 in area (and in
              its box, or gone when shrunk by 2.5 lines), and not gone when
              shrunk by 0.1 of a line. Never on the first layer
      1326-1374 a CANTILEVER: an overhang with a contour (its outline or a
              hole's) none of whose points is within a line width of the
              layer below; or else whose outline's farthest point is more
              than 3 mm from where it meets the layer below (the overhang
              within that layer grown by max(line, 0.333) + 0.1). That
              "from" is MultiPoint::distance_to(), the nearest VERTEX of
              those polygons, not the nearest point of them
  src/libslic3r/Support/SupportParameters.hpp 416: thresh_big_overhang 10 mm
  src/libslic3r/libslic3r.h 91: g_config_support_sharp_tails = true
  resources/profiles/BBL/process/fdm_process_common.json, which the X1C's
      "0.20mm Standard @BBL X1C" inherits: layer_height 0.2,
      initial_layer_print_height 0.2, line_width 0.42,
      support_threshold_angle 30

*** WHERE IT DIFFERS FROM BAMBU, ON PURPOSE OR BY NECESSITY. ***
  - Bambu does it on Clipper polygons. This rasterises each slice at RES
    (0.05 mm) and works on the pixels: no new dependency, numpy and scipy
    come with build123d. Polygon vertices, which Bambu's cantilever distance
    is measured between, are the traced outline simplified to within one
    pixel (Douglas-Peucker), so a straight edge keeps only its ends, as
    Clipper's polygon does. A reach within a pixel or two of 3 or 6 mm can
    go either way.
  - Bambu warns about a cantilever only over 6 mm. One of 3 to 6 mm it still
    marks as a cantilever and supports when support is on, so it is reported
    too, as "a cantilever Bambu would support": support it would put in.
  - Bambu also supports every other overhang when support is on (the X1C
    profile's max_bridge_length is 0, so even bridges). Those are NOT
    reported: a flat ceiling held all round is a bridge and prints, and the
    project's support_faces() still holds every downward face to 45 degrees
    on the parts it is run on.
  - Slopes between about 28 and 31 degrees stand out less than a pixel a
    layer and are not seen. Bambu does not warn about them either.

*** STRICTER THAN BAMBU: A LARGE OVERHANG (scb-bni.3, 8 Dec 2026). *** Up
to be7188c this reported only what Bambu warns about, and the owner's print
of be7188c's test plate showed that is not enough. Two areas printed onto
nothing, and Bambu (sliced from its CLI, support off, as printed) warned
about neither and printed both as "Bridge":
  - the cap's pocket ceiling, layer 17 (z 3.4): 299 mm2 in one piece, held
    all round, so no cantilever; its underside came out as spaghetti;
  - the LED channel's shelf, layer 6 (z 1.2): a flat ledge 139 mm2 in the
    test arc (all round in the base), held along one side only. It reaches
    2.95 from where it meets the layer below, 0.05 under the 3.0 cantilever
    line, so not a cantilever either. Bambu ran its bridge lines along it.
So an overhang (what stands out more than STEP past the layer below) of
more than BIG x BIG = 100 mm2 in one piece in one layer is now a finding,
"large overhang", whatever holds it: thresh_big_overhang is Bambu's own
size for an overhang it calls big, and "large overhangs" is in its message
table, though it never says it. The pieces known to print well stay under
it: the rocker panel's opening top is 25 mm2, the switch plate has none.

*** STRICTER THAN BAMBU: A ONE-SIDED LEDGE (scb-gxj, 23 Dec 2026). *** A small
ledge held on one side, under 3.0, was still not seen. Now an overhang pixel
more than LEDGE from the layer below must be held on two opposite sides
(one_sided), and LEDGE_AREA of pixels that are not is a finding, "one-sided
ledge". LEDGE comes from the printed pieces, reaches as this file measures them:
  badly: the LED channel's shelf (be7188c, scb-bni.2; 2.6 wide, 3.0 here);
  well: test_joint2_head's 16 mm2 reaching 1.8 (Test prints 10), and the rocker
      panel's opening top, a bridge (Test prints 3);
  well, further out: the rocker panel's corner at z 3.4, 2.7 but one line wide,
      0.54 mm2 past LEDGE: hence LEDGE_AREA.
Nothing printed lies between 1.8 and 2.6, so LEDGE is 2.0.
"""
from __future__ import annotations

import math
import struct
import sys

import numpy as np
from scipy import ndimage

# --- Bambu Studio's numbers (see the docstring for where each is from) ------
LAYER = 0.2                     # layer_height, and the first layer's
LINE = 0.42                     # line_width
THRESH_DEG = 30 + 1             # support_threshold_angle + 1
STEP = LAYER / math.tan(math.radians(THRESH_DEG))   # 0.333: how far a layer may stand out
CANTILEVER = 3.0                # a cantilever reaches more than this
WARN_CANTILEVER = 6.0           # ...and is WARNED about over this
BIG = 10.0                      # thresh_big_overhang
LARGE = BIG * BIG               # ours: an overhang over this, mm2, is a finding
SMALL_R = 2.5 * LINE            # radius_thresh_small_overhang
LEDGE = 2.0                     # ours: a one-sided ledge reaching more is a finding
LEDGE_AREA = 1.0                # mm2 of it that far out: less is a raster speck
SPAN = 15.0                     # mm: the longest straight bridge the second walk takes
ANGLES = 36                     # its directions, every 5 degrees
SLIVER = 0.3                    # mm from a held pixel: the walks' rounding
# --- ours -------------------------------------------------------------------
RES = 0.05                      # the raster's pixel, mm
PAD = 8.0                       # the window round what is new in a layer:
                                # past WARN_CANTILEVER, so a reach measured
                                # inside it is the true one up to the warning


def stl_triangles(path) -> np.ndarray:
    """A binary STL's triangles, (n, 3, 3)."""
    with open(path, "rb") as f:
        f.seek(80)
        n = struct.unpack("<I", f.read(4))[0]
        data = np.frombuffer(f.read(50 * n), dtype=np.dtype([
            ("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), count=n)
    return data["v"].astype(np.float64)


def _segments(tris: np.ndarray, z: float) -> np.ndarray:
    """Where the plane at z cuts the triangles, (m, 2, 2) xy. A vertex AT z
    counts as above it, so every edge is cut once and the outline closes."""
    above = tris[:, :, 2] >= z
    k = above.sum(1)
    t, a = tris[(k == 1) | (k == 2)], above[(k == 1) | (k == 2)]
    if len(t) == 0:
        return np.zeros((0, 2, 2))
    pts = []
    for i, j in ((0, 1), (1, 2), (2, 0)):
        cut = a[:, i] != a[:, j]
        p, q = t[:, i], t[:, j]
        dz = np.where(cut, q[:, 2] - p[:, 2], 1.0)
        s = np.where(cut, (z - p[:, 2]) / dz, 0.0)
        pts.append((p[:, :2] + s[:, None] * (q[:, :2] - p[:, :2]), cut))
    # each mixed triangle has exactly two cut edges: take them in order
    xy = np.stack([p for p, _ in pts], 1)              # (m, 3, 2)
    cut = np.stack([c for _, c in pts], 1)              # (m, 3)
    order = np.argsort(~cut, axis=1, kind="stable")[:, :2]
    return np.take_along_axis(xy, order[:, :, None], 1)


def _fill(seg: np.ndarray, x0: float, y0: float, w: int, h: int, res: float = RES) -> np.ndarray:
    """Pixels res across whose centres are inside the outline (even-odd), (h, w) bool."""
    if len(seg) == 0:
        return np.zeros((h, w), bool)
    p, q = seg[:, 0], seg[:, 1]
    lo, hi = np.minimum(p[:, 1], q[:, 1]), np.maximum(p[:, 1], q[:, 1])
    r0 = np.clip(np.ceil((lo - y0) / res - 0.5), 0, h).astype(np.int64)
    r1 = np.clip(np.ceil((hi - y0) / res - 0.5), 0, h).astype(np.int64)
    n = r1 - r0
    keep = n > 0
    p, q, r0, n = p[keep], q[keep], r0[keep], n[keep]
    if len(n) == 0:
        return np.zeros((h, w), bool)
    idx = np.repeat(np.arange(len(n)), n)
    rows = r0[idx] + np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    yc = y0 + (rows + 0.5) * res
    pi, qi = p[idx], q[idx]
    x = pi[:, 0] + (yc - pi[:, 1]) * (qi[:, 0] - pi[:, 0]) / (qi[:, 1] - pi[:, 1])
    cols = np.clip(np.ceil((x - x0) / res - 0.5), 0, w).astype(np.int64)
    tog = np.zeros((h, w + 1), np.uint8)
    np.add.at(tog, (rows, cols), 1)
    # parity only, so uint8 may wrap
    return (np.cumsum(tog, axis=1, dtype=np.uint8) & 1).astype(bool)[:, :w]


def _edt(b: np.ndarray, res: float = RES) -> np.ndarray:
    """Each True pixel's distance in mm to the nearest False one (inf if none)."""
    if b.all():
        return np.full(b.shape, np.inf)
    return ndimage.distance_transform_edt(b) * res


def grow(b: np.ndarray, d: float, res: float = RES) -> np.ndarray:
    if not b.any():
        return b.copy()
    return _edt(~b, res) <= d + res / 2


def shrink(b: np.ndarray, d: float) -> np.ndarray:
    return _edt(b) > d + RES / 2


def extrudable(b: np.ndarray) -> np.ndarray:
    """TreeSupport.cpp 1119: lslices_extrudable."""
    return b & grow(shrink(b, LINE / 2), LINE)


_EIGHT = np.ones((3, 3), bool)
_MOORE = [(0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1)]


def _trace(region: np.ndarray) -> np.ndarray:
    """The outline of one 8-connected region, its boundary pixels in order
    (Moore neighbour tracing), (k, 2) as (row, col)."""
    r = np.pad(region, 1)
    ys, xs = np.nonzero(r)
    start = (int(ys[0]), int(xs[0]))
    out, cur, back = [start], start, 0           # came from the west
    first = None
    for _ in range(8 * int(region.sum()) + 16):
        for k in range(1, 9):
            d = (back + k) % 8
            ny, nx = cur[0] + _MOORE[d][0], cur[1] + _MOORE[d][1]
            if r[ny, nx]:
                pd = (back + k - 1) % 8
                py, px = cur[0] + _MOORE[pd][0], cur[1] + _MOORE[pd][1]
                nxt = (ny, nx)
                back = _MOORE.index((py - ny, px - nx))
                break
        else:
            break                                # a single pixel
        if first is None:
            first = nxt
        elif cur == start and nxt == first:
            break                                # Jacob's stopping criterion
        cur = nxt
        out.append(cur)
    if len(out) > 1 and out[-1] == start:
        out.pop()
    return np.array(out) - 1


def _rdp(pts: np.ndarray, eps: float) -> np.ndarray:
    """Douglas-Peucker on an open polyline: which points to keep."""
    keep = np.zeros(len(pts), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = pts[i], pts[j]
        ab = b - a
        L = math.hypot(*ab)
        seg = pts[i + 1:j] - a
        dist = (np.abs(ab[0] * seg[:, 1] - ab[1] * seg[:, 0]) / L if L > 0
                else np.hypot(seg[:, 0], seg[:, 1]))
        k = int(np.argmax(dist))
        if dist[k] > eps:
            keep[i + 1 + k] = True
            stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return keep


def vertices(region: np.ndarray) -> np.ndarray:
    """A region's outline as a polygon's vertices: traced, then simplified
    to within a pixel, so a straight edge keeps its two ends. (row, col)."""
    loop = _trace(region).astype(float)
    if len(loop) < 4:
        return loop
    far = int(np.argmax(np.hypot(*(loop - loop[0]).T)))
    a, b = loop[:far + 1], np.vstack([loop[far:], loop[:1]])
    ka, kb = _rdp(a, 1.0), _rdp(b, 1.0)
    return np.vstack([a[ka], b[kb][1:-1]])


def contours(comp: np.ndarray) -> list[tuple[str, np.ndarray]]:
    """A component's outline and each of its holes' outlines, as regions to
    trace: ("outline", the filled component) and ("hole", each hole)."""
    filled = ndimage.binary_fill_holes(comp)
    out = [("outline", filled)]
    holes, nh = ndimage.label(filled & ~comp)
    for i in range(1, nh + 1):
        out.append(("hole", holes == i))
    return out


def check_object(meshes: list[np.ndarray], first_z: float = 0.0) -> list[dict]:
    """Every layer of one object against the one below, as Bambu's
    detect_overhangs(true). `meshes` are its solids' triangles, laid as
    printed; their union is the object. Returns a finding per problem:
    kind ("floating region", "floating cantilever", "cantilever", "large
    overhang"), z (the
    layer's top), x, y (the middle of it, in the laid frame), area (mm2) and
    reach (mm, for a cantilever)."""
    allv = np.concatenate([m.reshape(-1, 3) for m in meshes])
    lo, hi = allv.min(0), allv.max(0)
    x0, y0 = lo[0] - 1.0, lo[1] - 1.0
    w = int(math.ceil((hi[0] - x0 + 1.0) / RES))
    h = int(math.ceil((hi[1] - y0 + 1.0) / RES))
    found: list[dict] = []
    below = below2 = None            # the raw slices of the two layers below
    n_layers = int(math.ceil((hi[2] - first_z) / LAYER - 1e-6))
    # *** a layer is the one below it unless something changes between them ***:
    # a vertex between the two slices (a vertex AT a slice counts above it),
    # or a sloping triangle across the gap. Vertical walls alone cut the same
    # outline at both heights, so most layers of these parts need no raster
    tz = [m[:, :, 2] for m in meshes]
    vz = np.concatenate([t.ravel() for t in tz])
    slope = []
    for m, t in zip(meshes, tz):
        nz = np.cross(m[:, 1] - m[:, 0], m[:, 2] - m[:, 0])[:, 2]
        keep = np.abs(nz) > 1e-9
        slope.append(np.stack([t[keep].min(1), t[keep].max(1)], 1))
    slope = np.concatenate(slope)
    for li in range(n_layers):
        z = first_z + (li + 0.5) * LAYER       # Bambu slices mid-layer
        if below is not None:
            zb = z - LAYER
            same = (not ((vz >= zb) & (vz < z)).any()
                    and not ((slope[:, 0] < z) & (slope[:, 1] > zb)).any())
            if same:
                below2 = below
                continue
        cur = np.zeros((h, w), bool)
        for m in meshes:
            cur |= _fill(_segments(m, z), x0, y0, w, h)
        if below is not None and li >= 1:
            diff = cur ^ below
            if diff.any():
                cand = _candidates(cur, below, diff)
                if cand.any():
                    found += _layer(cur, below, below2, cand, li, x0, y0)
        below2, below = below, cur
    return found


def _square(b: np.ndarray, grow_: bool, half: int) -> np.ndarray:
    f = ndimage.maximum_filter if grow_ else ndimage.minimum_filter
    return f(b.view(np.uint8), size=2 * half + 1).astype(bool)


def _candidates(cur, below, diff) -> np.ndarray:
    """*** WHERE AN OVERHANG CAN BE, cheaply, so the exact test runs only
    there. *** Every layer differs from the one below somewhere (a chamfer's
    ring round a whole part), and the exact test needs distance maps, which
    are dear. Square filters are cheap, and each is chosen to err towards
    KEEPING a pixel: the layer below's printable part ("extrudable") made too
    small, this layer's too big, and STEP's circle by a square inside it.
    *** Against the layer below's printable part, not its slice ***: the face-
    down cable key's arm starts over a sliver thinner than a line, which
    Bambu drops, so the arm starts in air; against the raw slice it did not.
    Only in tiles near where the two layers differ (an overhang is within a
    millimetre of a change), each with a margin past the filters' reach, so
    a chamfer's ring round a big part costs its perimeter, not its area."""
    T, M = 128, 24                                   # a tile, its margin: px
    hw, g = LINE / 2 + RES / 2, LINE + RES / 2      # extrudable's shrink and grow
    r2 = RES * math.sqrt(2)
    h, w = cur.shape
    th, tw = -(-h // T), -(-w // T)
    act = np.zeros((th * T, tw * T), bool)
    act[:h, :w] = diff
    act = ndimage.binary_dilation(act.reshape(th, T, tw, T).any((1, 3)), _EIGHT)
    out = np.zeros_like(cur)
    for i, j in np.argwhere(act):
        r0, r1, c0, c1 = i * T, min((i + 1) * T, h), j * T, min((j + 1) * T, w)
        R0, R1, C0, C1 = max(r0 - M, 0), min(r1 + M, h), max(c0 - M, 0), min(c1 + M, w)
        c, b = cur[R0:R1, C0:C1], below[R0:R1, C0:C1]
        if not c.any():
            continue
        under = b & _square(_square(b, False, math.ceil(hw / RES)), True, int(g / r2))
        over = c & _square(_square(c, False, int(hw / r2)), True, math.ceil(g / RES))
        near = _square(under, True, int((STEP + RES / 2) / r2))
        out[r0:r1, c0:c1] = (over & ~near)[r0 - R0:r1 - R0, c0 - C0:c1 - C0]
    return out


def _layer(cur, below, below2, new, li, x0, y0) -> list[dict]:
    """One layer: a window round each cluster of what is new in it, PAD out."""
    out = []
    pad, b = int(PAD / RES), int(round(1.0 / RES))       # b: pixels a millimetre
    h, w = cur.shape
    # cluster the new pixels on a millimetre grid, PAD / 2 apart at most
    hb, wb = -(-h // b), -(-w // b)
    blk = np.zeros((hb * b, wb * b), bool)
    blk[:h, :w] = new
    blk = blk.reshape(hb, b, wb, b).any((1, 3))
    blk = ndimage.binary_dilation(blk, _EIGHT, iterations=int(PAD / 2))
    lab, _ = ndimage.label(blk, _EIGHT)
    for bs in ndimage.find_objects(lab):
        q0, q1 = bs[0].start * b, min(bs[0].stop * b, h)
        p0, p1 = bs[1].start * b, min(bs[1].stop * b, w)
        if not new[q0:q1, p0:p1].any():
            continue
        r0, r1 = max(q0 - pad, 0), min(q1 + pad, h)
        c0, c1 = max(p0 - pad, 0), min(p1 + pad, w)
        win = (slice(r0, r1), slice(c0, c1))
        core = np.zeros((r1 - r0, c1 - c0), bool)
        core[q0 - r0:q1 - r0, p0 - c0:p1 - c0] = new[q0:q1, p0:p1]
        for f in _window(cur[win], below[win], None if below2 is None else below2[win], core):
            f["layer"] = li + 1
            f["z"] = (li + 1) * LAYER
            f["x"] = x0 + (c0 + f.pop("col") + 0.5) * RES
            f["y"] = y0 + (r0 + f.pop("row") + 0.5) * RES
            out.append(f)
    return out


def _walk(p: np.ndarray, u: np.ndarray, ov: np.ndarray, supp: np.ndarray, limit: int) -> np.ndarray:
    """From each pixel p (n, 2) along the unit step u (n, 2), in (row, col):
    how many pixels on the first supported one is, through overhang only;
    -1 if air (or the window's edge, or limit) comes first."""
    out = np.full(len(p), -1)
    live = np.arange(len(p))
    h, w = ov.shape
    for k in range(1, limit + 1):
        q = np.rint(p[live] + k * u[live]).astype(np.int64)
        inside = (q[:, 0] >= 0) & (q[:, 0] < h) & (q[:, 1] >= 0) & (q[:, 1] < w)
        live, q = live[inside], q[inside]
        held = supp[q[:, 0], q[:, 1]]
        out[live[held]] = k
        live = live[~held & ov[q[:, 0], q[:, 1]]]
        if len(live) == 0:
            break
    return out


def one_sided(far: np.ndarray, ov: np.ndarray, supp: np.ndarray) -> np.ndarray:
    """*** WHICH OF AN OVERHANG'S FAR PIXELS ARE HELD ON ONE SIDE ONLY ***
    (scb-gxj). A pixel is held on both sides if walking straight on AWAY from
    its nearest supported pixel reaches support again: a bridge of any length,
    between walls at any angle, and a ledge along a curved wall is walked
    across, not along its chord. Failing that, if a straight line through it,
    at one of ANGLES directions, ends on support both ways within SPAN (a
    ceiling held on three sides). The rest are returned, as a mask. `ov` is
    one overhang, `supp` the rest of the layer. Only support it TOUCHES holds
    it: a wall the nearest across a gap of air does not."""
    out = np.zeros_like(far)
    p = np.argwhere(far)
    supp = supp & ndimage.binary_dilation(ov, _EIGHT)
    if len(p) == 0 or not supp.any():
        out[far] = True
        return out
    _, ind = ndimage.distance_transform_edt(~supp, return_indices=True)
    away = p - ind[:, p[:, 0], p[:, 1]].T
    u = away / np.hypot(away[:, 0], away[:, 1])[:, None]
    left = p[_walk(p, u, ov, supp, int(max(ov.shape) * 1.5)) < 0]
    span = int(round(SPAN / RES))
    for i in range(ANGLES):
        if len(left) == 0:
            break
        a = math.pi * i / ANGLES
        v = np.tile([math.sin(a), math.cos(a)], (len(left), 1))
        t1, t2 = _walk(left, v, ov, supp, span), _walk(left, -v, ov, supp, span)
        left = left[~((t1 >= 0) & (t2 >= 0) & (t1 + t2 <= span))]
    out[left[:, 0], left[:, 1]] = True
    # a sliver beside held pixels is the walks' rounding, not a ledge (a bridge
    # a few degrees off a walked direction leaves wedges along its sides)
    held = far & ~out
    return out & ~grow(held, SLIVER) if held.any() else out


def _window(cur, below, below2, core) -> list[dict]:
    out = []
    ex, ex_b = extrudable(cur), extrudable(below)
    d_b = _edt(~ex_b)                  # every pixel's distance to the layer below
    a_px = RES * RES
    # --- sharp tails: islands touching nothing below (TreeSupport.cpp 1289-1323)
    isl, n = ndimage.label(ex, _EIGHT)
    tails = []                        # the islands found floating
    d_b2 = None
    m = 2 + int(SMALL_R / RES)
    for i, sl in enumerate(ndimage.find_objects(isl), 1):
        s0 = slice(max(sl[0].start - m, 0), sl[0].stop + m)
        s1 = slice(max(sl[1].start - m, 0), sl[1].stop + m)
        one = isl[s0, s1] == i
        if not (one & core[s0, s1]).any():
            continue
        # grown by a tenth of a line, does it touch the layer below?
        if d_b[s0, s1][one].min() <= 0.1 * LINE + RES / 2:
            continue
        if below2 is not None:
            if d_b2 is None:
                d_b2 = _edt(~extrudable(below2))
            if d_b2[s0, s1][one].min() <= 0.1 * LINE + RES / 2:
                continue
        area = one.sum() * a_px
        hb, wb = (sl[0].stop - sl[0].start) * RES, (sl[1].stop - sl[1].start) * RES
        if area >= BIG * BIG:
            continue
        if hb * wb >= BIG * BIG and shrink(one, SMALL_R).any():
            continue
        if not shrink(one, 0.1 * LINE).any():
            continue
        cy, cx = ndimage.center_of_mass(one)
        tails.append(i)
        out.append({"kind": "floating region", "row": cy + s0.start, "col": cx + s1.start,
                    "area": area, "reach": 0.0})
    # --- overhangs and cantilevers (TreeSupport.cpp 1241-1249, 1326-1374)
    ov = ex & (d_b > STEP + RES / 2)
    if not ov.any():
        return out
    # lower_layer_support_thresh is the layer below grown by a line, so the
    # distance to it is the distance to the layer below less a line
    d_support = np.maximum(d_b - LINE, 0.0)
    meets = d_b <= max(LINE, STEP) + 0.1 + RES / 2     # lower_layer_offseted, grown again
    lab, n = ndimage.label(ov, _EIGHT)
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        # a margin round it, for tracing and for the strip it meets
        s0 = slice(max(sl[0].start - 2, 0), sl[0].stop + 2)
        s1 = slice(max(sl[1].start - 2, 0), sl[1].stop + 2)
        comp = lab[s0, s1] == i
        if not (comp & core[s0, s1]).any():
            continue
        if tails and np.isin(isl[s0, s1][comp], tails).all():
            continue                  # a floating region already: Bambu says that
        area = float(comp.sum() * a_px)
        if area > LARGE:              # ours, stricter than Bambu (see the docstring)
            cy, cx = ndimage.center_of_mass(comp)
            out.append({"kind": "large overhang", "row": cy + s0.start, "col": cx + s1.start,
                        "area": area, "reach": float(d_b[s0, s1][comp].max())})
            continue
        reach, floating = None, False
        for kind, region in contours(comp):
            # a hole's own edge pixels stand for its outline: within a pixel
            v = vertices(region).astype(int)
            dv = d_support[s0, s1][v[:, 0], v[:, 1]]
            if (dv <= RES / 2).any():
                continue
            floating, reach = True, float(dv.max())
            break
        if not floating:
            strip = comp & meets[s0, s1]
            if not strip.any():
                continue
            sv = []
            slab, sn = ndimage.label(strip, _EIGHT)
            for j in range(1, sn + 1):
                for _, region in contours(slab == j):
                    sv.append(vertices(region))
            sv = np.vstack(sv) * RES
            ov_v = vertices(ndimage.binary_fill_holes(comp)) * RES
            dd = np.sqrt(((ov_v[:, None, :] - sv[None, :, :]) ** 2).sum(-1)).min(1)
            reach = float(dd.max())
            if reach <= CANTILEVER:
                f = _ledge(comp, s0, s1, d_b, ov, ex, a_px)
                if f:
                    out.append(f)
                continue
        cy, cx = ndimage.center_of_mass(comp)
        out.append({"kind": "floating cantilever" if reach > WARN_CANTILEVER else "cantilever",
                    "row": cy + s0.start, "col": cx + s1.start,
                    "area": float(comp.sum() * a_px), "reach": reach,
                    "floating": floating})
    return out


def _ledge(comp, s0, s1, d_b, ov, ex, a_px) -> dict | None:
    """The one-sided ledge in one overhang that nothing above reports, if any."""
    far = comp & (d_b[s0, s1] > LEDGE + RES / 2)
    if far.sum() * a_px < LEDGE_AREA:
        return None
    whole = np.zeros_like(ov)
    whole[s0, s1] = far
    this = np.zeros_like(ov)
    this[s0, s1] = comp
    alone = one_sided(whole, this, ex & ~ov)
    if alone.sum() * a_px < LEDGE_AREA:
        return None
    cy, cx = ndimage.center_of_mass(alone)
    return {"kind": "one-sided ledge", "row": cy, "col": cx,
            "area": float(comp.sum() * a_px), "reach": float(d_b[alone].max())}


# --- thin walls (scb-byb, stage 20): not Bambu's, ours ------------------------
# extrudable() drops what is under one line, so nothing above saw a wall of
# one or two lines. A 0.4 nozzle lays a wall of two lines (THIN) or more
# properly; under that it is one line, or gaps.
THIN = 0.8                      # mm: a wall thinner than this is reported
THIN_AREA = 0.3                 # mm2 in a layer: smaller specks are not
THIN_LAYERS = 3                 # ...nor what lasts fewer layers than this
# Two passes (scb-21j, stage 22): at RES the head body took 173 s, too slow to
# gate every part. So the whole part is scanned first at COARSE, looser than
# the real test (an opening by a disc THIN + 2 COARSE across, pieces over
# THIN_AREA / 4 no more than THIN + 3 COARSE across), and only each layer's
# candidates are scanned again at RES by the real test, in one window
# THIN_MARGIN round each group of them.
COARSE = 0.15                   # mm: the first pass's pixel
THIN_MARGIN = 2.0               # mm round each candidate, for the second pass


def _thin_pieces(seg: np.ndarray, x0: float, y0: float, w: int, h: int, limit: float,
                 res: float, area: float, most: float) -> list[dict]:
    """One layer's thin pieces (seg, its outline) at res, in the window
    from (x0, y0), w by h pixels: what an opening by a disc limit
    across does not reach, each piece of area or more whose deepest pixel
    is under most across. Each: x, y (its middle), area, t (its least
    width), box (x0, y0, x1, y1)."""
    b = _fill(seg, x0, y0, w, h, res)
    out = []
    if not b.any():
        return out
    d = _edt(b, res)
    thin = b & ~grow(d > limit / 2 + res / 2, limit / 2, res)
    if not thin.any():
        return out
    lab, k = ndimage.label(thin, structure=_EIGHT)
    idx = np.arange(1, k + 1)
    areas = ndimage.sum(np.ones(lab.shape), lab, idx) * res * res
    dms = ndimage.maximum(d, lab, idx)
    mid = ndimage.center_of_mass(np.ones(lab.shape), lab, idx)
    for a, dm, (r, c), sl in zip(areas, dms, mid, ndimage.find_objects(lab)):
        if a >= area and 2 * dm < most:
            out.append(dict(x=x0 + (c + 0.5) * res, y=y0 + (r + 0.5) * res, area=float(a), t=float(2 * dm),
                            box=(x0 + sl[1].start * res, y0 + sl[0].start * res, x0 + sl[1].stop * res,
                                 y0 + sl[0].stop * res)))
    return out


def thin_walls(tris: np.ndarray, limit: float = THIN, one_pass: bool = False) -> list[dict]:
    """Every place in a part, laid as printed, where a slice is narrower
    than limit: what an opening by a disc limit across does not reach, in
    pieces over THIN_AREA, grouped down the layers by where they are (2 mm
    cells), kept if they last THIN_LAYERS layers. Each place: x, y (laid
    frame), z0, z1 (its first and last layer's middles), t (its least width,
    twice the deepest pixel's distance to the outside), layers, area (its
    biggest piece in a layer, mm2). Thinnest first. In two passes (COARSE,
    then RES round what it found), or with one_pass the whole part at RES."""
    allv = tris.reshape(-1, 3)
    lo, hi = allv.min(0), allv.max(0)
    n = int(math.ceil((hi[2] - lo[2]) / LAYER - 1e-6))
    vz = tris[:, :, 2].ravel()
    nz = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])[:, 2]
    sl = tris[np.abs(nz) > 1e-9][:, :, 2]
    slope = np.stack([sl.min(1), sl.max(1)], 1)

    def frame(res):
        x0, y0 = lo[0] - 1.0, lo[1] - 1.0
        return x0, y0, int(math.ceil((hi[0] - x0 + 1.0) / res)), int(math.ceil((hi[1] - y0 + 1.0) / res))

    def fine(seg, cands):
        """The real test at RES, in one window THIN_MARGIN round each group
        of candidates (their boxes so grown overlap); a piece counts only if
        its middle is in its group's box."""
        boxes = [list(c["box"]) for c in cands]
        merged = True
        while merged:
            merged = False
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    a, b = boxes[i], boxes[j]
                    if a[0] - 2 * THIN_MARGIN <= b[2] and b[0] - 2 * THIN_MARGIN <= a[2] and \
                            a[1] - 2 * THIN_MARGIN <= b[3] and b[1] - 2 * THIN_MARGIN <= a[3]:
                        boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                        del boxes[j]
                        merged = True
                        break
                if merged:
                    break
        got = {}
        for bx0, by0, bx1, by1 in boxes:
            x0, y0 = bx0 - THIN_MARGIN, by0 - THIN_MARGIN
            w = int(math.ceil((bx1 - bx0 + 2 * THIN_MARGIN) / RES))
            h = int(math.ceil((by1 - by0 + 2 * THIN_MARGIN) / RES))
            for f in _thin_pieces(seg, x0, y0, w, h, limit, RES, THIN_AREA, limit - RES):
                if bx0 - 0.5 <= f["x"] <= bx1 + 0.5 and by0 - 0.5 <= f["y"] <= by1 + 0.5:
                    got[(round(f["x"], 1), round(f["y"], 1))] = f
        return list(got.values())

    found, prev = [], []
    for li in range(n):
        z = lo[2] + (li + 0.5) * LAYER
        if li and not ((vz >= z - LAYER) & (vz < z)).any() and \
                not ((slope[:, 0] < z) & (slope[:, 1] > z - LAYER)).any():
            found += [dict(f, z=z) for f in prev]          # the same slice as the layer below
            continue
        seg = _segments(tris, z)
        if one_pass:
            prev = _thin_pieces(seg, *frame(RES), limit, RES, THIN_AREA, limit - RES)
        else:
            cands = _thin_pieces(seg, *frame(COARSE), limit + 2 * COARSE, COARSE, THIN_AREA / 4,
                                 limit + 3 * COARSE)
            prev = fine(seg, cands) if cands else []
        found += [dict(f, z=z) for f in prev]
    cells: dict = {}
    for f in found:
        cells.setdefault((round(f["x"] / 2), round(f["y"] / 2)), []).append(f)
    out = [dict(x=round(g[0]["x"], 1), y=round(g[0]["y"], 1), z0=round(min(f["z"] for f in g), 2),
                z1=round(max(f["z"] for f in g), 2), t=round(min(f["t"] for f in g), 2),
                layers=len({round(f["z"], 3) for f in g}), area=round(max(f["area"] for f in g), 2))
           for g in cells.values()]
    return sorted([f for f in out if f["layers"] >= THIN_LAYERS], key=lambda f: f["t"])


def split_thin(name: str, found: list[dict], entries: list[dict] | None = None):
    """(intended, failing) of thin_walls' places in print file `name`
    (scb-qcpw). A place wholly inside the box of an entry for that file, at
    least the entry's t - 0.05 thick, is intended: it gets the entry as
    f["why"] and does not fail. Thinner than t, or outside every box, fails.
    entries default to params.THIN_ON_PURPOSE."""
    if entries is None:
        import params
        entries = params.THIN_ON_PURPOSE
    intended, failing = [], []
    for f in found:
        hit = None
        for e in entries:
            (x0, x1), (y0, y1), (z0, z1) = e["box"]
            if e["file"] == name and x0 <= f["x"] <= x1 and y0 <= f["y"] <= y1 \
                    and z0 <= f["z0"] and f["z1"] <= z1 and f["t"] >= e["t"] - 0.05:
                hit = e
                break
        if hit:
            intended.append({**f, "why": hit["why"], "intended_t": hit["t"]})
        else:
            failing.append(f)
    return intended, failing


def describe_intended(f: dict) -> str:
    return (f"intended thin: a wall {f['t']:.2f} thick (decided {f['intended_t']:.2f}) at "
            f"({f['x']:.1f}, {f['y']:.1f}), z {f['z0']:.1f} to {f['z1']:.1f}: {f['why']}")


def describe_thin(f: dict) -> str:
    return (f"a wall {f['t']:.2f} thin (under {THIN:g}) at ({f['x']:.1f}, {f['y']:.1f}), z {f['z0']:.1f} to "
            f"{f['z1']:.1f} ({f['layers']} layers), up to {f['area']:.2f} mm2 a layer")


def describe(f: dict) -> str:
    """One finding as a line: what, the layer and its z, where, how much."""
    where = f"at layer {f['layer']} (z {f['z']:.1f}), around ({f['x']:.1f}, {f['y']:.1f})"
    if f["kind"] == "large overhang":
        return (f"a large overhang (Bambu bridges it without a warning; ours fails it over "
                f"{LARGE:.0f} mm2) {where}: {f['area']:.1f} mm2 in one piece standing out past "
                f"the layer below, up to {f['reach']:.1f} from it")
    if f["kind"] == "one-sided ledge":
        return (f"a ledge held on one side only {where}: {f['area']:.1f} mm2, reaching {f['reach']:.1f} "
                f"(ours fails it over {LEDGE:g}; Bambu says nothing)")
    if f["kind"] == "floating region":
        return (f"a floating region (Bambu warns) {where}: {f['area']:.1f} mm2 touching nothing "
                "in the two layers below")
    reach = ("nothing of the layer below within {:.0f} mm".format(PAD) if math.isinf(f["reach"])
             else f"reaching {f['reach']:.1f}")
    how = ("none of its outline within a line of the layer below" if f.get("floating")
           else "from where it meets the layer below")
    if f["kind"] == "floating cantilever":
        return f"a floating cantilever (Bambu warns) {where}: {f['area']:.1f} mm2, {reach} {how}"
    return (f"a cantilever Bambu would support (it does not warn under "
            f"{WARN_CANTILEVER:.0f}) {where}: {f['area']:.1f} mm2, {reach} {how}")


def main(argv: list[str]) -> int:
    """`slicecheck.py FILE.stl ...`: each STL as one object, its findings.
    `slicecheck.py --npz FILE`: the objects model.py saved (o0_s0, o0_s1, o1_s0
    ...: object, solid), their findings as JSON on stdout, a list per object.
    model.py runs that in a few processes at once while it builds on.
    `slicecheck.py --thin FILE.stl ...`: each file's thin walls (thin_walls);
    --thin-one-pass the same at RES all over (slow, for comparison);
    --thin-json FILE.stl: one file's, as JSON, for model.py."""
    import json
    import time
    if argv[:1] in (["--thin"], ["--thin-one-pass"]):
        for path in argv[1:]:
            t = time.time()
            name = path.split("/")[-1]
            ok, fs = split_thin(name, thin_walls(stl_triangles(path), one_pass=argv[0] == "--thin-one-pass"))
            print(f"{'THIN' if fs else 'ok  '} {name}  ({time.time() - t:.1f} s)")
            for f in ok:
                print("     " + describe_intended(f))
            for f in fs:
                print("     " + describe_thin(f))
        return 0
    if argv[:1] == ["--thin-json"]:
        print(json.dumps(thin_walls(stl_triangles(argv[1])), default=float))
        return 0
    if argv[:1] == ["--npz"]:
        with np.load(argv[1]) as z:
            keys = sorted(z.files, key=lambda k: tuple(int(x[1:]) for x in k.split("_")))
            objs: dict[int, list] = {}
            for k in keys:
                objs.setdefault(int(k.split("_")[0][1:]), []).append(z[k])
        out = [check_object(objs[i]) for i in sorted(objs)]
        print(json.dumps(out, default=float))
        return 0
    for path in argv:
        t = time.time()
        fs = check_object([stl_triangles(path)])
        print(f"{'BAD' if fs else 'ok '} {path.split('/')[-1]}  ({time.time() - t:.1f} s)")
        for f in fs:
            print("     " + describe(f))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
