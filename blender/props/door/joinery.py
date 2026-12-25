"""Mesh kit for joinery and turned metal. Everything gets UVs in metres, V along the grain or the brushing."""
import math
import random

import bpy
import numpy as np
from mathutils import Matrix, Vector

CELL = .6           # walnut_solid is laid out in staves this wide; a piece must stay inside one


class Part:
    """Collects surfaces for one object. Faces may use different materials."""

    def __init__(self, seed=0):
        self.v, self.f, self.uv, self.m, self.names = [], [], [], [], []
        self.rng = random.Random(seed)

    def slot(self, name):
        if name not in self.names:
            self.names.append(name)
        return self.names.index(name)

    def spot(self, width=.2):
        """A random place in the wood for a piece that is `width` wide."""
        return self.rng.randrange(8) * CELL + self.rng.uniform(.004, max(.005, CELL - width - .004)), self.rng.uniform(0, 12)

    def face(self, pts, uvs, mat):
        n = len(self.v)
        self.v += [tuple(p) for p in pts]
        self.f.append(tuple(range(n, n + len(pts))))
        self.uv.append([tuple(u) for u in uvs])
        self.m.append(self.slot(mat))

    def grid(self, P, UV, mat, wrap=False, flip=False):
        """P, UV: rows of columns. Faces look towards (column direction) x (row direction) unless flipped."""
        P, UV = np.asarray(P, float), np.asarray(UV, float)
        r, c = P.shape[:2]
        n, k = len(self.v), self.slot(mat)
        self.v += [tuple(p) for p in P.reshape(-1, 3)]
        for i in range(r - 1):
            for j in range(c - 1):
                q = [(i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)]
                keep = []
                for a in q:
                    if not keep or np.linalg.norm(P[a] - P[keep[-1]]) > 1e-7:
                        keep.append(a)
                if len(keep) > 1 and np.linalg.norm(P[keep[0]] - P[keep[-1]]) <= 1e-7:
                    keep.pop()
                if len(keep) < 3:
                    continue
                if flip:
                    keep = keep[::-1]
                self.f.append(tuple(n + a * c + b for a, b in keep))
                self.uv.append([tuple(UV[a]) for a in keep])
                self.m.append(k)

    # ------------------------------------------------------------ wood
    def board(self, lo, hi, grain="Z", mat="walnut_solid", r=.0015, soft=None, seg=2, drop="", at=None):
        """A piece of wood with rounded edges. r: rounding of every edge; soft: {'xY': radius} for single edges, named by the
        two sides that meet there (small letter: low side, capital: high side). drop: sides that nothing can see."""
        lo, hi = Vector(lo), Vector(hi)
        soft = {frozenset(k): v for k, v in (soft or {}).items()}
        me = bpy.data.meshes.new("t")
        c = [(x, y, z) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
        me.from_pydata(c, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        big = max([r, *soft.values()])
        w = me.attributes.new("bevel_weight_edge", "FLOAT", "EDGE")
        for e in me.edges:
            a, b = (me.vertices[i].co for i in e.vertices)
            side = frozenset(("xyz"[k] if a[k] == lo[k] else "XYZ"[k]) for k in range(3) if a[k] == b[k])
            w.data[e.index].value = soft.get(side, r) / big if big else 0
        ob = bpy.data.objects.new("t", me)
        bpy.context.scene.collection.objects.link(ob)
        if big:
            m = ob.modifiers.new("b", "BEVEL")
            m.limit_method, m.width, m.segments, m.use_clamp_overlap = "WEIGHT", big, seg, True
        done = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
        g = "XYZ".index(grain)
        across = [k for k in range(3) if k != g]
        du, dv = at or self.spot(max((hi - lo)[k] for k in across))
        n, slot = len(self.v), self.slot(mat)
        self.v += [tuple(v.co) for v in done.vertices]
        for p in done.polygons:
            k = max(range(3), key=lambda i: abs(p.normal[i]))
            if abs(p.normal[k]) > .999 and "xyzXYZ"[k + 3 * (p.normal[k] > 0)] in drop:
                continue
            a = next(i for i in across if i != k) if k != g else across[0]
            b = g if k != g else across[1]
            self.f.append(tuple(n + i for i in p.vertices))
            self.uv.append([(done.vertices[i].co[a] - lo[a] + du, done.vertices[i].co[b] + dv) for i in p.vertices])
            self.m.append(slot)
        ob.to_mesh_clear()
        bpy.data.objects.remove(ob)
        bpy.data.meshes.remove(me)

    def sweep(self, path, profile, closed, side, y=0.0, deep=1, mat="walnut_solid", wood=True):
        """Runs a moulding along straight lines in the x-z plane, mitred at the corners.
        profile: (w, d) points; w is measured sideways from the path, towards `side` (1 left, -1 right), d into the wood from y.
        deep: 1 when the wood lies towards +Y, -1 when it lies towards -Y (the other face of a door)."""
        path = [np.array(p, float) for p in path]
        prof = np.array(profile, float)
        run = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(prof, axis=0).T))])
        segs = list(zip(path, path[1:] + path[:1])) if closed else list(zip(path, path[1:]))
        T = [(q - p) / np.linalg.norm(q - p) for p, q in segs]
        for k, (p, q) in enumerate(segs):
            t, L = T[k], np.linalg.norm(q - p)
            left = np.array([-t[1], t[0]]) * side

            def mitre(u, v):
                """How far the cut runs along the piece for each metre sideways."""
                cr, dt = u[0] * v[1] - u[1] * v[0], float(u @ v)
                return cr / (1 + dt) * side
            m0 = mitre(T[k - 1], t) if closed or k else 0
            m1 = -mitre(t, T[(k + 1) % len(T)]) if closed or k < len(T) - 1 else 0
            du, dv = self.spot(run[-1]) if wood else (self.rng.uniform(0, 5), self.rng.uniform(0, 5))
            P, UV = [], []
            for i, (w, d) in enumerate(prof):
                ends = [p + left * w + t * (m0 * w), p + left * w + t * (L + m1 * w)]
                P.append([(e[0], y + deep * d, e[1]) for e in ends])
                UV.append([(run[i] + du, float((e - p) @ t) + dv) for e in ends])
            # The free side of the wood is on the left of the profile's own direction when d is drawn downwards
            a, b = np.array(P[0]), np.array(P[1])
            dw, dd = prof[1] - prof[0]
            want = np.array([left[0] * dd, -deep * dw, left[1] * dd])
            j = 0
            while np.linalg.norm(want) < 1e-9:
                j += 1
                a, b = np.array(P[j]), np.array(P[j + 1])
                dw, dd = prof[j + 1] - prof[j]
                want = np.array([left[0] * dd, -deep * dw, left[1] * dd])
            self.grid(P, UV, mat, flip=float(np.cross(a[1] - a[0], b[0] - a[0]) @ want) < 0)

    # ------------------------------------------------------------ metal and glass
    def turned(self, profile, at, axis=(0, -1, 0), n=48, mat="brass_aged", polish=True):
        """A turned piece. profile: (radius, height along axis), from the outside edge at the base to the middle or an inner edge."""
        z = Vector(axis).normalized()
        x = z.orthogonal().normalized()
        y = z.cross(x)
        at = Vector(at)
        run = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(np.array(profile), axis=0).T))])
        s, big = self.rng.uniform(0, 5), max(r for r, _ in profile)
        P, UV = [], []
        for i, (r, h) in enumerate(profile):
            P.append([tuple(at + z * h + (x * math.cos(a) + y * math.sin(a)) * r) for a in np.linspace(0, 2 * math.pi, n + 1)])
            UV.append([(run[i] + s, a * big + s) for a in np.linspace(0, 2 * math.pi, n + 1)])
        self.grid(P, UV, mat)

    def bar(self, stations, n=24, mat="brass_aged", power=2.3):
        """A bent bar. stations: (centre, along, up, half height, half depth); its section is a soft oval. Both ends are closed."""
        P, UV, v, last, s = [], [], 0.0, None, self.rng.uniform(0, 5)
        for c, t, up, hh, hd in stations:
            c, t = Vector(c), Vector(t).normalized()
            up = (Vector(up) - t * t.dot(Vector(up))).normalized()
            out = t.cross(up)
            if last is not None:
                v += (c - last).length
            last, row = c, []
            for a in np.linspace(0, 2 * math.pi, n + 1):
                ca, sa = math.cos(a), math.sin(a)
                k = lambda q: math.copysign(abs(q) ** (2 / power), q)
                row.append(tuple(c + out * (hd * k(ca)) + up * (hh * k(sa))))
            P.append(row)
            UV.append([(a * .009 + s, v + s) for a in np.linspace(0, 2 * math.pi, n + 1)])
        self.grid(P, UV, mat)

    def add(self, other, matrix=None):
        """Takes over everything another part has collected."""
        n = len(self.v)
        self.v += [tuple(matrix @ Vector(p)) for p in other.v] if matrix else other.v
        self.f += [tuple(i + n for i in f) for f in other.f]
        self.uv += other.uv
        self.m += [self.slot(other.names[k]) for k in other.m]

    def mesh(self, name, matrix=None, sharp=42.0, weld=1e-5):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(matrix @ Vector(p)) for p in self.v] if matrix else self.v, [], self.f)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.array([c for f in self.uv for c in f], "f4").ravel())
        me.polygons.foreach_set("material_index", self.m)
        me.polygons.foreach_set("use_smooth", [True] * len(self.f))
        import bmesh
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld)
        bm.to_mesh(me)
        bm.free()
        me.validate()
        me.set_sharp_from_angle(angle=math.radians(sharp))
        return me


def weigh(ob):
    """Large faces decide the shading, so flats stay flat and only the roundings turn."""
    m = ob.modifiers.new("weighted", "WEIGHTED_NORMAL")
    m.keep_sharp, m.weight = True, 80
    with bpy.context.temp_override(object=ob, active_object=ob, selected_objects=[ob]):
        bpy.ops.object.modifier_apply(modifier=m.name)


def triangles(me):
    return sum(len(p.vertices) - 2 for p in me.polygons)


__all__ = ["Part", "weigh", "triangles", "Matrix"]
