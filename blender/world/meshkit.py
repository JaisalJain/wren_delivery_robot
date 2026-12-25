"""Small geometry kit for architecture: strips, mitred mouldings, slabs and panels with holes.

Everything carries two sets of texture coordinates from the start:
  UVMap     metres on the real surface, the convention of blender/props/materials_hard
  Lightmap  one place per surface in a shared square picture, for baked light. Each flat or unrolled surface is a
            `Chart` in metres, so light is stored at the same fineness everywhere and no surface is cut up needlessly.
"""
import math
import random
import zlib

import bpy
import numpy as np


class Chart:
    """A rectangle of real surface, w x h metres, that needs its own room in the light map."""
    __slots__ = ("w", "h", "x", "y", "turned", "density")

    def __init__(self, w, h, density=1.0):
        self.w, self.h, self.density = max(w, 1e-4), max(h, 1e-4), density
        self.x = self.y = 0.0
        self.turned = False


class Builder:
    """Collects surfaces for one object with one material."""

    def __init__(self, name, material):
        self.name, self.material = name, material
        self.v, self.f, self.uv, self.lm, self.sm = [], [], [], [], []
        self.rng = random.Random(zlib.crc32(name.encode()))

    def grid(self, pts, uv, chart, lm, smooth=True):
        """pts, uv, lm: arrays [rows][columns]. Faces look towards (column direction) x (row direction)."""
        pts, uv, lm = np.asarray(pts, float), np.asarray(uv, float), np.asarray(lm, float)
        r, c = pts.shape[:2]
        base = len(self.v)
        self.v += pts.reshape(-1, 3).tolist()
        uv, lm = uv.reshape(-1, 2), lm.reshape(-1, 2)
        for i in range(r - 1):
            for j in range(c - 1):
                q = (i * c + j, i * c + j + 1, (i + 1) * c + j + 1, (i + 1) * c + j)
                self.f.append([base + k for k in q])
                self.uv += [uv[k] for k in q]
                self.lm += [(chart, lm[k][0], lm[k][1]) for k in q]
                self.sm.append(smooth)

    def quad(self, a, b, c, d, uv, chart=None, lm=None):
        """One flat face, corners anticlockwise as seen from the front."""
        if chart is None:
            w, h = math.dist(a, b), math.dist(b, c)
            chart, lm = Chart(w, h), [(0, 0), (w, 0), (w, h), (0, h)]
        base = len(self.v)
        self.v += [tuple(map(float, p)) for p in (a, b, c, d)]
        self.f.append([base, base + 1, base + 2, base + 3])
        self.uv += [np.asarray(p, float) for p in uv]
        self.lm += [(chart, *p) for p in lm]
        self.sm.append(False)

    def box(self, lo, hi, grain=2, faces="xXyYzZ", bevel=0.0, density=1.0):
        """Axis-aligned box, small letters for the low sides and capitals for the high ones, with optional chamfers.
        V runs along the grain axis."""
        lo, hi = np.asarray(lo, float), np.asarray(hi, float)
        off = self.rng.uniform(0, 9), self.rng.uniform(0, 9)

        def uv(p, a, b):
            return (p[a] + off[0], p[b] + off[1])
        for ax in range(3):
            a, b = [k for k in range(3) if k != ax]
            if a == grain:
                a, b = b, a
            for side in (0, 1):
                if "xXyYzZ"[2 * ax + side] not in faces:
                    continue
                span = [(lo[a] + bevel, hi[a] - bevel), (lo[b] + bevel, hi[b] - bevel)]
                P = np.zeros((4, 3))
                P[:, a], P[:, b], P[:, ax] = [span[0][i] for i in (0, 1, 1, 0)], [span[1][j] for j in (0, 0, 1, 1)], (lo, hi)[side][ax]
                if np.cross(P[1] - P[0], P[3] - P[0])[ax] * (side - .5) < 0:
                    P = P[[0, 3, 2, 1]]
                self.quad(*P, [uv(p, a, b) for p in P], Chart(span[0][1] - span[0][0], span[1][1] - span[1][0], density),
                          [(p[a] - span[0][0], p[b] - span[1][0]) for p in P])
        if not bevel:
            return
        mid, ch = (lo + hi) / 2, Chart(float((hi - lo).max()), 2 * bevel, density)
        for ax in range(3):
            b, c = [k for k in range(3) if k != ax]
            for sb in (0, 1):
                for sc in (0, 1):
                    if "xXyYzZ"[2 * b + sb] not in faces or "xXyYzZ"[2 * c + sc] not in faces:
                        continue
                    B, C = (lo, hi)[sb][b], (lo, hi)[sc][c]
                    ib, ic = B + bevel * (1 - 2 * sb), C + bevel * (1 - 2 * sc)
                    P = np.zeros((4, 3))
                    P[:, ax] = [lo[ax] + bevel, hi[ax] - bevel, hi[ax] - bevel, lo[ax] + bevel]
                    P[:, b], P[:, c] = [B, B, ib, ib], [ic, ic, C, C]
                    if np.cross(P[1] - P[0], P[3] - P[0]) @ (P.mean(0) - mid) < 0:
                        P = P[[0, 3, 2, 1]]
                    self.quad(*P, [(p[b] + p[c] + off[0], p[ax] + off[1]) if ax == grain else uv(p, b if b != grain else c, grain) for p in P],
                              ch, [(p[ax] - lo[ax], bevel * (abs(p[b] - B) > 1e-9)) for p in P])

    def make(self, collection, atlas=None, sharp=32.0):
        """Turns what was collected into an object. Its light map is laid out later, by the atlas."""
        if not self.f:
            return None
        me = bpy.data.meshes.new(self.name)
        me.from_pydata(self.v, [], self.f)
        me.polygons.foreach_set("use_smooth", self.sm)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.asarray(self.uv, "f4").ravel())
        me.update()
        ob = bpy.data.objects.new(self.name, me)
        collection.objects.link(ob)
        if self.material is not None:
            me.materials.append(self.material)
        me.set_sharp_from_angle(angle=math.radians(sharp))
        if atlas is not None:
            atlas.items.append((ob, self.lm))
        return ob


class Atlas:
    """Places the charts of many objects in one square light map. Every chart has whole blocks of 4 x 4 pixels to itself,
    with a margin of at least two, because the light map is compressed in such blocks."""

    def __init__(self, name, size=4096):
        self.name, self.size, self.items = name, size, []

    def pack(self, finest=400.0):
        """Finds the finest texel size that fits and writes the Lightmap layer. Returns texels per metre."""
        charts = list({id(c): c for _, lm in self.items for c, _, _ in lm}.values())
        if not charts:
            return 0.0
        lo, hi = 5.0, finest
        if self._fits(charts, hi):
            lo = hi
        else:
            for _ in range(18):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if self._fits(charts, mid) else (lo, mid)
            self._fits(charts, lo)
        for ob, lm in self.items:
            out = np.empty((len(lm), 2), "f4")
            for i, (c, a, b) in enumerate(lm):
                if c.turned:
                    a, b = b, a
                out[i] = (c.x + 0.5 + a * lo * c.density) / self.size, (c.y + 0.5 + b * lo * c.density) / self.size
            uv = ob.data.uv_layers
            (uv.get("Lightmap") or uv.new(name="Lightmap")).data.foreach_set("uv", out.ravel())
            uv["UVMap"].active = uv["UVMap"].active_render = True
        return lo

    def _fits(self, charts, k):
        size, dims = self.size, []
        for c in charts:
            w, h = ((math.ceil(v * k * c.density) + 5 + 3) // 4 * 4 for v in (c.w, c.h))
            c.turned = h > w
            dims.append((max(w, h), min(w, h), c))
        dims.sort(key=lambda t: (-t[1], -t[0]))
        y, shelves = 0, []                              # a shelf: y, height, next free x
        for w, h, c in dims:
            if w > size:
                return False
            for s in shelves:
                if h <= s[1] and s[2] + w <= size:
                    c.x, c.y = s[2] + 2, s[0] + 2
                    s[2] += w
                    break
            else:
                if y + h > size:
                    return False
                shelves.append([y, h, w])
                c.x, c.y = 2, y + 2
                y += h
        return True


# ---------------------------------------------------------------- mouldings
def cross2(a, b):
    return a[0] * b[1] - a[1] * b[0]


def sweep(b, path, profile, closed=False, wood=True, max_len=2.4):
    """Runs a (d, z) profile along a floor-plan path. The room is on the right of the direction of travel.
    Corners are mitred. wood: V follows the length and every piece comes from another board; otherwise U does."""
    P = [np.asarray(p, float) for p in path]
    n = len(P)
    segs = [(i, (i + 1) % n) for i in range(n if closed else n - 1)]
    T = [(P[j] - P[i]) / np.linalg.norm(P[j] - P[i]) for i, j in segs]
    prof = np.asarray(profile, float)
    girth = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(prof, axis=0).T))])
    along = 0.0
    for k, (i, j) in enumerate(segs):
        t, L = T[k], float(np.linalg.norm(P[j] - P[i]))
        r = np.array([t[1], -t[0]])
        before = T[k - 1] if closed or k > 0 else None
        after = T[(k + 1) % len(segs)] if closed or k < len(segs) - 1 else None
        # How far the mitre moves the end of the moulding, per metre it stands off the wall
        m0 = 0.0 if before is None else -cross2(before, t) / (1 + before @ t)
        m1 = 0.0 if after is None else cross2(t, after) / (1 + t @ after)
        cuts = max(1, math.ceil(L / max_len))
        s = np.linspace(0, L, cuts + 1)
        for q in range(cuts):
            xa = s[q] + (m0 if q == 0 else 0.0) * prof[:, 0]
            xb = s[q + 1] + (m1 if q == cuts - 1 else 0.0) * prof[:, 0]
            pts = np.stack([np.column_stack([P[i] + x[:, None] * t + prof[:, :1] * r, prof[:, 1]]) for x in (xa, xb)], 1)
            if wood:
                du, dv = b.rng.uniform(0, 9), b.rng.uniform(0, 9)
                uv = np.stack([np.column_stack([girth + du, x + dv]) for x in (xa, xb)], 1)
            else:
                uv = np.stack([np.column_stack([along + x, prof[0, 1] + girth]) for x in (xa, xb)], 1)
            lo = min(xa.min(), xb.min())
            lm = np.stack([np.column_stack([x - lo, girth]) for x in (xa, xb)], 1)
            b.grid(pts, uv, Chart(max(xa.max(), xb.max()) - lo, girth[-1]), lm)
        along += L


def extrude(b, plan, z0, z1):
    """Stands a floor-plan outline up between two heights: corner posts. The room is on the right of the path."""
    p = np.asarray(plan, float)
    g = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    du, dv = b.rng.uniform(0, 9), b.rng.uniform(0, 9)
    b.grid([[(x, y, h) for x, y in p] for h in (z0, z1)], [[(u + du, h + dv) for u in g] for h in (z0, z1)],
           Chart(g[-1], z1 - z0), [[(u, h - z0) for u in g] for h in (z0, z1)])


def rects(x0, x1, y0, y1, holes):
    """Splits a rectangle into easy pieces that leave the holes (x0, x1, y0, y1) open."""
    ys = sorted({y0, y1, *(min(max(v, y0), y1) for h in holes for v in h[2:])})
    out = {}
    for a, c in zip(ys, ys[1:]):
        if c - a < 1e-6:
            continue
        mid, spans, x = (a + c) / 2, [], x0
        for h in sorted(h for h in holes if h[2] < mid < h[3] and h[1] > x0 and h[0] < x1):
            if h[0] > x + 1e-6:
                spans.append((x, h[0]))
            x = max(x, h[1])
        if x < x1 - 1e-6:
            spans.append((x, x1))
        for s in spans:
            if s in out and abs(out[s][-1][1] - a) < 1e-9:
                out[s][-1][1] = c
            else:
                out.setdefault(s, []).append([a, c])
    return [(s[0], s[1], a, c) for s, v in out.items() for a, c in v]


def ring(cx, cy, half, radius, n=32):
    """Fills the space between a square opening and a round one: lists of four 2D points, anticlockwise."""
    def edge(t):
        m = max(abs(math.cos(t)), abs(math.sin(t)))
        return cx + half * math.cos(t) / m, cy + half * math.sin(t) / m
    out = []
    for k in range(n):
        a, c = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
        out.append([(cx + radius * math.cos(a), cy + radius * math.sin(a)), edge(a), edge(c),
                    (cx + radius * math.cos(c), cy + radius * math.sin(c))])
    return out
