"""Sets for looking at Wren: a plain studio, and a simple corridor with the layout's own dimensions."""
import json
import math
import subprocess

import bpy
import numpy as np

from materials import FABRIC, HARD, Mat, srgb
from shapes import Geo, Plane, loft, panel, rect, tube, lathe
from wren import CASTER, ROOT, WHEEL


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "OPTIX"
    p.get_devices_for_type("OPTIX")
    for d in p.devices:
        d.use = d.type == "OPTIX"
    s.cycles.device = "GPU"
    s.cycles.use_denoising = True
    s.cycles.denoiser = "OPENIMAGEDENOISE"
    s.cycles.max_bounces = 10
    s.cycles.transmission_bounces = 10
    s.cycles.sample_clamp_indirect = 6.0
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Medium High Contrast"
    s.render.image_settings.file_format = "PNG"
    w = bpy.data.worlds.new("w"); s.world = w; w.use_nodes = True
    return s


def world(colour, strength):
    b = next(n for n in bpy.context.scene.world.node_tree.nodes if n.type == "BACKGROUND")
    b.inputs[0].default_value, b.inputs[1].default_value = (*colour, 1), strength


def area(name, loc, target, size, power, colour=(1, 0.9, 0.78), size_y=None):
    d = bpy.data.lights.new(name, "AREA")
    d.energy, d.color, d.size = power, colour, size
    if size_y:
        d.shape, d.size_y = "RECTANGLE", size_y
    o = bpy.data.objects.new(name, d)
    bpy.context.scene.collection.objects.link(o)
    o.location = loc
    look(o, target)
    return o


def look(o, target):
    from mathutils import Vector
    o.rotation_euler = (Vector(target) - Vector(o.location)).to_track_quat("-Z", "Y").to_euler()


def camera(eye, target, lens=50, fstop=None, name="cam", hfov=None):
    c = bpy.data.cameras.new(name)
    c.lens, c.clip_start = lens, 0.01
    if hfov:
        c.sensor_fit, c.angle = "HORIZONTAL", math.radians(hfov)
    o = bpy.data.objects.new(name, c)
    bpy.context.scene.collection.objects.link(o)
    o.location = eye
    look(o, target)
    if fstop:
        c.dof.use_dof, c.dof.aperture_fstop = True, fstop
        c.dof.focus_distance = math.dist(eye, target)
    bpy.context.scene.camera = o
    return o


def shoot(path, w=1400, h=1000, samples=160):
    s = bpy.context.scene
    s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = w, h, 100
    s.cycles.samples = samples
    s.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    print("rendered", path)


def studio():
    Mat("sweep").set(Base_Color=srgb("#B9AE9D"), Roughness=0.7)
    g = Geo()
    p = [(3.0, 0.0), (-0.9, 0.0)] + [(-0.9 - 0.8 * math.sin(a), 0.8 - 0.8 * math.cos(a)) for a in np.linspace(0, math.pi / 2, 16)] + [(-1.7, 3.0)]
    v = np.array([(x, y, z) for x, z in p for y in (-4, 4)], float)
    t = np.gradient(np.array(p), axis=0)
    n = np.repeat(np.column_stack([-t[:, 1], np.zeros(len(p)), t[:, 0]]), 2, 0) * -1
    g.add(v, n, v[:, :2], [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(p) - 1)], "sweep")
    o = g.to_object("sweep")
    world((0.95, 0.9, 0.85), 0.25)
    area("key", (1.6, 1.9, 2.0), (0, 0, 0.3), 1.2, 60)
    area("rim", (-1.2, -1.8, 1.7), (0, 0, 0.3), 0.7, 42, (1, 0.86, 0.7))
    area("fill", (2.4, -1.4, 0.9), (0, 0, 0.3), 1.6, 14, (0.85, 0.92, 1.0))
    area("top", (0.2, 0, 2.6), (0, 0, 0), 1.6, 26, size_y=0.6)
    return o


def corridor(length=(-2.6, 4.6)):
    """One wall and floor of the main corridor. Local x runs along the corridor, the wall stands at y = +half width."""
    lay = json.loads(subprocess.run(["python3", "-c", "import sys, json; sys.path.insert(0, 'tools'); from layout import load; print(json.dumps(load()))"],
                                    cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    half, height = lay["building"]["corridor"]["y"][1], lay["building"]["ceiling_height"]
    x0, x1 = length
    d = HARD / "black_walnut_veneer_02"
    m = Mat("wall_walnut").set(Coat_Weight=0.15, Coat_Roughness=0.3)
    v = m.coords(1.1, math.pi / 2)
    m.base(m.multiply(m.image(d / "black_walnut_veneer_02_diff_4k.jpg", v, False), (0.30, 0.21, 0.16, 1)))
    m.link(m.range(m.image(d / "black_walnut_veneer_02_rough_4k.jpg", v), 0.35, 0.6), m.b.inputs["Roughness"])
    m = Mat("plaster").set(Base_Color=srgb("#E3D9C6"), Roughness=0.85)
    m.bump(m.noise(7, 6), 0.0025, 0.35)
    m = Mat("carpet").set(Roughness=1.0, Sheen_Weight=0.35)
    k = m.node("ShaderNodeMix", data_type="RGBA"); c = [i for i in k.inputs if i.type == "RGBA"]
    c[0].default_value, c[1].default_value = srgb("#1A322A"), srgb("#2C4B3E")
    m.link(m.range(m.noise(260, 4), 0, 1, 0.35, 0.65), k.inputs[0]); m.base(next(o for o in k.outputs if o.type == "RGBA"))
    m.bump(m.noise(620, 3), 0.003, 0.9)
    Mat("ochre").set(Base_Color=srgb("#B98A3E"), Roughness=1.0)
    m = Mat("stone").set(Roughness=0.32)
    v = m.coords(1.6)
    m.base(m.image(HARD / "Travertine009/Travertine009_4K-JPG_Color.jpg", v, False))
    g = Geo()
    # fluted panelling with its real depth, a skirting and a brass rail
    pitch, dep, per = 0.030, 0.007, 8
    n = int((x1 - x0) / pitch)
    ph = np.arange(n * per + 1) / per
    xs = x0 + ph * pitch
    f = ph % 1
    ys = half + dep - dep * np.sqrt(np.clip(1 - (2 * f - 1) ** 2 * 0.97, 0, 1))
    sl = np.clip(np.gradient(ys, xs), -2, 2)
    V = np.vstack([np.column_stack([xs, ys, np.full(len(xs), z)]) for z in (0.10, 1.05)])
    N = np.tile(np.column_stack([sl, -np.ones(len(xs)), np.zeros(len(xs))]), (2, 1))
    k = len(xs)
    g.add(V, N, V[:, [0, 2]], [(j, j + 1, k + j + 1, k + j) for j in range(k - 1)], "wall_walnut")
    wall = lambda y, a, b, mat, d=0.02, fl=0.002: panel(g, Plane((0, y, 0), (1, 0, 0), (0, 0, 1)), rect(x0, x1, a, b, 0.0002, step=1, arc=1), fillet=fl, depth=d, grid=None, mat=mat)
    wall(half - 0.016, 0.0, 0.100, "wall_walnut", 0.03, 0.004)
    wall(half - 0.010, 1.050, 1.062, "metal_brass", 0.03, 0.002)
    wall(half + 0.004, 1.062, height, "plaster", 0.01)
    floor = lambda a, b, z, mat, fl=0.0005: panel(g, Plane((0, 0, z), (1, 0, 0), (0, 1, 0)), rect(x0, x1, a, b, 0.0002, step=1, arc=1), fillet=fl, depth=0.01, grid=None, mat=mat)
    run = half - 0.24
    floor(-run, run, 0.0, "carpet", 0.004)
    floor(run - 0.075, run - 0.055, 0.0006, "ochre")
    floor(-half, -run, -0.004, "stone"); floor(run, half, -0.004, "stone")
    o = g.to_object("corridor")
    world((0.9, 0.8, 0.7), 0.05)
    warm = (1.0, 0.70, 0.42)
    area("cove", ((x0 + x1) / 2, half - 0.35, height - 0.12), ((x0 + x1) / 2, half - 0.1, 0), 0.25, 60, warm, x1 - x0).rotation_euler[2] = math.pi / 2
    for x in (-1.3, 1.1, 3.4):
        s = bpy.data.lights.new("spot", "SPOT"); s.energy, s.color, s.spot_size, s.spot_blend, s.shadow_soft_size = 70, warm, 1.1, 0.8, 0.05
        q = bpy.data.objects.new("spot", s); q.location = (x, 0.15, height - 0.02); bpy.context.scene.collection.objects.link(q)
        look(q, (x, 0.25, 0))
    Mat("shade").set(Base_Color=srgb("#E9D9BC"), Roughness=0.8, Emission_Color=(*warm, 1), Emission_Strength=7.0)
    for x in (-0.95, 2.6):
        q = Geo()
        lathe(q, [(0.055, 1.56), (0.060, 1.56), (0.075, 1.80), (0.070, 1.80)], [0, 0.002, 0.002, 0], "shade", n=40, centre=(x, half - 0.11, 0))
        lathe(q, [(0.0, 1.49), (0.012, 1.50), (0.012, 1.60)], [0, 0.004, 0], "metal_brass", n=24, centre=(x, half - 0.11, 0))
        tube(q, [(x, half - 0.11, 1.51), (x, half - 0.05, 1.47), (x, half, 1.47)], 0.006, "metal_brass")
        q.to_object("sconce")
        l = bpy.data.lights.new("bulb", "POINT"); l.energy, l.color, l.shadow_soft_size = 16, warm, 0.05
        b = bpy.data.objects.new("bulb", l); b.location = (x, half - 0.11, 1.70); bpy.context.scene.collection.objects.link(b)
    return o


def hotel(path):
    """The hotel itself, from a file that blender/world/build.py made. Its light and exposure stay as they are."""
    bpy.ops.wm.open_mainfile(filepath=str(path))
    s = bpy.context.scene
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "OPTIX"
    p.get_devices_for_type("OPTIX")
    for d in p.devices:
        d.use = d.type == "OPTIX"
    s.render.engine, s.cycles.device = "CYCLES", "GPU"
    s.cycles.use_denoising, s.cycles.denoiser = True, "OPENIMAGEDENOISE"
    s.cycles.use_adaptive_sampling, s.cycles.adaptive_threshold = True, 0.012
    s.cycles.max_bounces, s.cycles.diffuse_bounces, s.cycles.sample_clamp_indirect, s.cycles.use_light_tree = 14, 8, 6.0, True
    s.render.image_settings.file_format = "PNG"


def place(parts, at=(0, 0, 0), yaw=0.0, prefix="wren_"):
    """Puts Wren in the scene, every part under one empty."""
    root = bpy.data.objects.new("wren", None)
    bpy.context.scene.collection.objects.link(root)
    out = {}
    for name, g in parts.items():
        if not g.count:
            continue
        spots = {"wheel": [(0, s * WHEEL["y"], WHEEL["radius"]) for s in (1, -1)], "caster": [(s * CASTER["x"], 0, CASTER["radius"]) for s in (1, -1)]}
        spots["metal_wheel"] = spots["wheel"]
        first = None
        for i, p in enumerate(spots.get(name, [(0, 0, 0)])):
            if first is None:
                o = first = g.to_object(prefix + name)
            else:
                o = bpy.data.objects.new(f"{prefix}{name}_{i}", first.data)
                bpy.context.scene.collection.objects.link(o)
            o.location, o.parent = p, root
        out[name] = first
    root.location, root.rotation_euler = at, (0, 0, yaw)
    return root, out
