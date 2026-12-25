"""Real forms that show the fabrics: cushions, a hanging curtain, a made bed corner, a folded throw, a leather pad,
a lit lamp, the runner's corner and the rug's corner. Each cloth is simulated once and kept in generated/materials_fabric/forms/.

    tools/render blender/props/materials_fabric/samples.py forms [NAME,NAME]                 simulate and save (all: about 3 minutes)
    tools/render blender/props/materials_fabric/samples.py shot NAME,NAME [samples] [width] [--out FOLDER]
"""
import math
import sys
import time
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fabric_uv
import fabrics

WORK = fabrics.ROOT / "generated" / "materials_fabric"
FORMS = WORK / "forms"
RENDERS = fabrics.ROOT / "generated" / "renders" / "materials_fabric"
LIB = fabrics.ASSET / "materials_fabric.blend"
HARD = fabrics.ASSET.parent / "materials_hard" / "materials_hard.blend"


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"


def add(name, me):
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def grid(name, w, h, nx, ny, place):
    """Sheet of cloth with UVs already at the fabric's scale. place(u, v) gives the position."""
    V = [place(i / nx, j / ny) for j in range(ny + 1) for i in range(nx + 1)]
    F, U = [], []
    n = nx + 1
    for j in range(ny):
        for i in range(nx):
            q = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            F.append([b * n + a for a, b in q])
            U += [(a / nx * w / fabrics.TILE, b / ny * h / fabrics.TILE) for a, b in q]
    me = bpy.data.meshes.new(name)
    me.from_pydata(V, [], F)
    uv = me.uv_layers.new(name="UVMap")
    uv.data.foreach_set("uv", [c for p in U for c in p])
    me.polygons.foreach_set("use_smooth", [True] * len(F))
    return add(name, me)


def group(o, name, verts):
    g = o.vertex_groups.new(name=name)
    g.add(list(verts), 1.0, "REPLACE")
    return g


def simulate(o, frames, **kw):
    """Run the cloth and keep its last shape as the mesh. Time grows steeply with vertices: stay under 8,000 and let the
    subdivision at render time smooth the folds. `gap` must stay well under the mesh spacing, or cloth fights itself."""
    began = time.time()
    m = o.modifiers.new("cloth", "CLOTH")
    s, c = m.settings, m.collision_settings
    s.quality = kw.pop("quality", 6)
    c.collision_quality = 2
    c.use_self_collision = kw.pop("self_collision", True)
    c.distance_min = c.self_distance_min = kw.pop("gap", 0.003)
    s.effector_weights.gravity = kw.pop("gravity", 1.0)
    for k, v in kw.items():
        setattr(s, k, v)
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 1, frames
    m.point_cache.frame_start, m.point_cache.frame_end = 1, frames
    for f in range(1, frames + 1):
        sc.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    o.modifiers.clear()
    old = o.data
    o.data = me
    bpy.data.meshes.remove(old)
    sc.frame_set(1)
    z = [(o.matrix_world @ v.co).z for v in me.vertices]
    print(f"CLOTH {o.name}: from {min(z):.3f} to {max(z):.3f} m high, {len(me.vertices)} vertices, {frames} frames, {time.time() - began:.0f} s", flush=True)


def solid(o):
    o.modifiers.new("hit", "COLLISION")
    o.collision.thickness_outer = 0.006
    o.collision.cloth_friction = 12
    return o


def box(name, size, loc, bevel=0.01, seg=3):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    if bevel:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=seg, profile=0.5, affect="EDGES")
    uv = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        n = f.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        i, j = [(1, 2), (0, 2), (0, 1)][ax]
        for l in f.loops:
            l[uv].uv = (l.vert.co[i] / fabrics.TILE, l.vert.co[j] / fabrics.TILE)
        f.smooth = True
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = add(name, me)
    o.location = loc
    return o


def cushion(name, w, fill=1.0, lean=0.0, seed=0):
    """Two square panels sewn at the edge and blown up, like a feather cushion. Panels meet at a real seam."""
    n = 40
    import random
    rnd = random.Random(seed)
    V, F, U = [], [], []
    for side in (0, 1):
        for j in range(n + 1):
            for i in range(n + 1):
                x, y = (i / n - 0.5) * w, (j / n - 0.5) * w
                edge = min(i, j, n - i, n - j)
                # corners pulled in a little, as a sewn cushion's are
                k = 1 - 0.05 * (1 - abs(2 * i / n - 1) ** 3) * (abs(2 * j / n - 1) ** 6)
                k2 = 1 - 0.05 * (1 - abs(2 * j / n - 1) ** 3) * (abs(2 * i / n - 1) ** 6)
                z = 0 if edge == 0 else (0.006 if side == 0 else -0.006) * min(edge, 3)
                V.append((x * k2, z + rnd.uniform(-1, 1) * 0.0004, y * k))
        b = side * (n + 1) ** 2
        for j in range(n):
            for i in range(n):
                q = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
                f = [b + d * (n + 1) + c for c, d in q]
                u = [((c / n * w) / fabrics.TILE + side * 0.37, (d / n * w) / fabrics.TILE) for c, d in q]
                if side == 0:
                    f, u = f[::-1], u[::-1]
                F.append(f)
                U += u
    me = bpy.data.meshes.new(name)
    me.from_pydata(V, [], F)
    uv = me.uv_layers.new(name="UVMap")
    uv.data.foreach_set("uv", [c for p in U for c in p])
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=[v for v in bm.verts if v.is_boundary], dist=0.002)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    seam = [i for i, e in enumerate(bm.edges) if len(e.link_faces) == 2 and abs(e.verts[0].co.y) < 0.001 and abs(e.verts[1].co.y) < 0.001]
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    o = add(name, me)
    o.rotation_euler = (math.radians(-lean), 0, 0)
    return o


def seat():
    """Two cushions leaning against a seat back."""
    solid(box("seat", (1.5, 0.75, 0.30), (0, 0, 0.15), 0.05, 5))
    solid(box("seat_back", (1.5, 0.20, 0.62), (0, 0.40, 0.52), 0.06, 5))
    for name, w, x, y, z, lean, press, seed in (("cushion_a", 0.52, -0.25, 0.20, 0.57, 12, 11, 1), ("cushion_b", 0.46, 0.23, 0.12, 0.54, 17, 10, 2)):
        o = cushion(name, w, lean=lean, seed=seed)
        o.location = (x, y, z)
        o.rotation_euler[2] = math.radians(-7 if x < 0 else 9)
        o.rotation_euler[1] = math.radians(3 if x < 0 else -5)
        simulate(o, 55, gravity=0.3, use_pressure=True, uniform_pressure_force=press, mass=0.02, tension_stiffness=40, compression_stiffness=30,
                 shear_stiffness=8, bending_stiffness=0.5, air_damping=1.5, gap=0.004)
        solid(o)


def curtain_form():
    """Gathered to 45 % at the top and falling 2.3 m."""
    H, Wc, gather, nx, ny = 2.3, 1.9, 0.86, 130, 60
    folds = 9
    o = grid("curtain", Wc, H, nx, ny, lambda u, v: (
        (u - 0.5) * gather + 0.012 * math.sin(v * 9 + u * 40),
        0.052 * math.sin(u * folds * 2 * math.pi + 0.5 * math.sin(u * 17)) * (0.75 + 0.25 * math.sin(u * 23)), 0.012 + v * H))
    group(o, "pin", [j * (nx + 1) + i for j in (ny - 1, ny) for i in range(nx + 1)])
    simulate(o, 60, vertex_group_mass="pin", mass=0.45, tension_stiffness=30, compression_stiffness=30, shear_stiffness=12, bending_stiffness=6,
             air_damping=1.5, gap=0.004)


def bed_form():
    """A corner of a bed: sheet, pillow, folded duvet and throw."""
    solid(box("ground", (4, 4, 0.1), (0, 0, -0.05), 0))
    solid(box("mattress", (1.5, 1.3, 0.26), (0, 0, 0.40), 0.06, 5))
    p = cushion("pillow", 0.62, seed=5)
    for v in p.data.vertices:
        v.co.z *= 0.72
    p.location, p.rotation_euler = (-0.28, 0.38, 0.70), (math.radians(-58), 0, math.radians(4))
    simulate(p, 55, gravity=0.6, use_pressure=True, uniform_pressure_force=6, mass=0.02, tension_stiffness=30, compression_stiffness=22,
             shear_stiffness=6, bending_stiffness=0.3, air_damping=1.5, gap=0.004)
    solid(p)
    d = grid("duvet", 2.0, 1.7, 90, 76, lambda u, v: ((u - 0.5) * 2.0, -0.45 + (v - 0.5) * 1.25, 0.575 + 0.015 * math.sin(u * 11 + v * 5) + 0.012 * math.sin(v * 23 + u * 7)))
    group(d, "pin", range(76 * 91, 77 * 91))                  # held under the pillow; loose cloth slides off a bed
    simulate(d, 60, gravity=0.7, vertex_group_mass="pin", mass=0.35, tension_stiffness=18, compression_stiffness=14, shear_stiffness=5, bending_stiffness=1.0, air_damping=1.2, gap=0.005)
    solid(d)
    t = grid("throw", 0.72, 1.5, 46, 96, lambda u, v: (0.34 + (u - 0.5) * 0.66 + 0.02 * math.sin(v * 9), -0.50 + (v - 0.5) * 1.35, 0.74 + 0.02 * math.sin(u * 14 + v * 3)))
    group(t, "pin", range(96 * 47, 97 * 47))
    simulate(t, 60, gravity=0.7, vertex_group_mass="pin", mass=0.35, tension_stiffness=15, compression_stiffness=15, shear_stiffness=5, bending_stiffness=2.5, air_damping=1.2, gap=0.005)


def hide():
    """Leather draped over a block's edge."""
    solid(box("ground", (2, 2, 0.1), (0, 0, -0.05), 0))
    solid(box("block", (0.52, 0.40, 0.22), (0, 0, 0.11), 0.012, 4))
    l = grid("leather", 0.62, 0.62, 52, 52, lambda u, v: (0.02 + (u - 0.5) * 0.62, -0.10 + (v - 0.5) * 0.62, 0.242 + 0.004 * math.sin(u * 9) * math.sin(v * 7)))
    group(l, "pin", range(52 * 53, 53 * 53))
    simulate(l, 60, vertex_group_mass="pin", mass=0.3, tension_stiffness=40, compression_stiffness=40, shear_stiffness=25, bending_stiffness=9, air_damping=1.0, gap=0.005)


def drape_form():
    """A square over a ball: the plainest test of a cloth."""
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.22, segments=48, ring_count=24, location=(0, 0, 0.42))
    sph = solid(bpy.context.object)
    sph.name = "ball"
    o = grid("drape", 1.0, 1.0, 76, 76, lambda u, v: ((u - 0.5) * 1.0, (v - 0.5) * 1.0, 0.66 + 0.003 * math.sin(u * 13 + v * 9)))
    simulate(o, 80, mass=0.35, tension_stiffness=18, compression_stiffness=16, shear_stiffness=6, bending_stiffness=1.4, air_damping=1.0, gap=0.005)


MAKE = dict(seat=seat, curtain=curtain_form, bed=bed_form, hide=hide, drape=drape_form)


def forms(which):
    FORMS.mkdir(parents=True, exist_ok=True)
    for k in which:
        clear()
        MAKE[k]()
        for o in list(bpy.context.scene.objects):
            o.modifiers.clear()
        bpy.ops.wm.save_as_mainfile(filepath=str(FORMS / f"{k}.blend"), compress=True)


# ---------------------------------------------------------------- pictures

def material(name, lib=None):
    m = bpy.data.materials.get(name)
    if not m:
        with bpy.data.libraries.load(str(lib or LIB), link=True) as (a, b):
            b.materials = [name]
        m = b.materials[0]
    return m


def bring(form, names):
    with bpy.data.libraries.load(str(FORMS / f"{form}.blend")) as (a, b):
        b.objects = list(names)
    for o in b.objects:
        bpy.context.scene.collection.objects.link(o)
    return {o.name.split(".")[0]: o for o in b.objects}


def finish_cloth(o, mat, thick=0.0012, level=1):
    o.data.materials.clear()
    o.data.materials.append(material(mat))
    if thick:
        s = o.modifiers.new("thick", "SOLIDIFY")
        s.thickness, s.offset = thick, 0
    if level:
        m = o.modifiers.new("fine", "SUBSURF")
        m.levels = m.render_levels = level


def area(name, loc, look, size, watts, k=2700, spread=180):
    d = bpy.data.lights.new(name, "AREA")
    d.shape, d.size, d.energy, d.spread = "DISK", size, watts, math.radians(spread)
    d.use_temperature, d.temperature = True, k
    o = add(name, d)
    o.location = loc
    o.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return o


def camera(loc, look, lens=50, fstop=None, focus=None):
    c = bpy.data.cameras.new("cam")
    c.lens = lens
    o = add("cam", c)
    o.location = loc
    o.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    if fstop:
        c.dof.use_dof = True
        c.dof.aperture_fstop = fstop
        c.dof.focus_distance = (Vector(focus or look) - Vector(loc)).length
    bpy.context.scene.camera = o


def simple(name, hexa, rough=0.7):
    m = bpy.data.materials.new(name)
    p = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    p.inputs["Base Color"].default_value = fabrics.srgb(hexa)
    p.inputs["Roughness"].default_value = rough
    return m


def studio(world=0.03, wall="#D8CDBB", floor="#B9AA92", wall_y=1.2, exposure=1.3):
    w = bpy.data.worlds.new("w")
    bpy.context.scene.world = w
    bpy.context.scene["exposure"] = exposure
    if w.node_tree is None:
        w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (0.9, 0.78, 0.62, 1)
    bg.inputs[1].default_value = world
    f = box("floor", (14, 14, 0.1), (0, 0, -0.05), 0)
    f.data.materials.append(simple("floor", floor, 0.45))
    if wall:
        b = box("wall", (14, 0.1, 4), (0, wall_y + 0.05, 2), 0)
        b.data.materials.append(simple("wall", wall, 0.9))


def shot(name, samples, width, out):
    clear()
    sc = bpy.context.scene
    SHOTS[name]()
    r = sc.render
    r.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "OPTIX"
    sc.cycles.device = "GPU"
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.015
    sc.cycles.use_denoising = True
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    sc.cycles.max_bounces = 10
    sc.cycles.transmission_bounces = 8
    asp = sc.get("aspect", 1.25)
    r.resolution_x, r.resolution_y = width, int(width / asp)
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Base Contrast"
    sc.view_settings.use_white_balance = True                   # the same camera as the hotel's, set for warm light
    sc.view_settings.white_balance_temperature = sc.get("balance", 3700)
    sc.view_settings.exposure = sc.get("exposure", 1.3)
    out.mkdir(parents=True, exist_ok=True)
    r.filepath = str(out / f"{name}.png")
    r.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True)
    print("WROTE", r.filepath, flush=True)


def warm_room(cx=0.0, key=26, fill=9, rim=9):
    area("key", (cx - 1.5, -1.5, 2.1), (cx, 0, 0.4), 0.55, key)
    area("fill", (cx + 1.9, -1.9, 1.7), (cx, 0, 0.4), 1.2, fill, 3000)
    area("rim", (cx + 1.0, 0.9, 2.2), (cx, 0, 0.5), 0.4, rim)


def mohair(close=False):
    f = bring("seat", ["seat", "seat_back", "cushion_a", "cushion_b"])
    for k, m in (("seat", "fabric_mohair_moss"), ("seat_back", "fabric_mohair_moss"), ("cushion_a", "fabric_mohair_rust"), ("cushion_b", "fabric_mohair_rust")):
        finish_cloth(f[k], m, 0, 1)
    studio()
    warm_room()
    if close:
        camera((0.05, -0.62, 0.72), (-0.10, 0.02, 0.58), 60, 5.6, (-0.08, -0.06, 0.56))
    else:
        camera((0.55, -1.75, 0.98), (0.0, 0.05, 0.50), 55)


def curtain(close=False):
    f = bring("curtain", ["curtain"])
    finish_cloth(f["curtain"], "fabric_linen_curtain", 0.0012, 1)
    studio(0.02, wall=None, exposure=0.5)
    win = box("window_wall", (6, 0.08, 4), (0, 0.55, 2), 0)
    win.data.materials.append(simple("wall", "#D8CDBB", 0.9))
    sky = area("dusk", (0.15, 0.48, 1.35), (0.15, -2, 1.2), 1.0, 26, 9000)
    sky.data.shape, sky.data.size, sky.data.size_y = "RECTANGLE", 0.9, 2.1
    area("lamp", (-1.1, -0.9, 1.35), (0, 0, 1.1), 0.25, 15)
    area("fill", (1.4, -2.2, 2.2), (0, 0, 1.2), 1.0, 12)
    if close:
        camera((0.10, -0.75, 1.30), (-0.02, 0, 1.22), 60)
    else:
        bpy.context.scene["aspect"] = 0.8
        camera((0.5, -3.2, 1.35), (0.0, 0, 1.12), 45)


def bed(close=False):
    f = bring("bed", ["mattress", "pillow", "duvet", "throw"])
    finish_cloth(f["mattress"], "fabric_cotton_bedding", 0)
    finish_cloth(f["pillow"], "fabric_cotton_bedding", 0)
    finish_cloth(f["duvet"], "fabric_cotton_bedding", 0.012)
    finish_cloth(f["throw"], "fabric_wool_throw", 0.004)
    studio()
    warm_room(0, 24, 8, 10)
    if close:
        camera((0.55, -1.25, 0.95), (0.28, -0.45, 0.52), 60)
    else:
        camera((1.2, -2.3, 1.35), (0.0, -0.1, 0.48), 48)


def leather(close=False):
    f = bring("hide", ["block", "leather"])
    finish_cloth(f["leather"], "leather_saddle", 0.003, 1)
    f["block"].data.materials.append(simple("walnut", "#4A2F20", 0.5))
    studio(wall_y=0.9)
    warm_room(0, 16, 5, 9)
    camera((0.30, -0.62, 0.52), (0.02, -0.10, 0.20), 55) if close else camera((0.55, -1.15, 0.72), (0, -0.05, 0.14), 55)


def drape(mat):
    def go():
        f = bring("drape", ["drape"])
        finish_cloth(f["drape"], mat, 0.0015, 1)
        studio(wall_y=0.9)
        warm_room(0, 20, 7, 10)
        camera((0.45, -1.7, 0.95), (0, 0, 0.36), 55)
    return go


def laid(coll, back):
    with bpy.data.libraries.load(str(LIB), link=True) as (a, b):
        b.collections = [coll]
    o = bpy.data.objects.new(coll, None)
    o.instance_type, o.instance_collection = "COLLECTION", b.collections[0]
    bpy.context.scene.collection.objects.link(o)
    o.location = back
    return o


def stone(z):
    f = box("stone", (30, 30, 0.1), (0, 0, z - 0.05), 0)
    f.data.materials.append(simple("travertine", "#CFC2AC", 0.38))


def panel(name, size, loc, mat, tile):
    """A box in one of the hotel's hard materials at true scale. tile: metres one picture covers, across and up."""
    o = box(name, size, loc, 0.002, 1)
    for l in o.data.uv_layers.active.data:
        l.uv = (l.uv[0] * fabrics.TILE / tile[0], l.uv[1] * fabrics.TILE / tile[1])
    o.data.materials.append(material(mat, HARD))
    return o


def corridor():
    """The corridor and the start of the wing round the runner, plainly built, lit the way the hotel is. Layout coordinates."""
    sc = bpy.context.scene
    sc["exposure"] = 2.3
    b = fabrics.layout()["building"]
    (x0, x1), (y0, y1), wx0, wy1, top = b["corridor"]["x"], b["corridor"]["y"], b["wing"]["x"][0], b["wing"]["y"][1], b["ceiling_height"]
    w = bpy.data.worlds.new("w")
    sc.world = w
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value, bg.inputs[1].default_value = (0.9, 0.78, 0.62, 1), 0.02
    panel("stone", (x1 - x0, y1 - y0, 0.1), ((x0 + x1) / 2, 0, -0.054), "travertine_plain", (2.4, 1.2))
    panel("stone", (x1 - wx0, wy1 - y1, 0.1), ((wx0 + x1) / 2, (y1 + wy1) / 2, -0.054), "travertine_plain", (2.4, 1.2))
    walls = (((x1 - x0) / 2 + x0, y0 - 0.1, x1 - x0, 0.2), ((wx0 + x0) / 2, y1 + 0.1, wx0 - x0, 0.2), (x1 + 0.1, (y0 + wy1) / 2, 0.2, wy1 - y0),
             (wx0 - 0.1, (y1 + 0.2 + wy1) / 2, 0.2, wy1 - y1 - 0.2), ((wx0 + x1) / 2, wy1 + 0.1, x1 - wx0, 0.2), (x0 - 0.1, 0, 0.2, y1 - y0))
    for x, y, lx, ly in walls:
        panel("dado", (lx + 0.03, ly + 0.03, 1.05), (x, y, 0.525), "walnut_veneer", (1.2, 2.4))
        panel("skirting", (lx + 0.05, ly + 0.05, 0.12), (x, y, 0.06), "walnut_veneer", (2.4, 1.2))
        panel("plaster", (lx, ly, top - 1.05), (x, y, (top + 1.05) / 2), "plaster_ivory", (4, 4))
    panel("ceiling", (x1 - x0, wy1 - y0, 0.1), ((x0 + x1) / 2, (y0 + wy1) / 2, top + 0.05), "plaster_ivory", (4, 4))
    beams = [(x0 + 1.0 + 2.0 * i, 0) for i in range(8)] + [((wx0 + x1) / 2, 2.0 + 2.0 * i) for i in range(5)]
    for i, (x, y) in enumerate(beams):
        d = bpy.data.lights.new(f"beam{i}", "SPOT")
        d.energy, d.spot_size, d.spot_blend, d.shadow_soft_size = 60, math.radians(62), 0.9, 0.03
        d.use_temperature, d.temperature = True, 2700
        add(d.name, d).location = (x, y, top - 0.01)
        area(f"cove{i}", (x + (1 if y == 0 else 0), y + (0 if y == 0 else 1), top - 0.02), (x + (1 if y == 0 else 0), y + (0 if y == 0 else 1), 0), 1.4, 3.0)


def runner(kind):
    def go():
        sc = bpy.context.scene
        corridor()
        p = fabrics.runner_plan()
        cx, cy, h = p["cx"], p["cy"], p["h"]
        if kind in ("pile", "robot_pile"):
            sys.modules.pop("pile", None)
            import pile
            at = (cx - h - 1.0, cy + h) if kind == "pile" else (9.4, 0)
            pile.lay_runner(sc.collection, at, 1.3 if kind == "pile" else 2.4)
        else:
            laid("runner_fine", (0, 0, 0))
        if kind == "corner":
            camera((cx - 2.9, cy - 0.35, 1.55), (cx - 0.05, cy + 0.45, 0.0), 30)
        elif kind == "long":
            sc["aspect"] = 16 / 9
            camera((7.4, 0.0, 1.55), (22.0, 0.0, 0.55), 30)
        elif kind in ("robot", "robot_pile"):
            sc["aspect"] = 16 / 9
            camera((8.0, 0.1, 0.45), (12.0, 0.0, 0.05), 32, 11, (9.6, 0, 0))
        else:
            camera((cx - h - 1.50, cy + h + 0.20, 0.24), (cx - h - 1.05, cy + h - 0.06, 0.0), 42, 11)
    return go


def runner_laid(close=False):
    """A length of it on stone in plain daylight: the wool's own colour, and its edge."""
    sc = bpy.context.scene
    w = bpy.data.worlds.new("w")
    sc.world = w
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value, bg.inputs[1].default_value = (1, 1, 1, 1), 0.35
    sc["balance"], sc["exposure"] = 6500, 0.6
    p = fabrics.runner_plan()
    x, y = p["x0"] + 6.0, p["cy"] - p["h"]
    laid("runner_fine", (0, 0, 0))
    panel("stone", (12, 8, 0.1), (x, 0, -0.054), "travertine_plain", (2.4, 1.2))
    area("window", (x + 3.0, y - 1.6, 2.6), (x, y + 0.4, 0), 1.3, 190, 6500)
    if close:
        camera((x - 0.35, y - 0.42, 0.42), (x + 0.02, y + 0.09, 0.0), 50, 11)
    else:
        camera((x - 1.5, y - 0.75, 1.50), (x + 0.45, y + 0.55, 0.0), 32)


def rug(kind):
    def go():
        sc = bpy.context.scene
        w = bpy.data.worlds.new("w"); sc.world = w
        bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
        bg.inputs[0].default_value, bg.inputs[1].default_value = (0.9, 0.78, 0.62, 1), 0.06
        laid("rug_lobby_fine", (0, 0, 0))
        stone(0)
        area("a", (-1.3, 1.2, 2.7), (-1.0, 0.8, 0), 0.5, 46)
        area("b", (1.6, -1.2, 2.7), (1.2, -0.8, 0), 0.5, 46)
        if kind == "whole":
            sc["aspect"] = 1.5
            camera((0.6, -3.9, 2.3), (0.0, -0.1, 0.0), 35)
        elif kind == "corner":
            camera((2.65, -2.15, 0.85), (1.45, -0.95, 0.0), 40)
        else:
            camera((1.9, -1.55, 0.30), (1.62, -1.12, 0.0), 50, 8)
    return go


def lamp(lit=True):
    """Drum shade on brass fittings with a warm bulb. The light is real; the shade only lets it through."""
    studio(0.015, wall_y=0.42, exposure=0.3)
    t = box("table", (1.2, 0.5, 0.05), (0, 0.10, 0.60), 0.006)
    t.data.materials.append(simple("walnut", "#4A2F20", 0.45))
    R0, R1, H, z0 = 0.165, 0.135, 0.23, 0.98
    n, m = 128, 24
    V = []
    for j in range(m + 1):
        r = R0 + (R1 - R0) * j / m
        V += [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), z0 + H * j / m) for i in range(n)]
    F, U = [], []
    for j in range(m):
        for i in range(n):
            F.append([j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i])
            c = 2 * math.pi * 0.15 / fabrics.TILE
            U += [(a / n * c, b / m * H / fabrics.TILE) for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]
    me = bpy.data.meshes.new("shade")
    me.from_pydata(V, [], F)
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", [c for p in U for c in p])
    me.polygons.foreach_set("use_smooth", [True] * len(F))
    s = add("shade", me)
    s.data.materials.append(material("fabric_lampshade_linen"))
    for z, r in ((z0, R0), (z0 + H, R1)):                    # folded linen edge, thicker, so darker
        bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=0.0016, major_segments=128, minor_segments=8, location=(0, 0, z))
        t_ = bpy.context.object
        t_.scale.z = 3.2
        t_.data.materials.append(simple("hem", "#CDBE9F", 0.9))
        for q in t_.data.polygons:
            q.use_smooth = True
    brass = simple("brass", "#A88452", 0.32)
    next(q for q in brass.node_tree.nodes if q.type == "BSDF_PRINCIPLED").inputs["Metallic"].default_value = 1
    bpy.ops.mesh.primitive_cylinder_add(radius=0.007, depth=0.40, location=(0, 0, 0.82), vertices=32)
    bpy.context.object.data.materials.append(brass)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.07, depth=0.018, location=(0, 0, 0.634), vertices=96)
    b = bpy.context.object
    b.modifiers.new("b", "BEVEL").width = 0.004
    b.data.materials.append(brass)
    bulb = bpy.data.lights.new("bulb", "POINT")
    bulb.energy, bulb.shadow_soft_size = 3.2, 0.028
    bulb.use_temperature, bulb.temperature = True, 2700
    add("bulb", bulb).location = (0, 0, z0 + 0.11)
    area("fill", (0.8, -1.8, 1.9), (0, 0, 0.9), 0.9, 3.0)
    camera((0.30, -1.05, 1.02), (0, 0, 0.98), 50)


SHOTS = dict(mohair=mohair, mohair_close=lambda: mohair(True), curtain=curtain, curtain_close=lambda: curtain(True), bed=bed, bed_close=lambda: bed(True),
             leather=leather, leather_close=lambda: leather(True), lamp=lamp, runner_corner=runner("corner"), runner_long=runner("long"), runner_edge=runner("edge"), runner_robot=runner("robot"),
             runner_laid=runner_laid, runner_laid_close=lambda: runner_laid(True), runner_pile=runner("pile"), runner_robot_pile=runner("robot_pile"),
             rug_whole=rug("whole"), rug_corner=rug("corner"), rug_close=rug("close"))
for q in ("fabric_mohair_rust", "fabric_mohair_moss", "fabric_linen_curtain", "fabric_wool_throw", "fabric_cotton_bedding", "leather_saddle"):
    SHOTS["drape_" + q.split("_", 1)[1]] = drape(q)

if __name__ == "__main__":
    a = sys.argv[sys.argv.index("--") + 1:]
    out = RENDERS
    if "--out" in a:
        i = a.index("--out")
        out = Path(a[i + 1]).resolve()
        del a[i:i + 2]
    if a[0] == "forms":
        forms(a[1].split(",") if len(a) > 1 else MAKE)
    else:
        for nm in a[1].split(","):
            shot(nm, int(a[2]) if len(a) > 2 else 64, int(a[3]) if len(a) > 3 else 1000, out)
