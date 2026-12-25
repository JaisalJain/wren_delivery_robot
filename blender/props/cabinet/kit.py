"""Small modelling kit for furniture: boards with real rounded edges, turned parts, rods and closed outlines. Metres, z up.

Everything carries UVs in metres on the real surface, V along the grain, as the shared materials expect. A detail level of
`fine` is for path-traced pictures, `live` for the real-time hotel.
"""
import math
import random
import sys
import zlib
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[3]
sys.path.append("/usr/lib/python3/dist-packages")          # Blender's own Python has no yaml; last, so that its numpy stays in use
sys.path.insert(0, str(ROOT / "blender/props/materials_hard"))
import hotel_materials as hm  # noqa: E402


def bezier(profile, times):
    """Rounds a profile of (radius, height, bevel flag) with a curve through its points; flags stay with their piece."""
    if times < 2:
        return [tuple(q) if len(q) > 2 else (*q, 0) for q in profile]
    p, flags, out = np.array([q[:2] for q in profile], float), [q[2] if len(q) > 2 else 0 for q in profile], []
    for i in range(len(p) - 1):
        a, b, c, d = p[max(i - 1, 0)], p[i], p[i + 1], p[min(i + 2, len(p) - 1)]
        la, lb, lc = (max(np.linalg.norm(v), 1e-9) for v in (b - a, c - b, d - c))
        m0 = (c - a) / (la + lb) * min(la, lb) if i else (c - b)
        m1 = (d - b) / (lb + lc) * min(lb, lc) if i < len(p) - 2 else (c - b)
        for k in range(times):
            t = k / times
            q = (2 * t**3 - 3 * t**2 + 1) * b + (t**3 - 2 * t**2 + t) * m0 + (3 * t**2 - 2 * t**3) * c + (t**3 - t**2) * m1
            out.append((max(q[0], 0.0), q[1], flags[i]))
    return out + [(*p[-1], 0)]


def outline(x0, x1, y0, y1, radii, steps, grow=0.0, like=None):
    """Closed outline, anticlockwise from above, with its own radius at each corner: front left, front right, back right, back left.
    `like`: the radii that decide the number of points, so that outlines of one stack match. Returns points and the direction out of each."""
    x0, x1, y0, y1 = x0 - grow, x1 + grow, y0 - grow, y1 + grow
    pts, out = [], []
    for (cx, cy, sx, sy, t0), r in zip(((x0, y0, 1, 1, 180), (x1, y0, -1, 1, 270), (x1, y1, -1, -1, 0), (x0, y1, 1, -1, 90)), zip(radii, like or radii)):
        n = max(1, round(steps * (1 if r[1] > .004 else .4)))
        r = max(r[0] + grow, 1e-5)
        for k in range(n + 1):
            a = math.radians(t0 + 90 * k / n)
            pts.append((cx + sx * r + r * math.cos(a), cy + sy * r + r * math.sin(a)))
            out.append((math.cos(a), math.sin(a)))
    return np.array(pts), np.array(out)


class Skin:
    """Collects surfaces that share one object. The number in `mat` is the material slot."""

    def __init__(self, seed, live):
        self.v, self.f, self.uv, self.mat, self.live = [], [], [], [], live
        self.rng = random.Random(zlib.crc32(seed.encode()))

    def rings(self, pts, uv, flags=None, closed=True):
        """pts [rows][columns][3]; faces look towards (column direction) x (row direction). uv has one column more if closed."""
        pts, uv = np.asarray(pts, float), np.asarray(uv, float)
        r, c = pts.shape[:2]
        base = len(self.v)
        self.v += pts.reshape(-1, 3).tolist()
        for i in range(r - 1):
            for j in range(c if closed else c - 1):
                k = (j + 1) % c
                self.f.append([base + i * c + j, base + i * c + k, base + (i + 1) * c + k, base + (i + 1) * c + j])
                self.uv += [uv[i, j], uv[i, j + 1], uv[i + 1, j + 1], uv[i + 1, j]]
                self.mat.append(int(flags[i]) if flags else 0)

    def cap(self, pts, uv, mat=0):
        """One flat face, anticlockwise as seen from its front."""
        base = len(self.v)
        self.v += np.asarray(pts, float).tolist()
        self.f.append(list(range(base, base + len(pts))))
        self.uv += [np.asarray(q, float) for q in uv]
        self.mat.append(mat)

    def board(self, lo, hi, grain=2, r=.0012, skip="", off=None, edge=0, steps=None):
        """A board with rounded edges. skip: sides that nobody can see (x X y Y z Z), left out of the live version.
        off: place on the wood, else its own. U runs round the board, so the grain turns the corner as in solid wood."""
        lo, hi = np.array(lo, float), np.array(hi, float)
        off = off or (self.rng.uniform(0, 12), self.rng.uniform(0, 12))
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1)
        for v in bm.verts:
            v.co = Vector(lo + (np.array(v.co) + .5) * (hi - lo))
        if r:
            bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(r, float((hi - lo).min()) * .49), segments=steps or (1 if self.live else 3),
                            profile=.5, affect="EDGES", clamp_overlap=True)
        bm.normal_update()
        a, b = [k for k in range(3) if k != grain]
        w, d = (hi - lo)[a], (hi - lo)[b]
        for f in bm.faces:
            n = np.array(f.normal)
            ax = int(np.argmax(abs(n)))
            if self.live and abs(n[ax]) > .99 and "xXyYzZ"[2 * ax + (n[ax] > 0)] in skip:
                continue
            base = len(self.v)
            P = [np.array(v.co) for v in f.verts]
            self.v += [p.tolist() for p in P]
            self.f.append(list(range(base, base + len(P))))
            self.mat.append(edge if abs(n[ax]) < .99 else 0)
            flat = abs(n[grain]) > .9
            other = a if abs(n[a]) > abs(n[b]) else b
            for p in P:
                if flat:
                    q = (p[a], p[b])
                elif other == b:
                    q = (p[a], p[grain]) if n[b] < 0 else (lo[a] + 2 * w + d - (p[a] - lo[a]), p[grain])
                else:
                    q = (lo[a] + w + p[b] - lo[b], p[grain]) if n[a] > 0 else (lo[a] - (p[b] - lo[b]), p[grain])
                self.uv.append((q[0] + off[0], q[1] + off[1]))
        bm.free()

    def turned(self, profile, n, at=(0, 0, 0), axis="z", off=None, uv_along=False):
        """A turned part: profile of (radius, height, slot). axis 'z' stands up, 'y' comes out of a front that looks at -Y.
        The faint tool marks follow V, so V runs round the piece, unless uv_along (stone: V up)."""
        off = off or (self.rng.uniform(0, 3), self.rng.uniform(0, 3))
        th, at = np.arange(n) * 2 * math.pi / n, np.array(at, float)
        r, h = np.array([p[0] for p in profile]), np.array([p[1] for p in profile])
        x, y, z = np.outer(r, np.cos(th)), np.outer(r, np.sin(th)), np.repeat(h[:, None], n, 1)
        pts = at + (np.stack([x, y, z], -1) if axis == "z" else np.stack([x, -z, y], -1))
        along = np.concatenate([[0], np.cumsum(np.hypot(np.diff(r), np.diff(h)))])
        around = np.linspace(0, 2 * math.pi * r.max(), n + 1)
        g = np.meshgrid(along, around, indexing="ij")
        self.rings(pts, np.stack(g[::-1] if uv_along else g, -1) + np.array(off), [p[2] if len(p) > 2 else 0 for p in profile])

    def rod(self, path, radii, n, off=None, side=(1, 0, 0)):
        """A bent rod along a path that stays roughly in the plane across `side`. V follows its length."""
        off = off or (self.rng.uniform(0, 3), self.rng.uniform(0, 3))
        path = np.asarray(path, float)
        t = np.gradient(path, axis=0)
        t /= np.linalg.norm(t, axis=1)[:, None]
        s = np.asarray(side, float) - t * (t @ np.asarray(side, float))[:, None]
        s /= np.linalg.norm(s, axis=1)[:, None]
        o, ph = np.cross(t, s), np.arange(n) * 2 * math.pi / n
        radii = np.broadcast_to(radii, len(path))
        pts = path[:, None] + radii[:, None, None] * (np.cos(ph)[None, :, None] * s[:, None] + np.sin(ph)[None, :, None] * o[:, None])
        length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
        u = np.linspace(0, 2 * math.pi * radii.max(), n + 1)
        self.rings(pts, np.stack(np.broadcast_arrays(u[None], length[:, None]), -1) + np.array(off))

    def make(self, name, collection, materials, sharp=38.0, weigh=True, merge=2e-6):
        """Turns what was collected into an object of the collection."""
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.asarray(self.uv, np.float32).ravel())
        me.polygons.foreach_set("material_index", self.mat)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=merge)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-7)
        for f in bm.faces:
            f.smooth = True
        for e in bm.edges:
            e.smooth = not (len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(sharp))
        bm.to_mesh(me)
        bm.free()
        o = bpy.data.objects.new(name, me)
        collection.objects.link(o)
        for m in materials:
            me.materials.append(m)
        if weigh:                                              # shade by the large faces, so flats stay flat and only edges turn
            w = o.modifiers.new("weighted", "WEIGHTED_NORMAL")
            w.keep_sharp, w.weight = True, 60
            with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
                bpy.ops.object.modifier_apply(modifier=w.name)
        return o


def brass(live):
    """The live shape has its bevels in a second slot, the brighter worn edge; the fine one finds its own worn edges."""
    return [hm.load(n)[n] for n in (("brass_aged", "brass_edge") if live else ("brass_aged", "brass_aged"))]


def start(out):
    """An empty file, saved at once so that links are stored relative to it."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out), check_existing=False)


def collection(name, note):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    c["note"] = note
    c.asset_mark()
    return c


def count(objects):
    return sum(len(p.vertices) - 2 for o in objects if o.type == "MESH" for p in o.data.polygons)


def finish(out, collections):
    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out), check_existing=False, relative_remap=True)
    for c in collections:
        pts = np.array([o.matrix_world @ v.co for o in c.objects if o.type == "MESH" for v in o.data.vertices])
        print(f"{c.name}: {count(c.objects)} triangles, x {pts[:, 0].min():.4f} to {pts[:, 0].max():.4f}, y {pts[:, 1].min():.4f} to "
              f"{pts[:, 1].max():.4f}, z {pts[:, 2].min():.4f} to {pts[:, 2].max():.4f};",
              ", ".join(f"{o.name} {count([o])}" for o in c.objects if o.type == "MESH"))


def slim_pictures(px):
    """Smaller copies of the big shared pictures for a GLB. Only in memory."""
    for im in bpy.data.images:
        if max(im.size) > px:
            im.scale(max(1, im.size[0] * px // max(im.size)), max(1, im.size[1] * px // max(im.size)))


def write_glb(path, objects):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_yup=False, export_lights=False,
                              export_image_format="AUTO", export_apply=True, export_tangents=False)
    print(f"wrote {path} {path.stat().st_size / 1e6:.2f} MB, {count(objects)} triangles")
