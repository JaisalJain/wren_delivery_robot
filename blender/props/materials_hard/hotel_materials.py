"""Helpers for anyone who uses the hard materials. Import this from a Blender script:

    import sys; sys.path.insert(0, "<repository>/blender/props/materials_hard")
    import hotel_materials as hm

    mats = hm.load("walnut_veneer", "brass_aged")        # linked, so later improvements reach your file
    hm.assign(door, "walnut_veneer")
    hm.uv_metres(door, grain="Z")                        # UVs in metres, grain up the door
    hm.to_baked([door])                                  # just before writing a GLB (works on a copy of the UVs)
"""
import random
import zlib
from pathlib import Path

import bpy
from mathutils import Vector

from surfaces import ASSETS, JOINT, SLAB, SURFACES

BLEND = ASSETS / "materials_hard.blend"
AXES = {"X": Vector((1, 0, 0)), "Y": Vector((0, 1, 0)), "Z": Vector((0, 0, 1))}


def load(*names, link=True):
    """Bring materials into this file. Linked by default, so every prop shares one version."""
    names = names or tuple(SURFACES)
    missing = [n for n in names if not bpy.data.materials.get(n)]
    if missing:
        with bpy.data.libraries.load(str(BLEND), link=link, relative=bool(bpy.data.filepath)) as (src, dst):
            unknown = set(missing) - set(src.materials)
            if unknown:
                raise KeyError(f"not in the library: {sorted(unknown)}")
            dst.materials = missing
    return {n: bpy.data.materials[n] for n in names}


def assign(obj, name):
    """Give the whole object one material."""
    obj.data.materials.clear()
    obj.data.materials.append(load(name)[name])


def _uv(obj):
    me = obj.data
    layer = me.uv_layers.get("UVMap") or me.uv_layers.new(name="UVMap")
    layer.active = layer.active_render = True
    return layer.data


def uv_metres(obj, grain="Z", offset=(0.0, 0.0)):
    """Box-map in metres, V along the grain axis, straight from the object's own shape (apply its scale first).
    Faces that look along the grain, such as cut ends, are mapped flat."""
    g = AXES[grain]
    data = _uv(obj)
    me = obj.data
    for p in me.polygons:
        n = p.normal
        if abs(n.dot(g)) > 0.9:
            a = Vector((1, 0, 0)) if grain != "X" else Vector((0, 1, 0))
            b = n.cross(a)
        else:
            others = [ax for ax in AXES.values() if ax is not g and ax != g]
            face = max(others, key=lambda ax: abs(n.dot(ax)))      # the box side this face belongs to
            side = face * (1 if n.dot(face) >= 0 else -1)
            a, b = g.cross(side), g
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            data[li].uv = (co.dot(a) + offset[0], co.dot(b) + offset[1])


def shuffle_uv(obj, seed=None, step=None):
    """Move the UVs of every loose piece by its own random amount (metres), so flutes, planks and mouldings that
    share one mesh do not show the same wood. step: keep U moves to multiples of this, for example 0.15 for staves."""
    data = _uv(obj)
    me = obj.data
    rng = random.Random(zlib.crc32(obj.name.encode()) if seed is None else seed)
    parent = list(range(len(me.vertices)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for e in me.edges:
        a, b = find(e.vertices[0]), find(e.vertices[1])
        parent[a] = b
    move = {}
    for lp in me.loops:
        root = find(lp.vertex_index)
        if root not in move:
            du = rng.uniform(0, 12)
            move[root] = (round(du / step) * step if step else du, rng.uniform(0, 12))
        data[lp.index].uv = [data[lp.index].uv[k] + move[root][k] for k in (0, 1)]


def to_baked(objects, vary=True):
    """Swap each library material for its picture-only version and rescale UVs from metres to pictures.
    vary: shift each object to another part of the picture, as the Cycles version does. Run once per mesh."""
    done = set()
    for obj in objects:
        me = obj.data
        if obj.type != "MESH" or me.name in done:
            continue
        done.add(me.name)
        slots = {}
        for i, m in enumerate(me.materials):
            base = m.name.split(".")[0] if m else ""
            if base in SURFACES:
                slots[i] = base
                me.materials[i] = load(base + "_baked", link=False)[base + "_baked"]
        rng = random.Random(zlib.crc32(obj.name.encode()))
        a, b = rng.random(), rng.random()
        data = _uv(obj)
        for p in me.polygons:
            name = slots.get(p.material_index)
            if not name:
                continue
            W, H = SURFACES[name]["tile"]
            du, dv = 0.0, 0.0
            if vary and name.startswith(("walnut", "brass", "steel", "rubber", "marble")):
                du = 0.0 if name.endswith("bookmatch") else round(a * 8) / 8
                dv = b
            for li in p.loop_indices:
                u, v = data[li].uv
                data[li].uv = (u / W + du, v / H + dv)


def slab_floor(name, x0, x1, y0, y1, origin=None, thickness=0.02, bevel=0.0008, seed=1, collection=None):
    """A travertine floor of real slabs, top face at z = 0, cut at the edges of the area. Joints line up in both directions.
    Uses travertine_plain on each slab with its own offset; put a grout-coloured plane 1 mm below."""
    ox, oy = origin or (x0, y0)
    rng = random.Random(seed)
    verts, faces, uvs = [], [], []
    i0, i1 = int((x0 - ox) // SLAB[0]), int(-(-(x1 - ox) // SLAB[0]))
    j0, j1 = int((y0 - oy) // SLAB[1]), int(-(-(y1 - oy) // SLAB[1]))
    g = JOINT / 2
    for j in range(j0, j1):
        for i in range(i0, i1):
            ax, bx = max(x0, ox + i * SLAB[0] + g), min(x1, ox + (i + 1) * SLAB[0] - g)
            ay, by = max(y0, oy + j * SLAB[1] + g), min(y1, oy + (j + 1) * SLAB[1] - g)
            if bx - ax < 0.01 or by - ay < 0.01:
                continue
            n, e, du, dv = len(verts), bevel, rng.uniform(0, 50), rng.uniform(0, 50)
            verts += [(ax, ay, -e), (bx, ay, -e), (bx, by, -e), (ax, by, -e),
                      (ax + e, ay + e, 0), (bx - e, ay + e, 0), (bx - e, by - e, 0), (ax + e, by - e, 0),
                      (ax, ay, -thickness), (bx, ay, -thickness), (bx, by, -thickness), (ax, by, -thickness)]
            faces.append((n + 4, n + 5, n + 6, n + 7))
            for k in range(4):
                faces.append((n + k, n + (k + 1) % 4, n + 4 + (k + 1) % 4, n + 4 + k))
                faces.append((n + 8 + k, n + 8 + (k + 1) % 4, n + (k + 1) % 4, n + k))
            uvs += [(du, dv)] * 9
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    obj = bpy.data.objects.new(name, me)
    (collection or bpy.context.scene.collection).objects.link(obj)
    data = _uv(obj)
    for p, (du, dv) in zip(me.polygons, uvs):
        for li in p.loop_indices:
            c = me.vertices[me.loops[li].vertex_index].co
            data[li].uv = (c.x + du, c.y + c.z + dv)
    assign(obj, "travertine_plain")
    return obj
