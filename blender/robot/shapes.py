"""Geometry helpers for Wren.

Every visible part is a panel cut from an exact surface. A panel has a face, a rolled edge and a wall, so gaps between
panels are real and every edge catches light. Normals come from the surface itself, never from the triangles, which keeps
reflections in the lacquer smooth. Lengths are metres.
"""
import math

import bpy
import numpy as np
from mathutils import Vector
from mathutils.geometry import delaunay_2d_cdt


def unit(a):
    a = np.asarray(a, float)
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)


def smooth(t):
    """0 to 1 with no jump in slope or curvature."""
    t = np.clip(t, 0, 1)
    return t * t * t * (t * (6 * t - 15) + 10)


def knots(x, xs, ys):
    """Curvature-continuous interpolation through (xs, ys), flat at every knot."""
    x = np.asarray(x, float)
    out = np.full(x.shape, float(ys[0]))
    for i in range(len(xs) - 1):
        out = out + (ys[i + 1] - ys[i]) * smooth((x - xs[i]) / (xs[i + 1] - xs[i]))
    return out


# ------------------------------------------------------------------ collecting triangles

ALIAS = {}          # short names used while modelling -> materials in the file
UNIT = {}           # metres covered by one unit of texture, across and along, where it is not one metre


class Geo:
    """Collects vertices, normals, texture coordinates and faces, then becomes one Blender object."""

    def __init__(self):
        self.v, self.n, self.uv, self.f, self.m, self.count = [], [], [], [], [], 0

    def add(self, v, n, uv, faces, mat):
        v, n, uv = np.asarray(v, float), unit(n), np.asarray(uv, float)
        if not len(faces):
            return self
        # Turn faces so that they agree with the normals.
        votes = 0.0
        for f in faces[::max(1, len(faces) // 24)]:
            p = v[list(f)]
            c = np.cross(p[2] - p[0], p[3] - p[1]) if len(f) == 4 else np.cross(p[1] - p[0], p[2] - p[0])
            votes += float(np.dot(c, n[list(f)].mean(0))) / (np.linalg.norm(c) + 1e-15)
        if votes < 0:
            faces = [tuple(reversed(f)) for f in faces]
        self.v.append(v); self.n.append(n); self.uv.append(uv)
        self.f += [(tuple(i + self.count for i in f)) for f in faces]
        self.m += [mat] * len(faces)
        self.count += len(v)
        return self

    def merge(self, other, mirror_y=False, offset=(0, 0, 0), matrix=None):
        if not other.count:
            return self
        v, n, uv = np.vstack(other.v), np.vstack(other.n), np.vstack(other.uv)
        f = other.f
        if matrix is not None:
            v, n = v @ np.asarray(matrix).T, n @ np.asarray(matrix).T
        if mirror_y:
            v, n = v * [1, -1, 1], n * [1, -1, 1]
            f = [tuple(reversed(q)) for q in f]
        self.v.append(v + np.asarray(offset)); self.n.append(n); self.uv.append(uv)
        self.f += [tuple(i + self.count for i in q) for q in f]
        self.m += list(other.m)
        self.count += len(v)
        return self

    def take(self, mat):
        """Removes the faces of one material and returns them as their own Geo."""
        out = Geo()
        out.v, out.n, out.uv, out.count = list(self.v), list(self.n), list(self.uv), self.count
        out.f = [f for f, m in zip(self.f, self.m) if m == mat]
        out.m = [mat] * len(out.f)
        self.f, self.m = [f for f, m in zip(self.f, self.m) if m != mat], [m for m in self.m if m != mat]
        return out.tidy() if out.f else Geo()

    def tidy(self):
        """Drops points that no face uses."""
        used = np.unique(np.concatenate([np.array(f) for f in self.f]))
        to = np.full(self.count, -1); to[used] = np.arange(len(used))
        self.v, self.n, self.uv = [np.vstack(self.v)[used]], [np.vstack(self.n)[used]], [np.vstack(self.uv)[used]]
        self.f = [tuple(int(to[i]) for i in f) for f in self.f]
        self.count = len(used)
        return self

    def triangles(self):
        return sum(len(f) - 2 for f in self.f)

    def points(self):
        return np.vstack(self.v)

    def to_object(self, name, collection=None, origin=(0, 0, 0)):
        mats = list(dict.fromkeys(self.m))
        mesh = bpy.data.meshes.new(name)
        v = np.vstack(self.v) - np.asarray(origin)
        mesh.from_pydata(v.tolist(), [], self.f)
        for m in mats:
            mesh.materials.append(bpy.data.materials[ALIAS.get(m, m)])
        mesh.polygons.foreach_set("material_index", [mats.index(m) for m in self.m])
        mesh.polygons.foreach_set("use_smooth", [True] * len(self.f))
        layer = mesh.uv_layers.new(name="UVMap")
        idx = np.empty(len(mesh.loops), "i4")
        mesh.loops.foreach_get("vertex_index", idx)
        uv = np.vstack(self.uv)[idx]
        per_loop = np.repeat([UNIT.get(m, (1.0, 1.0)) for m in self.m], [len(f) for f in self.f], axis=0)
        layer.data.foreach_set("uv", (uv / per_loop).astype("f4").ravel())
        mesh.update()
        mesh.normals_split_custom_set_from_vertices(np.vstack(self.n).tolist())
        ob = bpy.data.objects.new(name, mesh)
        ob.location = origin
        (collection or bpy.context.scene.collection).objects.link(ob)
        return ob


# ------------------------------------------------------------------ outlines in two dimensions

class Loop:
    """Closed outline with rounded corners. pts(inset) always gives the same number of points, so two insets can be joined."""

    def __init__(self, corners, radii, step=0.012, arc=8):
        p = np.asarray(corners, float)
        r = np.full(len(p), float(radii)) if np.isscalar(radii) else np.asarray(radii, float)
        area = 0.5 * np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1])
        if area < 0:
            p, r = p[::-1], r[::-1]
        self.p, self.r, self.arc = p, np.maximum(r, 1e-4), arc
        t0, t1 = self._tangents(0)
        self.fill = [max(0, int(np.linalg.norm(t0[(i + 1) % len(p)] - t1[i]) / step)) for i in range(len(p))]

    def _corners(self, inset):
        p = self.p
        d = unit(np.roll(p, -1, 0) - p)                      # direction of edge i, from corner i to i+1
        nrm = np.stack([-d[:, 1], d[:, 0]], 1)               # points inwards for a counter-clockwise outline
        q, conv = np.empty_like(p), np.empty(len(p))
        for i in range(len(p)):
            a, b = d[i - 1], d[i]
            cr = a[0] * b[1] - a[1] * b[0]
            conv[i] = cr
            if abs(cr) < 1e-6:
                q[i] = p[i] + nrm[i] * inset
                continue
            pa, pb = p[i] + nrm[i - 1] * inset, p[i] + nrm[i] * inset      # where the two moved edges meet
            q[i] = pa + a * (((pb - pa)[0] * b[1] - (pb - pa)[1] * b[0]) / cr)
        return q, d, np.maximum(self.r - np.sign(conv) * inset, 5e-5), conv

    def _tangents(self, inset):
        q, d, r, conv = self._corners(inset)
        t0, t1 = np.empty_like(q), np.empty_like(q)
        for i in range(len(q)):
            k = r[i] * math.tan(math.atan2(abs(conv[i]), float(np.dot(d[i - 1], d[i]))) / 2)
            t0[i], t1[i] = q[i] - d[i - 1] * k, q[i] + d[i] * k
        return t0, t1

    def pts(self, inset=0.0):
        q, d, r, conv = self._corners(inset)
        t0, t1 = self._tangents(inset)
        out, n = [], len(q)
        for i in range(n):
            a, b = d[i - 1], d[i]
            na = np.array([-a[1], a[0]]) * (np.sign(conv[i]) or 1)
            c = t0[i] + na * r[i]
            ang = math.atan2(abs(conv[i]), float(np.dot(a, b)))
            for k in range(self.arc + 1):
                w = ang * k / self.arc
                out.append(c - na * r[i] * math.cos(w) + a * r[i] * math.sin(w))
            j = (i + 1) % n
            for k in range(1, self.fill[i] + 1):
                out.append(t1[i] + (t0[j] - t1[i]) * k / (self.fill[i] + 1))
        return np.array(out)


def rect(x0, x1, y0, y1, r, **kw):
    return Loop([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], r, **kw)


class Circle:
    def __init__(self, x, y, r, n=32):
        self.x, self.y, self.r, self.n = x, y, r, n

    def pts(self, inset=0.0):
        a = np.linspace(0, 2 * math.pi, self.n, endpoint=False)
        return np.stack([self.x + (self.r - inset) * np.cos(a), self.y + (self.r - inset) * np.sin(a)], 1)


def inside(p, poly):
    """Which points lie inside a closed outline."""
    x, y = p[:, 0][:, None], p[:, 1][:, None]
    x0, y0 = poly[:, 0][None], poly[:, 1][None]
    x1, y1 = np.roll(poly[:, 0], -1)[None], np.roll(poly[:, 1], -1)[None]
    dy = np.where(y1 == y0, 1e-30, y1 - y0)
    return (((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / dy + x0)).sum(1) % 2 == 1


def round_path(pts, radii, arc=5, step=None):
    """Open path with rounded corners in any number of dimensions. Gives points and exact tangents."""
    p = np.asarray(pts, float)
    r = np.full(len(p), float(radii)) if np.isscalar(radii) else np.asarray(radii, float)
    P, T = [p[0]], [unit(p[1] - p[0])]
    for i in range(1, len(p) - 1):
        a, b = unit(p[i] - p[i - 1]), unit(p[i + 1] - p[i])
        ang = math.acos(float(np.clip(np.dot(a, b), -1, 1)))
        if ang < 1e-4:
            P.append(p[i]); T.append(b)
            continue
        k = min(r[i] * math.tan(ang / 2), 0.49 * np.linalg.norm(p[i] - p[i - 1]), 0.49 * np.linalg.norm(p[i + 1] - p[i]))
        rad = k / math.tan(ang / 2)
        m = unit(b - a * np.dot(a, b))
        start = p[i] - a * k
        for j in range(arc + 1):
            w = ang * j / arc
            P.append(start + a * rad * math.sin(w) + m * rad * (1 - math.cos(w)))
            T.append(a * math.cos(w) + m * math.sin(w))
    P.append(p[-1]); T.append(unit(p[-1] - p[-2]))
    if step:
        Q, U = [P[0]], [T[0]]
        for i in range(1, len(P)):
            n = max(1, int(np.linalg.norm(P[i] - P[i - 1]) / step))
            for j in range(1, n + 1):
                Q.append(P[i - 1] + (P[i] - P[i - 1]) * j / n)
                U.append(unit(T[i - 1] + (T[i] - T[i - 1]) * j / n))
        P, T = Q, U
    return np.array(P), np.array(T)


# ------------------------------------------------------------------ surfaces

class Plane:
    """Flat surface. Its normal is ex x ey."""

    def __init__(self, origin, ex, ey):
        self.o, self.ex, self.ey = np.asarray(origin, float), unit(ex), unit(ey)
        self.nrm = np.cross(self.ex, self.ey)

    def __call__(self, q, d=0.0):
        q = np.atleast_2d(q)
        n = np.repeat(self.nrm[None], len(q), 0)
        return self.o + q[:, :1] * self.ex + q[:, 1:2] * self.ey + n * d, n


class Wrap:
    """A path in plan carried up along z: u runs along the path, v is the height. Normals point to the path's right."""

    def __init__(self, path):
        self.p = np.asarray(path, float)
        self.s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(self.p, axis=0), axis=1))])
        self.length = self.s[-1]

    def at(self, u):
        return np.stack([np.interp(u, self.s, self.p[:, k]) for k in range(2)], 1)

    def __call__(self, q, d=0.0):
        q = np.atleast_2d(q)
        e = 1.5e-3
        t = unit(self.at(np.clip(q[:, 0] + e, 0, self.length)) - self.at(np.clip(q[:, 0] - e, 0, self.length)))
        n = np.stack([t[:, 1], -t[:, 0], np.zeros(len(q))], 1)
        return np.column_stack([self.at(q[:, 0]), q[:, 1]]) + n * d, n


# ------------------------------------------------------------------ building blocks

def _ring_faces(a, b, n):
    return [(a + i, a + (i + 1) % n, b + (i + 1) % n, b + i) for i in range(n)]


def _strip_faces(rows, k):
    return [(i * k + j, i * k + j + 1, (i + 1) * k + j + 1, (i + 1) * k + j) for i in range(rows - 1) for j in range(k - 1)]


def fill(loop, holes, grid):
    """Triangles for the area inside `loop` and outside every one of `holes`, with an even net of points between."""
    scale = np.ones(2) if grid is None else 1 / np.broadcast_to(np.asarray(grid, float), 2)
    loop, holes = loop * scale, [h * scale for h in holes]          # the net becomes square
    rings = [loop] + list(holes)
    pts = np.vstack(rings)
    edges, k = [], 0
    for r in rings:
        edges += [(k + i, k + (i + 1) % len(r)) for i in range(len(r))]
        k += len(r)
    if grid is not None:
        gx = gy = 1.0
        lo, hi = loop.min(0), loop.max(0)
        nx, ny = max(1, round((hi[0] - lo[0]) / gx)), max(1, round((hi[1] - lo[1]) / gy))
        X, Y = np.meshgrid(np.linspace(lo[0], hi[0], nx + 1)[1:-1], np.linspace(lo[1], hi[1], ny + 1)[1:-1], indexing="ij")
        g = np.stack([X.ravel(), Y.ravel()], 1)
        if len(g):
            keep = inside(g, loop)
            for h in holes:
                keep &= ~inside(g, h)
            g = g[keep]
        if len(g):
            near = np.min(np.hypot((g[:, None, 0] - pts[None, :, 0]) / gx, (g[:, None, 1] - pts[None, :, 1]) / gy), 1)
            pts = np.vstack([pts, g[near > 0.45]])
    vo, _, fo, *_ = delaunay_2d_cdt([Vector(p) for p in pts.tolist()], edges, [], 0, 1e-9)
    v = np.array([(p.x, p.y) for p in vo])
    c = np.array([v[list(f)].mean(0) for f in fo])
    keep = inside(c, loop)
    for h in holes:
        keep &= ~inside(c, h)
    return v / scale, [tuple(f) for f, k in zip(fo, keep) if k]


def _sheet(geo, surf, lp, sg, rows, lift, uv, mat, along=False):
    """Joins copies of one outline: each row is (inset, height, angle), angle 0 facing out of the surface, 90 degrees sideways."""
    V, N, UV = [], [], []
    for inset, d, t in rows:
        a = lp.pts(sg * inset)
        p, n = surf(a, lift + d)
        b, _ = surf(lp.pts(sg * inset + 2e-4), lift + d)
        c, _ = surf(lp.pts(sg * inset - 2e-4), lift + d)
        V.append(p); N.append(n * math.cos(t) + unit(c - b) * sg * math.sin(t)); UV.append(uv(a) + np.array([0, d]))
    k, faces = len(V[0]), []
    if along:                                              # V follows the outline: close the ring with a second first point
        a = lp.pts(0)
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.vstack([a, a[:1]]), axis=0), axis=1))])
        V, N = [np.vstack([v, v[:1]]) for v in V], [np.vstack([n, n[:1]]) for n in N]
        UV = [np.column_stack([np.full(k + 1, r[0] + r[1]), run]) for r in rows]
        return geo.add(np.vstack(V), np.vstack(N), np.vstack(UV), _strip_faces(len(V), k + 1), mat)
    for i in range(len(V) - 1):
        faces += _ring_faces(i * k, (i + 1) * k, k)
    geo.add(np.vstack(V), np.vstack(N), np.vstack(UV), faces, mat)


def panel(geo, surf, loop, holes=(), fillet=0.0015, depth=0.006, grid=0.02, mat="ivory", seg=3, uv=None, back=False,
          back_fillet=0.0, lift=0.0, edge_mat=None):
    """A sheet lying on `surf`, with rounded front edges and walls that go `depth` into the body.

    back=True closes it into a solid slab. lift raises it above the surface. uv turns surface coordinates into texture ones.
    """
    uv = uv or (lambda q: q)
    edge_mat = edge_mat or mat
    q, faces = fill(loop.pts(fillet), [h.pts(-fillet) for h in holes], grid)
    pos, nrm = surf(q, lift)
    geo.add(pos, nrm, uv(q), faces, mat)
    rows = [(fillet * (1 - math.sin(t)), -fillet * (1 - math.cos(t)), t) for t in np.linspace(0, math.pi / 2, seg + 1)]
    if back_fillet:
        rows += [(back_fillet * (1 - math.cos(t)), -depth + back_fillet * (1 - math.sin(t)), math.pi / 2 + t)
                 for t in np.linspace(0, math.pi / 2, seg + 1)]
    else:
        rows += [(0.0, -depth, math.pi / 2)]
    for lp, sg in [(loop, 1.0)] + [(h, -1.0) for h in holes]:
        _sheet(geo, surf, lp, sg, rows, lift, uv, edge_mat)
    if back:
        q, faces = fill(loop.pts(back_fillet), [h.pts(-back_fillet) for h in holes], None if grid is None else np.multiply(grid, 1.5))
        pos, nrm = surf(q, lift - depth)
        geo.add(pos, -nrm, uv(q), faces, edge_mat)
    return geo


def swap(q):
    """Texture coordinates with the grain (V) along the first surface coordinate."""
    return q[:, ::-1]


def inlay(geo, surf, loop, a, b, height=0.0, mat="metal_brass", seg=2, depth=0.003):
    """Thin strip that follows an outline between insets a and b, its top `height` above the surface."""
    r = min(0.3 * abs(b - a), 0.0006)
    q90 = math.pi / 2
    rows = [(a, height - depth, q90)]
    rows += [(a + r * (1 - math.sin(t)), height - r * (1 - math.cos(t)), t) for t in np.linspace(q90, 0, seg + 1)]
    rows += [(b - r * (1 - math.sin(t)), height - r * (1 - math.cos(t)), -t) for t in np.linspace(0, q90, seg + 1)]
    rows += [(b, height - depth, -q90)]
    _sheet(geo, surf, loop, 1.0, rows, 0.0, lambda q: q, mat, along=True)
    return geo


def tunnel(geo, loop, inset, y0, y1, mat, rows=2):
    """Inside of a hole that runs along y; the outline is given in x and z."""
    q = loop.pts(inset)
    t = unit(np.roll(q, -1, 0) - np.roll(q, 1, 0))
    q, t = np.vstack([q, q[:1]]), np.vstack([t, t[:1]])
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
    V, N, UV = [], [], []
    for y in np.linspace(y0, y1, rows):
        V.append(np.column_stack([q[:, 0], np.full(len(q), y), q[:, 1]]))
        N.append(np.column_stack([-t[:, 1], np.zeros(len(q)), t[:, 0]]))
        UV.append(np.column_stack([np.full(len(q), y), s]))
    return geo.add(np.vstack(V), np.vstack(N), np.vstack(UV), _strip_faces(rows, len(q)), mat)


def lathe(geo, pts, radii, mat, n=64, arc=4, centre=(0, 0, 0), axis="z", wave=None):
    """Turned part. pts are (radius, height) from bottom to top along the outside. wave(angle, r, z) adds to the radius,
    for knurls and flutes."""
    P, T = round_path(pts, radii, arc)
    ang = np.linspace(0, 2 * math.pi, n + 1)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    rad = np.stack([np.cos(ang), np.sin(ang)], 1)
    tan = np.stack([-np.sin(ang), np.cos(ang)], 1)
    V, N, UV = [], [], []
    for (r, z), (tr, tz), si in zip(P, T, s):
        rr, dr = np.full(n + 1, max(r, 1e-6)), np.zeros(n + 1)
        if wave:
            rr = rr + wave(ang, r, z)
            dr = (wave(ang + 1e-3, r, z) - wave(ang - 1e-3, r, z)) / 2e-3 / max(r, 1e-6)
        V.append(np.column_stack([rad * rr[:, None], np.full(n + 1, z)]))
        N.append(np.column_stack([unit(rad - tan * dr[:, None]) * tz, np.full(n + 1, -tr)]))
        UV.append(np.column_stack([np.full(n + 1, si), ang * max(r, 0.01)]))
    V, N = np.vstack(V), np.vstack(N)
    if axis == "y":
        V, N = V[:, [1, 2, 0]], N[:, [1, 2, 0]]
    elif axis == "x":
        V, N = V[:, [2, 0, 1]], N[:, [2, 0, 1]]
    return geo.add(V + np.asarray(centre), N, np.vstack(UV), _strip_faces(len(P), n + 1), mat)


def tube(geo, path, radius, mat, n=10, closed=False, caps=True):
    p = np.asarray(path, float)
    t = unit(np.roll(p, -1, 0) - np.roll(p, 1, 0)) if closed else unit(np.gradient(p, axis=0))
    a = unit(np.cross(t[0], [0, 0, 1.0] if abs(t[0][2]) < 0.9 else [1.0, 0, 0]))
    ang = np.linspace(0, 2 * math.pi, n + 1)
    V, N, UV, s = [], [], [], 0.0
    idx = list(range(len(p))) + ([0] if closed else [])
    for c, i in enumerate(idx):
        a = unit(a - t[i] * np.dot(a, t[i]))
        b = np.cross(t[i], a)
        s += np.linalg.norm(p[i] - p[idx[c - 1]]) if c else 0
        d = np.cos(ang)[:, None] * a + np.sin(ang)[:, None] * b
        V.append(p[i] + d * radius); N.append(d); UV.append(np.column_stack([ang * radius, np.full(n + 1, s)]))
    geo.add(np.vstack(V), np.vstack(N), np.vstack(UV), _strip_faces(len(V), n + 1), mat)
    if caps and not closed:
        for i, sg in ((0, -1), (-1, 1)):
            ring = V[i][:-1]
            v = np.vstack([ring, (p[i] + t[i] * sg * radius * 0.45)[None]])
            nn = np.vstack([unit(N[i][:-1] + t[i] * sg * 0.8), (t[i] * sg)[None]])
            geo.add(v, nn, np.zeros((len(v), 2)), [(j, (j + 1) % n, n) for j in range(n)], mat)
    return geo


def loft(geo, path, radii, plan, mat, arc=4, step=None):
    """Carries a profile around a plan outline. path holds (half length, half width, height); plan(L, W, z) gives the ring."""
    P, T = round_path(path, radii, arc, step)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    V, N, UV = [], [], []
    for p, t, si in zip(P, T, s):
        ring = plan(*p)
        along = np.roll(ring, -1, 0) - np.roll(ring, 1, 0)
        n = unit(np.cross(along, plan(*(p + t * 2e-4)) - plan(*(p - t * 2e-4))))
        ring, n = np.vstack([ring, ring[:1]]), np.vstack([n, n[:1]])
        d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(ring, axis=0), axis=1))])
        V.append(ring); N.append(n); UV.append(np.column_stack([np.full(len(d), si), d]))
    # The profile may be listed from either end, so make sure its widest ring faces outwards.
    k = int(np.argmax(P[:, 1]))
    if float((N[k][:, :2] * unit(V[k][:, :2])).sum()) < 0:
        N = [-n for n in N]
    return geo.add(np.vstack(V), np.vstack(N), np.vstack(UV), _strip_faces(len(V), len(V[0])), mat)


def text(geo, surf, words, size, at, mat, font=None, raised=0.0004, align="CENTER", spacing=1.0, resolution=4):
    """Raised lettering that follows a surface. `at` is in the surface's own coordinates."""
    cu = bpy.data.curves.new("words", "FONT")
    cu.body, cu.size, cu.align_x, cu.align_y, cu.space_character = words, size, align, "CENTER", spacing
    cu.resolution_u, cu.extrude = resolution, raised / 2
    if font:
        cu.font = bpy.data.fonts.load(font, check_existing=True)
    ob = bpy.data.objects.new("words", cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    v = np.array([x.co[:] for x in me.vertices])
    p0, n0 = surf(v[:, :2] + at, 0.0)
    ex = unit(surf(v[:, :2] + at + [1e-4, 0], 0.0)[0] - p0)
    ey = np.cross(n0, ex)
    pos = p0 + n0 * (v[:, 2:3] + raised / 2)
    V, N, F = [], [], []
    for poly in me.polygons:
        i, nn = list(poly.vertices), poly.normal
        if nn[2] < -0.5:
            continue                                        # the side that lies on the body
        F.append(tuple(range(len(V), len(V) + len(i))))
        V += pos[i].tolist()
        N += (ex[i] * nn[0] + ey[i] * nn[1] + n0[i] * nn[2]).tolist()
    bpy.data.objects.remove(ob); bpy.data.curves.remove(cu)
    c = geo.count
    geo.v.append(np.array(V)); geo.n.append(unit(np.array(N))); geo.uv.append(np.zeros((len(V), 2)))
    geo.f += [tuple(i + c for i in f) for f in F]; geo.m += [mat] * len(F); geo.count += len(V)
    return geo
