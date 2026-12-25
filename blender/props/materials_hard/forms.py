"""Small real things that show each hard material: a door corner, fluted panelling, a turned knob, a stone top.

One collection per material, named sample_NAME. Front faces -Y, base on z = 0, origin at the middle of the back or base.
"""
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

import hotel_materials as hm


# ---------------------------------------------------------------- building blocks
def collection(name):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    return c


def obj_from(name, me, coll, *mats):
    o = bpy.data.objects.new(name, me)
    coll.objects.link(o)
    for m in mats:
        me.materials.append(hm.load(m)[m])
    return o


def soften(o, width, segments=2, angle=30):
    """Round every hard edge and keep the flats flat."""
    md = o.modifiers.new("edge", "BEVEL")
    md.width, md.segments, md.limit_method, md.angle_limit = width, segments, "ANGLE", math.radians(angle)
    md.harden_normals = True
    for p in o.data.polygons:
        p.use_smooth = True
    bpy.context.view_layer.update()
    ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = bpy.data.meshes.new_from_object(ev)
    old = o.data
    o.modifiers.clear()
    o.data = me
    me.name = old.name
    bpy.data.meshes.remove(old)
    return o


def board(name, coll, lo, hi, mat, bevel=0.0015, grain="Z", seed=None):
    """A solid block from corner lo to corner hi."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    lo, hi = Vector(lo), Vector(hi)
    for v in bm.verts:
        v.co = Vector([lo[i] + (v.co[i] + .5) * (hi[i] - lo[i]) for i in range(3)])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = obj_from(name, me, coll, mat)
    if bevel:
        soften(o, bevel)
    r = random.Random(name if seed is None else seed)
    hm.uv_metres(o, grain, (r.uniform(0, 9), r.uniform(0, 9)) if seed is None else (0, 0))
    return o


def sweep(name, coll, profile, path, mats, closed_profile=True, seed=0, u_start=0.0, flip=False):
    """Push a profile (list of (out, up) points) along a straight-sided path (list of (point, out vector)), with true mitres.
    UV: U round the profile, V along the length, both in metres. mats: surface, and cut ends if given."""
    r = random.Random(seed or name)
    n = len(profile)
    rows = [[p + o * a + Vector((0, 0, b)) if isinstance(o, Vector) else p for a, b in profile] for p, o in path]
    verts = [v for row in rows for v in row]
    seg = [0.0]
    for i in range(n):
        a, b = profile[i], profile[(i + 1) % n]
        seg.append(seg[-1] + math.dist(a, b))
    along = [0.0]
    for i in range(len(rows) - 1):
        along.append(along[-1] + (path[i + 1][0] - path[i][0]).length)
    faces, uvs = [], []
    ou, ov = (u_start, 0) if u_start else (r.uniform(0, 9), r.uniform(0, 9))
    for i in range(len(rows) - 1):
        for k in range(n if closed_profile else n - 1):
            k2 = (k + 1) % n
            f = [i * n + k, i * n + k2, (i + 1) * n + k2, (i + 1) * n + k]
            t = [(seg[k] + ou, i), (seg[k + 1] + ou, i), (seg[k + 1] + ou, i + 1), (seg[k] + ou, i + 1)]
            # V follows each point's real position along the run, so grain is not sheared at a mitre
            d = (path[i + 1][0] - path[i][0]).normalized()
            t = [(u, along[i] + (verts[v] - path[i][0]).dot(d) + ov + i * 3.3) for (u, _), v in zip(t, f)]
            faces.append(f)
            uvs.append(t)
    caps = len(faces)
    if closed_profile and path[0][0] != path[-1][0]:
        for row in (list(range(n))[::-1], [(len(rows) - 1) * n + k for k in range(n)]):
            faces.append(row)
            uvs.append([(profile[v % n][0] + ou, profile[v % n][1] + ov) for v in row])
    if flip:
        faces, uvs = [f[::-1] for f in faces], [u[::-1] for u in uvs]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    lay = me.uv_layers.new(name="UVMap").data
    for p, t in zip(me.polygons, uvs):
        for li, uv in zip(p.loop_indices, t):
            lay[li].uv = uv
        p.use_smooth = True
        if p.index >= caps and len(mats) > 1:
            p.material_index = 1
    me.set_sharp_from_angle(angle=math.radians(38))
    return obj_from(name, me, coll, *mats)


def lathe(name, coll, profile, mat, steps=64, axis="Z", at=(0, 0, 0), v_scale=1.0):
    """Turn a profile of (radius, height) points. UV: U along the profile, V round it."""
    verts, faces, uvs = [], [], []
    seg = [0.0]
    for a, b in zip(profile, profile[1:]):
        seg.append(seg[-1] + math.dist(a, b))
    for i in range(steps):
        a = 2 * math.pi * i / steps
        verts += [(r * math.cos(a), r * math.sin(a), z) for r, z in profile]
    n = len(profile)
    rm = max(r for r, _ in profile)
    for i in range(steps):
        j = (i + 1) % steps
        for k in range(n - 1):
            f = [i * n + k, j * n + k, j * n + k + 1, i * n + k + 1]
            va, vb = 2 * math.pi * rm * i / steps * v_scale, 2 * math.pi * rm * (i + 1) / steps * v_scale
            faces.append(f)
            uvs.append([(seg[k], va), (seg[k], vb), (seg[k + 1], vb), (seg[k + 1], va)])
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    lay = me.uv_layers.new(name="UVMap").data
    for p, t in zip(me.polygons, uvs):
        p.use_smooth = True
        for li, uv in zip(p.loop_indices, t):
            lay[li].uv = uv
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.set_sharp_from_angle(angle=math.radians(40))
    turn = {"Z": Matrix(), "-Y": Matrix.Rotation(math.radians(90), 4, "X"), "X": Matrix.Rotation(math.radians(90), 4, "Y")}[axis]
    me.transform(Matrix.Translation(at) @ turn)
    return obj_from(name, me, coll, mat)


def arc(cx, cy, r, a0, a1, n=8):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def round_rect(w, h, r, n=6, cx=0.0, cy=0.0):
    p = []
    for sx, sy, a in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        p += arc(cx + sx * (w / 2 - r), cy + sy * (h / 2 - r), r, a, a + 90, n)
    return p


def plate(name, coll, outline, holes, thick, bevel, mat, place=Matrix(), grain="Z"):
    """A flat plate with clean holes and eased edges. outline and holes are lists of 2D points; it lies in XY, back at z = 0."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions, cu.fill_mode = "2D", "BOTH"
    cu.extrude, cu.bevel_depth, cu.bevel_resolution, cu.offset = thick / 2 - bevel, bevel, 2, -bevel
    for pts in [outline] + holes:
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        for q, (x, y) in zip(sp.points, pts):
            q.co = (x, y, 0, 1)
        sp.use_cyclic_u = True
    tmp = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(tmp)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(tmp)
    me.name = name
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.materials.clear()
    me.transform(place @ Matrix.Translation((0, 0, thick / 2)))
    for p in me.polygons:
        p.use_smooth = True
    me.set_sharp_from_angle(angle=math.radians(50))
    o = obj_from(name, me, coll, mat)
    hm.uv_metres(o, grain)
    return o


UPRIGHT = Matrix.Rotation(math.radians(90), 4, "X")      # a plate drawn flat, stood up to face -Y


# ---------------------------------------------------------------- the samples
def walnut_veneer():
    """Corner of a framed door: solid stiles and rails, a bead, and a book-matched panel set back."""
    c = collection("sample_walnut_veneer")
    W, H, T, S = .64, .92, .040, .095
    for k, (x0, x1) in enumerate(((-W / 2, -W / 2 + S), (W / 2 - S, W / 2))):
        board(f"walnut_stile_{k}", c, (x0, -T, 0), (x1, 0, H), "walnut_solid", .0015, "Z")
    g = .0002
    for k, (z0, z1) in enumerate(((0, .14), (H - S, H))):
        board(f"walnut_rail_{k}", c, (-W / 2 + S + g, -T, z0), (W / 2 - S - g, 0, z1), "walnut_solid", .0008, "X")
    x, z0, z1 = W / 2 - S, .14, H - S
    pan = board("walnut_panel", c, (-x, -T + .014, z0), (x, -.008, z1), "walnut_veneer", 0, "Z", seed=0)
    hm.uv_metres(pan, "Z", (.3, 0))                      # a leaf joint runs up the middle of the panel
    # Bead round the opening: a small step, an ogee and a fillet, mitred at the corners
    prof = [(0, 0), (.016, 0), (.016, .0025), (.0135, .0032), (.011, .0055), (.0085, .0090), (.0055, .0112), (.0030, .0118),
            (.0022, .0135), (0, .0135)]
    cor = [Vector((-x, -T + .014, z0)), Vector((x, -T + .014, z0)), Vector((x, -T + .014, z1)), Vector((-x, -T + .014, z1))]
    for k in range(4):
        a, b = cor[k], cor[(k + 1) % 4]
        d = (b - a).normalized()
        inn = Vector((-d.z, 0, d.x))
        verts_path = [(a, d), (b, -d)]
        n = len(prof)
        vs, fs, uv = [], [], []
        for p, along in verts_path:
            vs += [p + inn * i + along * i + Vector((0, -o, 0)) for i, o in prof]
        L = (b - a).length
        s = [0.0]
        for i in range(n - 1):
            s.append(s[-1] + math.dist(prof[i], prof[i + 1]))
        for i in range(n - 1):
            fs.append((i, i + 1, n + i + 1, n + i))
            uv.append([(s[i], prof[i][0] + k * 2), (s[i + 1], prof[i + 1][0] + k * 2), (s[i + 1], L - prof[i + 1][0] + k * 2), (s[i], L - prof[i][0] + k * 2)])
        me = bpy.data.meshes.new(f"walnut_bead_{k}")
        me.from_pydata(vs, [], fs)
        lay = me.uv_layers.new(name="UVMap").data
        for p, t in zip(me.polygons, uv):
            p.use_smooth = True
            for li, q in zip(p.loop_indices, t):
                lay[li].uv = q
        me.set_sharp_from_angle(angle=math.radians(35))
        me.flip_normals()
        obj_from(f"walnut_bead_{k}", me, c, "walnut_solid")
    return c


def walnut_flute():
    """Fluted wall panelling, 1.05 m high, with a skirting and the brass top rail."""
    c = collection("sample_walnut_flute")
    pitch, flat, depth, count, top, skirt = .040, .006, .010, 16, 1.05, .12
    W = pitch * count
    prof, w = [], pitch - flat                          # one flute: a shallow arc between two flats with eased arrises
    R = (w * w / 4 + depth * depth) / (2 * depth)
    half = math.asin(w / 2 / R)
    for i in range(count):
        x = -W / 2 + i * pitch
        prof += [(x, 0), (x + flat / 2 - .0008, 0), (x + flat / 2, .0003)]
        for k in range(1, 12):
            a = -half + 2 * half * k / 12
            prof.append((x + pitch / 2 + R * math.sin(a), R * math.cos(a) - (R - depth)))
        prof += [(x + pitch - flat / 2, .0003), (x + pitch - flat / 2 + .0008, 0)]
    prof.append((W / 2, 0))
    s = [0.0]
    for a, b in zip(prof, prof[1:]):
        s.append(s[-1] + math.dist(a, b))
    n, z0, z1 = len(prof), skirt - .005, top - .010
    vs = [(x, y - .0, z) for z in (z0, z1) for x, y in prof]
    fs = [(k, k + 1, n + k + 1, n + k) for k in range(n - 1)]
    me = bpy.data.meshes.new("walnut_fluting")
    me.from_pydata(vs, [], fs)
    lay = me.uv_layers.new(name="UVMap").data
    for p, k in zip(me.polygons, range(n - 1)):
        p.use_smooth = True
        for li, q in zip(p.loop_indices, ((s[k], z0), (s[k + 1], z0), (s[k + 1], z1), (s[k], z1))):
            lay[li].uv = q
    me.set_sharp_from_angle(angle=math.radians(35))
    obj_from("walnut_fluting", me, c, "walnut_flute")
    board("walnut_skirting", c, (-W / 2, -.012, 0), (W / 2, .016, skirt), "walnut_solid", .003, "X")
    board("walnut_cap", c, (-W / 2, -.004, top - .014), (W / 2, .016, top), "walnut_solid", .0012, "X")
    board("metal_top_rail", c, (-W / 2, -.007, top), (W / 2, .016, top + .012), "brass_aged", .0015, "X")
    return c


def walnut_solid():
    """A length of picture-rail moulding on the bench, showing its face and one cut end."""
    c = collection("sample_walnut_solid")
    prof = [(0, 0), (.022, 0), (.022, .006)] + arc(.022, .013, .007, -90, 0, 6)[1:] + [(.029, .018), (.032, .018), (.032, .022)]
    prof += [(.032 + .020 * t + .006 * math.sin(2 * math.pi * t), .022 + .042 * t) for t in [i / 12 for i in range(1, 13)]]
    prof += [(.055, .064)] + arc(.055, .071, .007, -90, 90, 8)[1:] + [(.050, .078), (.050, .084), (0, .084)]
    L = .52
    path = [(Vector((-L / 2, 0, 0)), Vector((0, -1, 0))), (Vector((L / 2, 0, 0)), Vector((0, -1, 0)))]
    sweep("walnut_moulding", c, prof, path, ["walnut_solid", "walnut_end"], u_start=.0, flip=False)
    return c


def brass_aged():
    """A turned knob on its backplate, fixed with two countersunk screws."""
    c = collection("sample_brass_aged")
    board("walnut_backing", c, (-.11, 0, 0), (.11, .03, .30), "walnut_veneer", .002, "Z")
    circ = lambda x, y, r, n=24: [(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n)) for i in range(n)][::-1]
    plate("metal_backplate", c, round_rect(.052, .200, .006), [circ(0, y, .0036) for y in (-.088, .088)], .004, .0009, "brass_aged",
          Matrix.Translation((0, 0, .15)) @ UPRIGHT)
    for k, z in enumerate((.062, .238)):
        lathe(f"metal_screw_{k}", c, [(.0001, .0), (.0034, .0), (.0034, .0032), (.0026, .0040), (.0001, .0043)], "brass_aged", 24, "-Y", (0, 0, z))
        board(f"screw_slot_{k}", c, (-.0029, -.00445, z - .0004), (.0029, -.0036, z + .0004), "rubber_black", 0, "X")
    knob = [(.0001, .004), (.0235, .004), (.0240, .0045), (.0240, .0060), (.0225, .0070), (.0195, .0078), (.0170, .0100), (.0160, .0115),
            (.0120, .0128), (.0105, .0160), (.0100, .0220), (.0108, .0280), (.0135, .0325), (.0150, .0335), (.0150, .0350), (.0165, .0360),
            (.0215, .0385), (.0252, .0425), (.0268, .0475), (.0262, .0530), (.0235, .0580), (.0190, .0615), (.0130, .0638), (.0125, .0632),
            (.0070, .0645), (.0001, .0648)]
    lathe("metal_knob", c, knob, "brass_aged", 96, "-Y", (0, 0, .15))
    return c


def plaster_ivory():
    """A piece of wall that turns up into the ceiling through a small run cornice."""
    c = collection("sample_plaster_ivory")
    W, H, D = 1.5, 1.05, .32
    prof = [(0, 0), (0, H - .10), (.006, H - .10), (.006, H - .094), (.012, H - .090), (.012, H - .084)]
    prof += [(.012 + .062 - .062 * math.cos(math.radians(a)), H - .084 + .062 * math.sin(math.radians(a))) for a in range(8, 91, 8)]
    prof += [(.076, H - .022), (.076, H - .015)] + [(.076 + .011 * math.sin(math.radians(a)), H - .015 + .011 * (1 - math.cos(math.radians(a)))) for a in range(15, 91, 15)]
    prof += [(.088, H), (D, H), (D, H + .02), (-.02, H + .02), (-.02, 0)]
    path = [(Vector((-W / 2, 0, 0)), Vector((0, -1, 0))), (Vector((W / 2, 0, 0)), Vector((0, -1, 0)))]
    o = sweep("plaster_wall", c, prof, path, ["plaster_ivory"], u_start=1e-6)
    for l in o.data.uv_layers[0].data:                  # V up the wall
        l.uv = (l.uv[1], l.uv[0])
    return c


def travertine_slabs():
    """Floor of the lobby: four full slabs."""
    c = collection("sample_travertine_slabs")
    me = bpy.data.meshes.new("travertine_floor")
    x, y = 1.2, .6
    me.from_pydata([(-x, -y, .02), (x, -y, .02), (x, y, .02), (-x, y, .02)], [], [(0, 1, 2, 3)])
    lay = me.uv_layers.new(name="UVMap").data
    for l, uv in zip(lay, ((0, 0), (2.4, 0), (2.4, 1.2), (0, 1.2))):
        l.uv = uv
    obj_from("travertine_floor", me, c, "travertine_slabs")
    board("travertine_edge", c, (-x, -y - .012, 0), (x, -y - .0008, .0205), "travertine_plain", .002, "Z")
    e = c.objects["travertine_edge"]
    hm.uv_metres(e, "Z")
    return c


def travertine_plain():
    """A threshold with eased edges, as at the foot of a door."""
    c = collection("sample_travertine_plain")
    o = board("travertine_threshold", c, (-.55, -.14, 0), (.55, .14, .030), "travertine_plain", .004, "Y")
    hm.uv_metres(o, "Y", (.4, .3))
    return c


def _top(c, name, w, d, mat, u0):
    """A stone top with an ogee edge on the front and both sides. UVs are folded over the edge, so veins carry on."""
    t = .030
    # inset from the outline, height
    edge = [(0, 0), (0, .006), (.0008, .0068), (.0030, .0072), (.0040, .0085)]
    edge += [(.0040 + .010 * (k / 8) - .0022 * math.sin(2 * math.pi * k / 8), .0085 + .0165 * k / 8) for k in range(1, 9)]
    edge += [(.0145, .0268), (.0160, .0287), (.0185, .0297), (.0215, .0300)]
    vs, fs, uv, seg = [], [], [], [0.0]
    for a, b in zip(edge, edge[1:]):
        seg.append(seg[-1] + math.dist(a, b))
    for ins, z in edge:
        vs += [(-w / 2 + ins, 0, z), (-w / 2 + ins, -d + ins, z), (w / 2 - ins, -d + ins, z), (w / 2 - ins, 0, z)]
    total = seg[-1]
    def at(i, ring):
        x, y, _ = vs[ring * 4 + i]
        drop = total - seg[ring] - (edge[-1][0] - edge[ring][0])
        return x, y, drop
    for r in range(len(edge) - 1):
        for i in range(3):
            q = [(i, r), (i + 1, r), (i + 1, r + 1), (i, r + 1)]
            fs.append([b * 4 + a for a, b in q])
            out = [(-1, 0), (0, -1), (1, 0)][i]
            row = []
            for a, b in q:
                x, y, dr = at(a, b)
                row.append((x + out[0] * dr + u0, y + out[1] * dr + d))
            uv.append(row)
    n = (len(edge) - 1) * 4
    fs.append([n, n + 1, n + 2, n + 3])
    uv.append([(vs[k][0] + u0, vs[k][1] + d) for k in fs[-1]])
    fs.append([3, 2, 1, 0])
    uv.append([(vs[k][0] + u0, vs[k][1] + d) for k in fs[-1]])
    me = bpy.data.meshes.new(name)
    me.from_pydata(vs, [], fs)
    lay = me.uv_layers.new(name="UVMap").data
    for p, t_ in zip(me.polygons, uv):
        p.use_smooth = True
        for li, q in zip(p.loop_indices, t_):
            lay[li].uv = q
    me.set_sharp_from_angle(angle=math.radians(32))
    return obj_from(name, me, c, mat)


def marble_green():
    c = collection("sample_marble_green")
    o = _top(c, "marble_top", .62, .38, "marble_green", .7)
    o.data.transform(Matrix.Translation((0, 0, .06)))
    board("walnut_carcass", c, (-.285, -.355, 0), (.285, 0, .06), "walnut_solid", .001, "X")
    return c


def marble_green_bookmatch():
    c = collection("sample_marble_green_bookmatch")
    o = _top(c, "marble_top_matched", 1.2, .38, "marble_green_bookmatch", 0)
    o.data.transform(Matrix.Translation((0, 0, .06)))
    board("walnut_carcass_wide", c, (-.575, -.355, 0), (.575, 0, .06), "walnut_solid", .001, "X")
    return c


def lacquer_ivory():
    """A corner of cabinet work with soft vertical curves, a shut line and a thin brass band."""
    c = collection("sample_lacquer_ivory")
    def shell(name, z0, z1, mat, grow=0.0, r_top=.014, r_bot=.002, w=.40, d=.28, r=.075):
        rows = [(-r_bot, z0)] + [(0, z0 + r_bot)] if r_bot else [(0, z0)]
        rows += [(-r_top + r_top * math.cos(math.radians(a)), z1 - r_top + r_top * math.sin(math.radians(a))) for a in range(0, 91, 10)]
        vs, fs, uv = [], [], []
        ring = round_rect(w + 2 * grow, d + 2 * grow, r + grow, 14)
        n = len(ring)
        cum = [0.0]
        for a, b in zip(ring, ring[1:] + ring[:1]):
            cum.append(cum[-1] + math.dist(a, b))
        s = [0.0]
        for a, b in zip(rows, rows[1:]):
            s.append(s[-1] + math.dist(a, b))
        for ins, z in rows:
            pts = round_rect(w + 2 * (grow + ins), d + 2 * (grow + ins), r + grow + ins, 14)
            vs += [(x, y, z) for x, y in pts]
        for k in range(len(rows) - 1):
            for i in range(n):
                j = (i + 1) % n
                fs.append((k * n + i, k * n + j, (k + 1) * n + j, (k + 1) * n + i))
                uv.append([(cum[i], s[k]), (cum[i + 1], s[k]), (cum[i + 1], s[k + 1]), (cum[i], s[k + 1])])
        m = (len(rows) - 1) * n
        fs.append([m + i for i in range(n)])
        uv.append([vs[m + i][:2] for i in range(n)])
        fs.append([i for i in range(n)][::-1])
        uv.append([vs[i][:2] for i in range(n)][::-1])
        me = bpy.data.meshes.new(name)
        me.from_pydata(vs, [], fs)
        lay = me.uv_layers.new(name="UVMap").data
        for p, t in zip(me.polygons, uv):
            p.use_smooth = True
            for li, q in zip(p.loop_indices, t):
                lay[li].uv = q
        me.set_sharp_from_angle(angle=math.radians(50))
        return obj_from(name, me, c, mat)
    shell("rubber_foot", 0, .010, "rubber_black", -.012, .002, .001)
    shell("lacquer_body", .010, .170, "lacquer_ivory", r_top=.0015, r_bot=.004)
    shell("lacquer_gap", .168, .174, "rubber_black", -.003, .0005, .0005)
    shell("metal_band", .1725, .1785, "brass_aged", .0008, .001, .001)
    shell("lacquer_lid", .1795, .262, "lacquer_ivory", r_top=.020, r_bot=.0015)
    return c


def glass_smoked():
    """A 5 mm pane in a slim brass frame, with a pale block standing behind half of it."""
    c = collection("sample_glass_smoked")
    pane = board("glass_pane", c, (-.150, -.0025, .0125), (.150, .0025, .1575), "glass_smoked", .0008, "Z")
    w, h, r = .32, .17, .010
    inner = round_rect(w - .024, h - .024, .006)[::-1]
    for k, y in enumerate((-.0025 - .0002, .0095 + .0002)):
        plate(f"metal_frame_{k}", c, round_rect(w, h, r), [inner], .007, .0012, "brass_aged", Matrix.Translation((0, y, h / 2)) @ UPRIGHT)
    board("lacquer_block", c, (.02, .06, 0), (.12, .16, .12), "lacquer_ivory", .006, "Z")
    return c


def steel_dark():
    """A folded bracket with slotted holes and a rounded bend."""
    c = collection("sample_steel_dark")
    t, L, w = .003, .11, .060
    slot = lambda x, y, a, b: (arc(x + a, y, b, -90, 90, 8) + arc(x - a, y, b, 90, 270, 8))[::-1]
    plate("metal_leg_base", c, [(-w / 2, .0), (w / 2, .0), (w / 2, L - .012)] + arc(w / 2 - .012, L - .012, .012, 0, 90, 6)[1:]
          + arc(-w / 2 + .012, L - .012, .012, 90, 180, 6), [slot(0, .035, .010, .0033), slot(0, .080, .010, .0033)], t, .0005, "steel_dark",
          Matrix.Rotation(math.radians(180), 4, "Z") @ Matrix.Translation((0, .0065, 0)), "Y")
    plate("metal_leg_wall", c, [(-w / 2, .0), (w / 2, .0), (w / 2, L - .012)] + arc(w / 2 - .012, L - .012, .012, 0, 90, 6)[1:]
          + arc(-w / 2 + .012, L - .012, .012, 90, 180, 6), [slot(0, .035, .010, .0033), slot(0, .080, .010, .0033)], t, .0005, "steel_dark",
          Matrix.Translation((0, 0, .0065)) @ UPRIGHT, "Z")
    prof = arc(-.0065, .0065, .0065, -90, 0, 8) + arc(-.0065, .0065, .0035, 0, -90, 8)
    path = [(Vector((-w / 2, 0, 0)), Vector((0, 1, 0))), (Vector((w / 2, 0, 0)), Vector((0, 1, 0)))]
    o = sweep("metal_bend", c, prof, path, ["steel_dark"])
    for l in o.data.uv_layers[0].data:
        l.uv = (l.uv[1], l.uv[0])
    return c


def rubber_black():
    """One of Wren's tyres: 150 mm across, two grooves, on a steel hub."""
    c = collection("sample_rubber_black")
    R, w = .075, .034
    half = [(.052, w / 2 - .003), (.056, w / 2), (.068, w / 2)] + [(R - .006 + .006 * math.sin(math.radians(a)), w / 2 - .006 + .006 * math.cos(math.radians(a))) for a in range(15, 91, 15)]
    half += [(R, .0070), (R - .0004, .0066), (R - .0028, .0062), (R - .0032, .0058), (R - .0032, .0048), (R - .0028, .0044), (R - .0004, .0040), (R, .0036)]
    prof = half + [(r, -z) for r, z in reversed(half)]
    lathe("rubber_tyre", c, prof, "rubber_black", 128, "-Y", (0, 0, R))
    hub = [(.0001, .004), (.012, .004), (.014, .006), (.016, .013), (.022, .013), (.024, .0115), (.026, .006), (.044, .006), (.047, .012), (.0505, .0145), (.0525, .0145), (.0535, .013), (.0535, -.014)]
    lathe("metal_hub", c, hub, "steel_dark", 96, "-Y", (0, 0, R), 1.0)
    return c


SAMPLES = [walnut_veneer, walnut_flute, walnut_solid, brass_aged, plaster_ivory, travertine_slabs, travertine_plain,
           marble_green, marble_green_bookmatch, lacquer_ivory, glass_smoked, steel_dark, rubber_black]


def build():
    x = 0.0
    for make in SAMPLES:
        c = make()
        c.asset_mark()
        c.asset_data.description = " ".join(make.__doc__.split()) if make.__doc__ else "Sample form"
        # Samples stand in a row. The instance offset gives each its own origin back when the collection is linked.
        half = max(abs(v.co.x) for o in c.objects for v in o.data.vertices)
        x += half
        for o in c.objects:
            o.location.x = x
        c.instance_offset = (x, 0, 0)
        x += half + .25
        tris = sum(len(o.data.loop_triangles) or sum(len(p.vertices) - 2 for p in o.data.polygons) for o in c.objects)
        print(f"{c.name:32s} {len(c.objects)} objects, {tris} triangles")
