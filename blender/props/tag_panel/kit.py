"""Small shapes for turned, bent and folded parts, and the finishes that small fittings share. Metres, +Z up.

Every surface is a grid of points (rows x columns) whose front looks towards (column direction) x (row direction).
UVs are in metres, V along the length of a part or round a turned one, which is how the shared brass wants them.
"""
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "blender/props/materials_hard"))
sys.path.append(str(ROOT / "blender/world"))
import hotel_materials as hm  # noqa: E402
import lights  # noqa: E402       the hotel's table of lamps
from design import CFG  # noqa: E402
from finishes import warm  # noqa: E402


class Shape:
    """Collects surfaces for one mesh. slot: material number, 1 for the narrow bevels of brass."""

    def __init__(self):
        self.v, self.f, self.uv, self.mat, self.n = [], [], [], [], 0

    def grid(self, pts, uv=None, slots=None, closed=False):
        pts = np.asarray(pts, float)
        r, c = pts.shape[:2]
        if uv is None:
            col = np.concatenate([pts, pts[:, :1]], 1) if closed else pts
            along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(col, axis=1), axis=2).max(0))])
            across = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=2).max(1))])
            uv = np.stack(np.meshgrid(across, along, indexing="ij"), -1)
        uv = np.asarray(uv, float)
        base = self.n
        self.v.append(pts.reshape(-1, 3))
        self.n += r * c
        for i in range(r - 1):
            for j in range(c if closed else c - 1):
                k = (j + 1) % c
                self.f.append([base + i * c + j, base + i * c + k, base + (i + 1) * c + k, base + (i + 1) * c + j])
                self.uv += [uv[i, j], uv[i, j + 1], uv[i + 1, j + 1], uv[i + 1, j]]
                self.mat.append(int(slots[i]) if slots is not None else 0)

    def cap(self, ring, uv=None, slot=0):
        """One flat face through a ring of points, anticlockwise as seen from the front."""
        ring = np.asarray(ring, float)
        self.v.append(ring)
        self.f.append(list(range(self.n, self.n + len(ring))))
        self.n += len(ring)
        if uv is None:
            s = ring.std(0).argsort()[::-1][:2]
            uv = ring[:, sorted(s)]
        self.uv += [np.asarray(p, float) for p in uv]
        self.mat.append(slot)

    def turned(self, profile, n, place, top=False, start=0.0):
        """A part from the lathe. profile: (radius, height, slot), going up its outside. place: from `axis`.
        top: close it with a flat face at the last point."""
        th = start + np.arange(n) * 2 * math.pi / n
        r, h = np.array([p[0] for p in profile]), np.array([p[1] for p in profile])
        pts = np.stack([place(a * np.cos(th), a * np.sin(th), np.full(n, b)) for a, b in zip(r, h)])
        along = np.concatenate([[0], np.cumsum(np.hypot(np.diff(r), np.diff(h)))])
        uv = np.stack(np.meshgrid(along, np.linspace(0, 2 * math.pi * r.max(), n + 1), indexing="ij"), -1)
        self.grid(pts, uv, [p[2] if len(p) > 2 else 0 for p in profile], closed=True)
        if top:
            self.cap(pts[-1], np.stack([r[-1] * np.cos(th), r[-1] * np.sin(th)], -1))

    def rounded(self, outline, profile, place, top=True):
        """A flat plate with a shaped edge. outline(inset) gives its points, anticlockwise; profile: (inset, height, slot)."""
        pts = np.stack([place(*outline(p[0]).T, np.full(len(outline(p[0])), p[1])) for p in profile])
        flat = np.stack([outline(p[0]) for p in profile])
        step = np.array([p[1] for p in profile])
        uv = np.concatenate([flat, flat[:, :1]], 1) + np.stack([0 * step, step], -1)[:, None]
        self.grid(pts, uv, [p[2] if len(p) > 2 else 0 for p in profile], closed=True)
        if top:
            self.cap(pts[-1], flat[-1])

    def pipe(self, path, radius, n):
        """A round bar bent along a flat path in the YZ plane."""
        path = np.asarray(path, float)
        t = np.gradient(path, axis=0)
        t /= np.linalg.norm(t, axis=1)[:, None]
        side = np.array([1.0, 0, 0])
        th = np.arange(n) * 2 * math.pi / n
        rows = [p + radius * (np.outer(np.cos(th), side) + np.outer(np.sin(th), np.cross(d, side))) for p, d in zip(path, t)]
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
        uv = np.stack(np.meshgrid(s, np.linspace(0, 2 * math.pi * radius, n + 1), indexing="ij")[::-1], -1)
        self.grid(np.stack(rows), uv, closed=True)

    def box(self, lo, hi, bevel=0.0, faces="xXyYzZ", slot=1):
        """A block with one flat chamfer on its edges. Small letters: low sides. Sides left out are open."""
        lo, hi = np.array(lo, float), np.array(hi, float)
        for ax in range(3):
            a, b = [k for k in range(3) if k != ax]
            for s in (0, 1):
                if "xXyYzZ"[2 * ax + s] not in faces:
                    continue
                p = np.zeros((4, 3))
                p[:, ax] = (lo, hi)[s][ax]
                p[:, a] = [lo[a] + bevel, hi[a] - bevel, hi[a] - bevel, lo[a] + bevel]
                p[:, b] = [lo[b] + bevel, lo[b] + bevel, hi[b] - bevel, hi[b] - bevel]
                self._quad(p, ax, s, (a, b) if (hi - lo)[a] < (hi - lo)[b] else (b, a), 0)
        if not bevel:
            return
        for ax in range(3):                                     # edges that run along ax
            a, b = [k for k in range(3) if k != ax]
            for sa in (0, 1):
                for sb in (0, 1):
                    if "xXyYzZ"[2 * a + sa] not in faces or "xXyYzZ"[2 * b + sb] not in faces:
                        continue
                    A, B = (lo, hi)[sa][a], (lo, hi)[sb][b]
                    ia, ib = A + bevel * (1 - 2 * sa), B + bevel * (1 - 2 * sb)
                    p = np.zeros((4, 3))
                    p[:, ax] = [lo[ax] + bevel, hi[ax] - bevel, hi[ax] - bevel, lo[ax] + bevel]
                    p[:, a], p[:, b] = [A, A, ia, ia], [ib, ib, B, B]
                    n = np.zeros(3)
                    n[a], n[b] = 2 * sa - 1, 2 * sb - 1
                    if np.cross(p[1] - p[0], p[3] - p[0]) @ n < 0:
                        p = p[::-1]
                    self.cap(p, [(q[a] + q[b], q[ax]) for q in p], slot)
        for sx in (0, 1):                                       # corners
            for sy in (0, 1):
                for sz in (0, 1):
                    if any("xXyYzZ"[2 * k + s] not in faces for k, s in enumerate((sx, sy, sz))):
                        continue
                    c = np.array([(lo, hi)[s][k] for k, s in enumerate((sx, sy, sz))])
                    d = bevel * (1 - 2 * np.array([sx, sy, sz]))
                    p = np.array([c + d * m for m in ((0, 1, 1), (1, 0, 1), (1, 1, 0))])
                    if np.cross(p[1] - p[0], p[2] - p[0]) @ (-d) < 0:
                        p = p[::-1]
                    self.cap(p, p[:, :2], slot)

    def _quad(self, p, ax, s, uv_axes, slot):
        n = np.zeros(3)
        n[ax] = 2 * s - 1
        if np.cross(p[1] - p[0], p[3] - p[0]) @ n < 0:
            p = p[::-1]
        self.cap(p, p[:, list(uv_axes)], slot)

    def mesh(self, name, sharp=38.0, merge=1e-6):
        me = bpy.data.meshes.new(name)
        me.from_pydata(np.concatenate(self.v).tolist(), [], self.f)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.asarray(self.uv, np.float32).ravel())
        me.polygons.foreach_set("material_index", self.mat)
        b = bmesh.new()
        b.from_mesh(me)
        bmesh.ops.remove_doubles(b, verts=b.verts, dist=merge)
        bmesh.ops.dissolve_degenerate(b, edges=b.edges, dist=1e-7)
        for f in b.faces:
            f.smooth = True
        for e in b.edges:
            e.smooth = not (len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(sharp))
        b.to_mesh(me)
        b.free()
        return me


def axis(which, at):
    """Turns (x, y, height) of a turned part into the room. z: standing. -z: hanging. -y: out of the wall. x, -x: sideways."""
    at = np.array(at, float)
    return {"z": lambda x, y, h: at + np.stack([x, y, h], -1), "-z": lambda x, y, h: at + np.stack([x, -y, -h], -1),
            "-y": lambda x, y, h: at + np.stack([x, -h, y], -1), "x": lambda x, y, h: at + np.stack([h, x, y], -1),
            "-x": lambda x, y, h: at + np.stack([-h, -x, y], -1)}[which]


def capsule(width, height, n):
    """Outline of a plate with round ends, as a function of how far it is moved inwards."""
    a = np.concatenate([np.linspace(0, math.pi, n), np.linspace(math.pi, 2 * math.pi, n)])
    up = np.repeat([1, -1], n) * (height - width) / 2
    return lambda d: np.stack([(width / 2 - d) * np.cos(a), up + (width / 2 - d) * np.sin(a)], -1)


def smooth(profile, times):
    """More points on the round parts of a profile, for the finer version. Slots stay with their piece."""
    p, out = np.array([q[:2] for q in profile], float), []
    for i in range(len(p) - 1):
        a, b, c, d = p[max(i - 1, 0)], p[i], p[i + 1], p[min(i + 2, len(p) - 1)]
        la, lb, lc = (max(np.linalg.norm(v), 1e-9) for v in (b - a, c - b, d - c))
        m0 = (c - a) / (la + lb) * min(la, lb) if i else c - b
        m1 = (d - b) / (lb + lc) * min(lb, lc) if i < len(p) - 2 else c - b
        for k in range(times):
            t = k / times
            q = (2 * t**3 - 3 * t**2 + 1) * b + (t**3 - 2 * t**2 + t) * m0 + (3 * t**2 - 2 * t**3) * c + (t**3 - t**2) * m1
            out.append((max(q[0], 0.0), q[1], profile[i][2] if len(profile[i]) > 2 else 0))
    return out + [(*p[-1], 0)]


# ---- finishes

def principled(name, colour, rough, spec=.5):
    m = bpy.data.materials.new(name)
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value = (*colour, 1)
    p.inputs["Roughness"].default_value, p.inputs["Specular IOR Level"].default_value = rough, spec
    return m, m.node_tree, p


def picture(tree, path, colour):
    n = tree.nodes.new("ShaderNodeTexImage")
    n.image = bpy.data.images.load(str(path), check_existing=True)
    n.image.colorspace_settings.name = "sRGB" if colour else "Non-Color"
    return n.outputs[0]


def pictured(name, folder, stem, rough=.9, spec=.25):
    """A finish made of three pictures: stem_albedo, stem_normal, stem_roughness."""
    m, t, p = principled(name, (.8, .75, .66), rough, spec)
    nm, sep = t.nodes.new("ShaderNodeNormalMap"), t.nodes.new("ShaderNodeSeparateColor")
    t.links.new(picture(t, folder / f"{stem}_albedo.jpg", True), p.inputs["Base Color"])
    t.links.new(picture(t, folder / f"{stem}_normal.jpg", False), nm.inputs["Color"])
    t.links.new(nm.outputs[0], p.inputs["Normal"])
    t.links.new(picture(t, folder / f"{stem}_roughness.jpg", False), sep.inputs[0])
    t.links.new(sep.outputs[1], p.inputs["Roughness"])
    return m


def glowing(name, strength, colour=None, image=None, rough=.35, tint=None):
    """A part that gives light. image: its glow as a picture; tint colours it by the lamp behind it."""
    m, t, p = principled(name, (.02, .02, .02), rough)
    p.inputs["Emission Strength"].default_value = strength
    if image is None:
        p.inputs["Emission Color"].default_value = (*colour, 1)
        return m
    out = picture(t, image, True)
    if tint:
        mul = t.nodes.new("ShaderNodeVectorMath")
        mul.operation, mul.inputs[1].default_value = "MULTIPLY", tint
        t.links.new(out, mul.inputs[0])
        out = mul.outputs[0]
    t.links.new(out, p.inputs["Emission Color"])
    return m


# ---- files

def new_file(path):
    """An empty file, saved first so that links to the shared libraries are stored relative to it."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=False)


def collection(name, note):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    c["note"] = note
    return c


def add(coll, name, shape, mats, sharp=38.0, weigh=True):
    """Makes the object. weigh: shade by the large faces, so flats stay flat and only the bevels turn."""
    o = bpy.data.objects.new(name, shape.mesh(name, sharp))
    coll.objects.link(o)
    for m in mats:
        o.data.materials.append(m)
    if len(mats) == 1:
        o.data.polygons.foreach_set("material_index", [0] * len(o.data.polygons))
    if weigh:
        w = o.modifiers.new("weighted", "WEIGHTED_NORMAL")
        w.keep_sharp, w.weight = True, 60
        with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
            bpy.ops.object.modifier_apply(modifier=w.name)
    return o


def brass(live):
    """The real-time shape has its bevels in a second slot, the brighter worn edge; the finer one finds its own worn edges."""
    names = ("brass_aged", "brass_edge") if live else ("brass_aged",)
    return [hm.load(n)[n] for n in names]


def mark(coll, name, at):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type, e.empty_display_size, e.location = "PLAIN_AXES", .02, at
    coll.objects.link(e)
    return e


def triangles(coll):
    return {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons) for o in coll.objects if o.type == "MESH"}


def facing(coll, reach=.5, rays=4000, behind=None, through=None):
    """Share of rays from all round the model that meet the back of a face first. Gazebo would not draw those.
    behind(direction): True for directions the wall or ceiling hides. through: (radius, z) of the only opening to look into."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    v, f = [], []
    for o in coll.objects:
        if o.type == "MESH":
            f += [[len(v) + i for i in p.vertices] for p in o.data.polygons]
            v += [o.matrix_basis @ q.co for q in o.data.vertices]
    tree = BVHTree.FromPolygons(v, f)
    rng, hit, back = np.random.default_rng(1), 0, 0
    low, high = np.min(v, 0), np.max(v, 0)
    for _ in range(rays):
        d = rng.normal(size=3)
        d /= np.linalg.norm(d)
        if behind and behind(d):
            continue
        at = Vector(rng.uniform(low, high))
        if through:
            a, r = rng.uniform(0, 2 * math.pi), through[0] * math.sqrt(rng.uniform())
            at = Vector((r * math.cos(a), r * math.sin(a), through[1]))
        _, n, _, _ = tree.ray_cast(at + Vector(d) * reach, -Vector(d))
        if n:
            hit += 1
            back += n.dot(Vector(d)) < -1e-6
    return back, hit


def finish(path, colls):
    for c in colls:
        c.asset_mark()
    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    bpy.ops.file.make_paths_relative()
    bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=False, relative_remap=True)
    for c in colls:
        n = triangles(c)
        print("TRIANGLES", c.name, sum(n.values()), n)


def write_glb(colls, path, plain=()):
    """The real-time version as one GLB, with picture-only finishes. The .blend is not saved afterwards."""
    obs = [o for c in colls for o in c.objects]
    hm.to_baked([o for o in obs if o.type == "MESH"])
    for o in bpy.context.scene.objects:
        o.select_set(o in obs)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_yup=False, export_lights=False,
                              export_image_format="AUTO", export_apply=True, export_tangents=False)
    print(f"wrote {path} {path.stat().st_size / 1e6:.2f} MB")
