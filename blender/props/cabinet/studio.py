"""A closed length of the hotel's corridor to photograph furniture in, with the hotel's own camera and lamps. The wall is at y = 0."""
import math
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

import kit

sys.path.append(str(kit.ROOT / "blender/world"))
import lights  # noqa: E402       the hotel's own table of lamps and its camera
from design import (CAP, CAP_Z, CEILING, FLUTE_DEEP, FLUTE_GAP, FLUTE_PITCH, FLUTE_STEPS, PLASTER_D, RAILING, RUNNER_HALF, SKIRTING, STONE_Z)  # noqa: E402

FABRICS = kit.ROOT / "assets/props/materials_fabric/materials_fabric.blend"
WIDE, LONG, EXPOSURE = 2.4, 3.6, 2.8            # corridor width, half its length here, and the hotel camera's exposure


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


def camera_colours(scene, exposure=EXPOSURE):
    v = scene.view_settings
    v.view_transform, v.look, v.exposure = "AgX", "AgX - Medium High Contrast", exposure
    v.use_white_balance, v.white_balance_temperature, v.white_balance_tint = True, lights.CAMERA_WHITE, lights.CAMERA_TINT


def quality(scene, samples):
    graphics_card(scene)
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.samples, c.use_adaptive_sampling, c.adaptive_threshold, c.use_denoising = samples, True, .01, True
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transparent_max_bounces = 14, 10, 6, 16
    c.sample_clamp_indirect = 8


def bring(blend, *names):
    """Links collections from another prop's file."""
    with bpy.data.libraries.load(str(kit.ROOT / blend), link=True) as (src, dst):
        dst.collections = [n for n in names if n in src.collections]
    return {c.name: c for c in dst.collections}


def place(parent, coll, at, yaw=0.0):
    o = bpy.data.objects.new(coll.name + "_here", None)
    o.instance_type, o.instance_collection = "COLLECTION", coll
    o.matrix_world = Matrix.Translation(at) @ Matrix.Rotation(math.radians(yaw), 4, "Z")
    parent.objects.link(o)
    return o


def _flat(stage, name, corners, material, uv):
    s = kit.Skin(name, False)
    s.cap(corners, uv)
    return s.make(name, stage, [material], weigh=False)


def _along(stage, name, profile, material):
    """A moulding along the wall; profile of (distance in front of the wall, height)."""
    s, run = kit.Skin(name, False), 0.0
    run = np.concatenate([[0], np.cumsum([math.dist(p, q) for p, q in zip(profile, profile[1:])])])
    s.rings([[(x, -d, z) for d, z in profile] for x in (LONG, -LONG)], [[(r, x) for r in run] for x in (LONG, -LONG)], closed=False)
    return s.make(name, stage, [material], 30)


def room(scene, lit=True):
    """The hotel's wall: skirting, fluted walnut, brass rail and plaster, a sconce, the runner, the cove and its spots."""
    stage = bpy.data.collections.new("stage")
    scene.collection.children.link(stage)
    m = lambda n: kit.hm.load(n)[n]
    s, n = kit.Skin("flutes", False), round(2 * LONG / FLUTE_PITCH)
    pts = [(-LONG, FLUTE_DEEP)]
    for i in range(n):
        c, half = -LONG + (i + .5) * FLUTE_PITCH, (FLUTE_PITCH - FLUTE_GAP) / 2
        pts += [(c - half * math.cos(math.pi * k / FLUTE_STEPS), FLUTE_DEEP * (1 - math.sin(math.pi * k / FLUTE_STEPS))) for k in range(FLUTE_STEPS + 1)]
    pts = np.array(pts + [(LONG, FLUTE_DEEP)])
    run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    s.rings([[(x, y, z) for x, y in pts] for z in (.112, CAP_Z + .002)], [[(u, z) for u in run] for z in (.112, CAP_Z)], closed=False)
    s.make("flutes", stage, [m("walnut_flute")], 44, weigh=False)
    _along(stage, "skirting", SKIRTING, m("walnut_solid")), _along(stage, "cap", CAP, m("walnut_solid")), _along(stage, "metal_rail", RAILING, m("brass_aged"))
    back, top = -PLASTER_D, CEILING
    _flat(stage, "wall", [(-LONG, back, 1.04), (LONG, back, 1.04), (LONG, back, top), (-LONG, back, top)], m("plaster_ivory"),
          [(-LONG, 1), (LONG, 1), (LONG, top), (-LONG, top)])
    _flat(stage, "opposite", [(LONG, -WIDE, 1.05), (-LONG, -WIDE, 1.05), (-LONG, -WIDE, top), (LONG, -WIDE, top)], m("plaster_ivory"),
          [(-LONG, 1), (LONG, 1), (LONG, top), (-LONG, top)])
    _flat(stage, "opposite_dado", [(LONG, -WIDE, 0), (-LONG, -WIDE, 0), (-LONG, -WIDE, 1.05), (LONG, -WIDE, 1.05)], m("walnut_veneer"),
          [(-LONG, 0), (LONG, 0), (LONG, 1.05), (-LONG, 1.05)])
    _flat(stage, "ceiling", [(-LONG, back, top), (LONG, back, top), (LONG, -WIDE, top), (-LONG, -WIDE, top)], m("plaster_ivory"),
          [(-LONG, 0), (LONG, 0), (LONG, -WIDE), (-LONG, -WIDE)])
    for x in (-LONG, LONG):
        _flat(stage, "end", [(x, -WIDE, 0), (x, back, 0), (x, back, top), (x, -WIDE, top)], m("plaster_ivory"), [(0, 0), (WIDE, 0), (WIDE, top), (0, top)])
    _flat(stage, "floor", [(-LONG, -WIDE, STONE_Z), (LONG, -WIDE, STONE_Z), (LONG, .02, STONE_Z), (-LONG, .02, STONE_Z)], m("travertine_plain"),
          [(-LONG, .1), (LONG, .1), (LONG, .1 + WIDE), (-LONG, .1 + WIDE)])
    with bpy.data.libraries.load(str(FABRICS), link=True) as (_, dst):
        dst.materials = ["fabric_runner_strip"]
    y0, y1 = -WIDE / 2 - RUNNER_HALF, -WIDE / 2 + RUNNER_HALF
    _flat(stage, "runner", [(-LONG, y0, 0), (LONG, y0, 0), (LONG, y1, 0), (-LONG, y1, 0)], dst.materials[0],
          [(0, 2 * LONG / 1.8), (0, 0), (1, 0), (1, 2 * LONG / 1.8)])
    if lit:
        got = bring("assets/props/sconce/sconce.blend", "sconce_fine")
        for at, yaw in (((1.62, back, 1.72), 0), ((-1.8, -WIDE, 1.72), 180)):
            o = place(stage, got["sconce_fine"], at, yaw)
            lights.bulb(stage, "sconce", o.matrix_world @ Vector((0, -.070, .048)), lights.LUMENS["sconce"], .015)
        for x in (-2.2, 0.0, 2.2):
            lights.spot(stage, "beam", (x, -WIDE / 2, top - .01), (x, -WIDE / 2, 0), lights.LUMENS["beam"], 46, 1.0)
        cove = lights.strip(stage, "cove", Matrix.Translation((0, -WIDE / 2, top - .02)), 2 * LONG - .4, 1.5, lights.COVE_LM_PER_M * 3 * 2 * LONG * .8)        # three metres of strip to a metre of ceiling
        lights.spot(stage, "picture", (0, -.17, top - .01), (0, back, 1.55), lights.LUMENS["picture_spot"], 34, .8)
        cove.data.spread, cove.visible_camera, cove.visible_glossy = math.pi, False, False
    scene.world = bpy.data.worlds.new("dark")
    next(q for q in scene.world.node_tree.nodes if q.type == "BACKGROUND").inputs["Strength"].default_value = 0
    return stage


def photograph(scene, stage, views, names, size, folder, prefix=""):
    """view: point looked at, distance, turn to the right, height angle, lens, width / height, stop"""
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.sensor_width, cam.data.sensor_fit, cam.data.clip_start = 36, "HORIZONTAL", .01
    stage.objects.link(cam)
    scene.camera = cam
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        at, dist, turn, tilt, lens, shape, stop = views[name]
        tu, ti, at = math.radians(turn), math.radians(tilt), Vector(at)
        eye = at + dist * Vector((math.sin(tu) * math.cos(ti), -math.cos(tu) * math.cos(ti), math.sin(ti)))
        cam.location, cam.rotation_euler = eye, (at - eye).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        cam.data.dof.use_dof, cam.data.dof.focus_distance, cam.data.dof.aperture_fstop = True, dist, stop
        scene.render.resolution_x, scene.render.resolution_y = (size, round(size / shape)) if shape >= 1 else (round(size * shape), size)
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(folder / f"{prefix}{name}.png")
        bpy.ops.render.render(write_still=True)
        print("WROTE", scene.render.filepath)
