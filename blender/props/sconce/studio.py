"""A closed length of the hotel's corridor to see the sconce in, with a camera set for lamplight."""
import math

import bpy

import looks

LAMP_Z = 1.72                         # the lamp's origin above the floor
Z0, Z1, WIDE, LONG = -LAMP_Z, 2.80 - LAMP_Z, 2.42, 4.0
EXPOSURE, WHITE, FILL = 2.4, 3500, .8
COVE_REACHES = .6                     # part of the cove's light that comes down into the corridor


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


def camera_colours(scene, exposure=EXPOSURE, white=WHITE):
    """Close to the hotel's camera in blender/world/assemble.py. The tint matters: Blender's own default of 10 suits daylight and turns lamplight pink."""
    v = scene.view_settings
    v.view_transform, v.look, v.exposure = "AgX", "AgX - Medium High Contrast", exposure
    v.use_white_balance, v.white_balance_temperature, v.white_balance_tint = True, white, -8


def _panel(stage, name, corners, finish, grain="Z", offset=(0, 0)):
    me = bpy.data.meshes.new(name)
    me.from_pydata(corners, [], [(0, 1, 2, 3)])
    o = bpy.data.objects.new(name, me)
    stage.objects.link(o)
    if isinstance(finish, str):
        looks.hm.assign(o, finish)
        looks.hm.uv_metres(o, grain, offset)
        return
    m = bpy.data.materials.new(name)
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (*finish, 1), .9
    me.materials.append(m)


def room(scene, show="sconce_fine", fill=FILL, lit=True):
    """Two plaster walls over a walnut dado, two more sconces on the wall opposite, and a low light from the ceiling cove.
    fill: 1 is about what the cove gives in the hotel."""
    for q in ("sconce", "sconce_fine"):
        bpy.data.collections[q].hide_render = q != show
    bpy.data.collections["sconce_light"].hide_render = not lit
    stage = bpy.data.collections.new("stage")
    scene.collection.children.link(stage)
    for name, y, k in (("wall", 0, 1), ("opposite", -WIDE, -1)):
        ends = (-LONG * k, LONG * k)
        for part, finish, lo, hi, off in (("", "plaster_ivory", Z0, Z1, 0), ("_dado", "walnut_veneer", Z0, Z0 + 1.05, -.010 * k)):
            _panel(stage, name + part, [(ends[0], y + off, lo), (ends[1], y + off, lo), (ends[1], y + off, hi), (ends[0], y + off, hi)], finish, offset=(1.7, 2.3))
    _panel(stage, "floor", [(-LONG, -WIDE, Z0), (LONG, -WIDE, Z0), (LONG, 0, Z0), (-LONG, 0, Z0)], (.012, .035, .022))
    _panel(stage, "ceiling", [(-LONG, 0, Z1), (LONG, 0, Z1), (LONG, -WIDE, Z1), (-LONG, -WIDE, Z1)], (.72, .66, .56))
    for name, x in (("end_a", -LONG), ("end_b", LONG)):
        _panel(stage, name, [(x, -WIDE, Z0), (x, 0, Z0), (x, 0, Z1), (x, -WIDE, Z1)], (.55, .47, .36))
    for q, x in enumerate((-1.55, 2.6)):
        for part in (show, "sconce_light"):
            o = bpy.data.objects.new(f"other_{part}_{q}", None)
            o.instance_type, o.instance_collection = "COLLECTION", bpy.data.collections[part]
            o.location, o.rotation_euler, o.hide_render = (x, -WIDE, 0), (0, 0, math.pi), not lit
            stage.objects.link(o)
    d = bpy.data.lights.new("cove", "AREA")
    d.shape, d.size, d.size_y, d.color = "RECTANGLE", 2 * LONG - .4, 1.5, looks.warm(2700)
    d.energy = looks.lights.COVE_LM_PER_M * 2 * d.size * COVE_REACHES * looks.lights.PER_LUMEN * fill
    o = bpy.data.objects.new("cove", d)
    o.location = (0, -WIDE / 2, Z1 - .01)
    stage.objects.link(o)
    scene.world = bpy.data.worlds.new("dark")
    next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND").inputs["Strength"].default_value = 0
    return stage
