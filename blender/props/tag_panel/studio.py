"""A plain plaster room of the corridor's size to photograph small fittings in, with the hotel's camera colours and cove light."""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit  # noqa: E402

WIDE, LONG, HIGH = 2.4, 3.0, kit.CFG["building"]["ceiling_height"]
COVE = 1.7              # part of the cove's light that comes down into the corridor


def graphics_card(scene):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == kind
        if any(d.use for d in prefs.devices):
            scene.cycles.device = "GPU"
            return


def quality(scene, samples):
    scene.render.engine = "CYCLES"
    graphics_card(scene)
    c = scene.cycles
    c.samples, c.use_adaptive_sampling, c.adaptive_threshold, c.use_denoising = samples, True, .01, True
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.sample_clamp_indirect = 12, 8, 6, 6
    c.caustics_reflective = c.caustics_refractive = False


def colours(scene, exposure=2.8):
    """The same camera settings as blender/world/assemble.py."""
    v = scene.view_settings
    v.view_transform, v.look, v.exposure = "AgX", "AgX - Medium High Contrast", exposure
    v.use_white_balance, v.white_balance_temperature, v.white_balance_tint = True, kit.lights.CAMERA_WHITE, kit.lights.CAMERA_TINT


def panel(stage, name, corners, finish, grain="Z", offset=(1.7, 2.3), holes=()):
    """A flat piece of wall, floor or ceiling. holes: (x, y, radius) in a level piece."""
    if holes:
        import bmesh
        me, b = bpy.data.meshes.new(name), bmesh.new()
        loops = [corners] + [[(x + r * math.cos(k * math.pi / 32), y + r * math.sin(k * math.pi / 32), corners[0][2]) for k in range(64)] for x, y, r in holes]
        edges = []
        for lp in loops:
            v = [b.verts.new(p) for p in lp]
            edges += [b.edges.new((v[i], v[(i + 1) % len(v)])) for i in range(len(v))]
        bmesh.ops.triangle_fill(b, use_beauty=True, edges=edges)
        for f in b.faces:
            if f.normal.z > 0:
                f.normal_flip()
        b.to_mesh(me)
        b.free()
    else:
        me = bpy.data.meshes.new(name)
        me.from_pydata(corners, [], [(0, 1, 2, 3)])
    o = bpy.data.objects.new(name, me)
    stage.objects.link(o)
    if isinstance(finish, str):
        kit.hm.assign(o, finish)
        kit.hm.uv_metres(o, grain, offset)
    else:
        me.materials.append(kit.principled(name, finish, .9, .2)[0])
    return o


def room(scene, floor, holes=(), cove=1.0, overhead=False):
    """The wall at y = 0 is the plain plaster one. floor: height of the floor. Returns the collection it is in.
    overhead: the ceiling is what will be photographed, so it is lit from the coves at its sides and from the floor's own shine."""
    st = bpy.data.collections.new("stage")
    scene.collection.children.link(st)
    a, b, top = floor, floor + 1.05, floor + HIGH
    L, W = LONG, WIDE
    panel(st, "wall", [(-L, 0, a), (L, 0, a), (L, 0, top), (-L, 0, top)], "plaster_ivory")
    panel(st, "opposite", [(L, -W, b), (-L, -W, b), (-L, -W, top), (L, -W, top)], "plaster_ivory")
    panel(st, "dado", [(L, -W, a), (-L, -W, a), (-L, -W, b), (L, -W, b)], "walnut_veneer")
    for name, x, k in (("end_a", -L, 1), ("end_b", L, -1)):
        q = [(x, -W, a), (x, 0, a), (x, 0, top), (x, -W, top)]
        panel(st, name, q if k > 0 else q[::-1], "plaster_ivory")
    panel(st, "floor", [(-L, -W, a), (L, -W, a), (L, 0, a), (-L, 0, a)], (.11, .10, .07))          # runner and travertine together
    panel(st, "ceiling", [(-L, 0, top), (L, 0, top), (L, -W, top), (-L, -W, top)], "plaster_ivory", "X", holes=holes)
    lumens = kit.lights.COVE_LM_PER_M * 2 * 2 * L * COVE * cove
    if overhead:
        lamps = [(lumens * .5, 1.0, (0, -.06, top - .10), (math.radians(62), 0, 0)), (lumens * .5, 1.0, (0, -W + .06, top - .10), (math.radians(-62), 0, 0))]
        lamps += [(lumens * .30, 1.8, (0, -W / 2, a + .02), (math.pi, 0, 0))]
    else:
        lamps = [(lumens, 13.0, (0, -W / 2, top - .02), (0, 0, 0))]
    for i, (lm, deep, at, turn) in enumerate(lamps):
        d = bpy.data.lights.new("cove", "AREA")
        d.shape, d.size, d.size_y, d.color = "RECTANGLE", 2 * L - .6, deep / 10 if i < 2 else deep, kit.warm(2700)
        d.energy = lm * kit.lights.PER_LUMEN
        o = bpy.data.objects.new("cove", d)
        o.location, o.rotation_euler, o.visible_camera = at, turn, False
        st.objects.link(o)
    scene.world = bpy.data.worlds.new("dark")
    next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND").inputs["Strength"].default_value = 0
    return st


def shoot(scene, stage, views, names, size, out, prefix="", exr=False):
    """views: name -> (point looked at, distance, turn to the right, tilt upwards, lens, width / height, stop)."""
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.sensor_width, cam.data.sensor_fit, cam.data.clip_start = 36, "HORIZONTAL", .01
    stage.objects.link(cam)
    scene.camera = cam
    Path(out).mkdir(parents=True, exist_ok=True)
    for name in names:
        at, dist, turn, tilt, lens, shape, stop = views[name]
        tu, ti, at = math.radians(turn), math.radians(tilt), Vector(at)
        eye = at + dist * Vector((math.sin(tu) * math.cos(ti), -math.cos(tu) * math.cos(ti), math.sin(ti)))
        cam.location, cam.rotation_euler = eye, (at - eye).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        cam.data.dof.use_dof, cam.data.dof.focus_distance, cam.data.dof.aperture_fstop = True, dist, stop
        scene.render.resolution_x, scene.render.resolution_y = (size, round(size / shape)) if shape >= 1 else (round(size * shape), size)
        f = scene.render.image_settings
        f.file_format, f.color_mode = "PNG", "RGB"
        scene.render.filepath = str(Path(out).resolve() / f"{prefix}{name}.png")
        bpy.ops.render.render(write_still=True)
        print("WROTE", scene.render.filepath)
        if exr:
            f.file_format = "OPEN_EXR"
            bpy.data.images["Render Result"].save_render(scene.render.filepath[:-4] + ".exr")
