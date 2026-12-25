"""Photographs each sample: three angles and a close-up, under one warm lamp and the light of a real hotel room.

    tools/render --blend assets/props/materials_hard/materials_hard.blend blender/props/materials_hard/render_samples.py \
        [--only NAME,NAME] [--views front,left,right,close] [--samples 96] [--size 1000] [--baked] [--out FOLDER]
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hotel_materials as hm  # noqa: E402
from surfaces import ROOT, SOURCES, SURFACES  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--only", default="")
ap.add_argument("--views", default="front,left,right,close")
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--size", type=int, default=1000)
ap.add_argument("--baked", action="store_true")
ap.add_argument("--adapt", type=float, default=.93, help="how far the camera adapts to the colour of the lamps, 0 to 1")
ap.add_argument("--out", default=str(ROOT / "generated/renders/materials_hard"))
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])

# For each sample: aim point, camera distance, (turn, tilt) for the front view, and the aim, distance, turn, tilt of the close-up
SHOTS = {
    "walnut_veneer": ((0, 0, .47), 2.25, (14, 6), ((-.21, -.03, .16), .42, 28, 22)),
    "walnut_flute": ((0, 0, .54), 2.5, (16, 5), ((.10, -.01, 1.0), .42, 30, 20)),
    "walnut_solid": ((0, -.02, .042), 1.05, (38, 20), ((.24, -.03, .045), .30, 48, 14)),
    "brass_aged": ((0, 0, .15), .85, (22, 12), ((0, -.03, .165), .26, 32, 18)),
    "plaster_ivory": ((0, 0, .52), 3.5, (20, 2), ((.25, -.02, .80), .8, 30, -4)),
    "travertine_slabs": ((0, -.02, 0), 4.6, (24, 34), ((.02, -.02, .02), .75, 25, 32)),
    "travertine_plain": ((0, 0, .015), 2.4, (28, 24), ((-.40, -.12, .02), .42, -24, 24)),
    "marble_green": ((0, -.19, .06), 1.55, (26, 26), ((.26, -.36, .08), .36, 34, 26)),
    "marble_green_bookmatch": ((0, -.19, .06), 2.75, (14, 34), ((0, -.33, .08), .62, 12, 36)),
    "lacquer_ivory": ((0, 0, .13), 1.35, (32, 18), ((-.13, -.12, .18), .36, -30, 18)),
    "glass_smoked": ((0, .02, .085), .95, (20, 14), ((.09, 0, .11), .33, 26, 16)),
    "steel_dark": ((0, -.03, .05), .52, (34, 24), ((0, -.02, .035), .22, 30, 34)),
    "rubber_black": ((0, 0, .075), .55, (36, 14), ((.0, -.01, .125), .20, 40, 24)),
}

# Dark side of the room for things that need raking light: how strong the surroundings are, 1 = normal
ROOM = {"plaster_ivory": .06}
KEY = {"plaster_ivory": (-1.45, -.30, -.02), "travertine_slabs": (-1.0, 1.0, .8), "travertine_plain": (-1.0, 1.0, .8)}
# Stops added for dark things and taken from pale ones, as a photographer would
LIFT = {"walnut_veneer": .5, "walnut_flute": .5, "walnut_solid": .5, "steel_dark": .8, "rubber_black": .8, "marble_green": .5,
        "marble_green_bookmatch": .5, "plaster_ivory": -.35, "travertine_slabs": -.2, "travertine_plain": -.2, "lacquer_ivory": -.35}

sc = bpy.context.scene
sc.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
for kind in ("OPTIX", "CUDA"):
    try:
        prefs.compute_device_type = kind
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == kind
        sc.cycles.device = "GPU"
        break
    except TypeError:
        continue
sc.cycles.samples, sc.cycles.use_denoising, sc.cycles.adaptive_threshold = a.samples, True, .015
sc.cycles.max_bounces, sc.cycles.transparent_max_bounces = 10, 12
sc.render.resolution_x = sc.render.resolution_y = a.size
sc.render.film_transparent = False
sc.view_settings.view_transform = "AgX"
sc.view_settings.look = "AgX - Medium High Contrast"
sc.render.image_settings.file_format = "PNG"
sc.render.use_persistent_data = True
sc.cycles.denoising_use_gpu = True

w = bpy.data.worlds.new("room")
sc.world = w
t = w.node_tree
t.nodes.clear()
env = t.nodes.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(str(SOURCES / "hotel_room_2k.hdr"))
bg, out = t.nodes.new("ShaderNodeBackground"), t.nodes.new("ShaderNodeOutputWorld")
mp, tc = t.nodes.new("ShaderNodeMapping"), t.nodes.new("ShaderNodeTexCoord")
mp.inputs["Rotation"].default_value[2] = math.radians(150)
bg.inputs[1].default_value = .55
for x, y in ((tc.outputs[0], mp.inputs[0]), (mp.outputs[0], env.inputs[0]), (env.outputs[0], bg.inputs[0]), (bg.outputs[0], out.inputs[0])):
    t.links.new(x, y)

# Paper sweep behind the sample
stage = bpy.data.collections.new("stage")
sc.collection.children.link(stage)
prof = [(-6, 0), (1.2, 0)] + [(1.2 + 1.0 * math.sin(math.radians(k)), 1.0 - math.cos(math.radians(k))) for k in range(6, 91, 6)] + [(2.2, 6)]
vs = [(x, y, z) for x in (-8, 8) for y, z in prof]
n = len(prof)
me = bpy.data.meshes.new("sweep")
me.from_pydata(vs, [], [(i, n + i, n + i + 1, i + 1) for i in range(n - 1)])
for p in me.polygons:
    p.use_smooth = True
paper = bpy.data.materials.new("paper")
pb = next(q for q in paper.node_tree.nodes if q.type == "BSDF_PRINCIPLED")
pb.inputs["Base Color"].default_value = (.17, .145, .12, 1)
pb.inputs["Roughness"].default_value = .8
me.materials.append(paper)
sweep = bpy.data.objects.new("sweep", me)
stage.objects.link(sweep)


def area(name, power, size, kelvin):
    l = bpy.data.lights.new(name, "AREA")
    l.energy, l.size, l.shape = power, size, "DISK"
    l.use_temperature, l.temperature = True, kelvin
    o = bpy.data.objects.new(name, l)
    stage.objects.link(o)
    return o


key, rim = area("key", 1, .5, 3200), area("rim", 1, .8, 4200)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.lens, cam.data.sensor_width = 70, 36
cam.data.clip_start = .01
stage.objects.link(cam)
sc.camera = cam


def aim(o, eye, at):
    o.location = eye
    o.rotation_euler = (Vector(at) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()


def read_card(at, towards):
    """Photograph an 18 % grey card and set the camera by it: white balance most of the way, exposure all the way."""
    me = bpy.data.meshes.new("card")
    me.from_pydata([(-.1, -.1, 0), (.1, -.1, 0), (.1, .1, 0), (-.1, .1, 0)], [], [(0, 1, 2, 3)])
    grey = bpy.data.materials.new("card")
    b = next(q for q in grey.node_tree.nodes if q.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (.18, .18, .18, 1), 1
    b.inputs["Specular IOR Level"].default_value = 0
    me.materials.append(grey)
    card = bpy.data.objects.new("card", me)
    stage.objects.link(card)
    card.location = at
    card.rotation_euler = Vector(towards).to_track_quat("Z", "Y").to_euler()
    aim(cam, Vector(at) + Vector(towards).normalized() * .4, at)
    cam.data.dof.use_dof = False
    r, f = sc.render, str(Path(bpy.app.tempdir) / "card.exr")
    keep = r.resolution_x, r.resolution_y, r.filepath, sc.cycles.samples
    r.resolution_x = r.resolution_y = 32
    r.image_settings.file_format, r.filepath, sc.cycles.samples = "OPEN_EXR", f, 256
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(f, check_existing=False)
    im.colorspace_settings.name = "Non-Color"
    px = list(im.pixels)
    c = [sum(px[i::4]) / (len(px) // 4) for i in range(3)]
    bpy.data.images.remove(im)
    r.resolution_x, r.resolution_y, r.filepath, sc.cycles.samples = keep
    r.image_settings.file_format = "PNG"
    bpy.data.objects.remove(card)
    lum = .2126 * c[0] + .7152 * c[1] + .0722 * c[2]
    v = sc.view_settings
    v.use_white_balance = True
    v.white_balance_whitepoint = [(q / lum) ** a.adapt for q in c]
    v.exposure = math.log2(.18 / lum)
    print(f"card {c[0]:.3f} {c[1]:.3f} {c[2]:.3f}  white {v.white_balance_temperature:.0f} K tint {v.white_balance_tint:.1f}  exposure {v.exposure:+.2f}")


def orbit(at, dist, turn, tilt):
    tu, ti = math.radians(turn), math.radians(tilt)
    return Vector(at) + dist * Vector((math.sin(tu) * math.cos(ti), -math.cos(tu) * math.cos(ti), math.sin(ti)))


samples = {c.name[7:]: c for c in bpy.data.collections if c.name.startswith("sample_")}
if a.baked:
    hm.to_baked([o for c in samples.values() for o in c.objects])
names = [q for q in a.only.split(",") if q] or list(SHOTS)
Path(a.out).mkdir(parents=True, exist_ok=True)
for name in names:
    for k, c in samples.items():
        c.hide_render = k != name
    off = samples[name].instance_offset
    at, dist, (turn, tilt), close = SHOTS[name]
    at = Vector(at) + off
    paper_off = min((o.matrix_world @ v.co).z for o in samples[name].objects for v in o.data.vertices)
    sweep.location = (off.x, .05 if at.z > .3 else 0, paper_off - .0003)
    k = dist / 1.4
    aim(key, at + Vector(KEY.get(name, (-1.15, -.75, 1.15))) * k, at)
    key.data.energy, key.data.size = 46 * k * k, .38 * k
    bg.inputs[1].default_value = .55 * ROOM.get(name, 1)
    aim(rim, at + Vector((1.3, .55, .9)) * k, at)
    rim.data.energy, rim.data.size = 16 * k * k, .8 * k
    for q in samples.values():
        q.hide_render = True
    read_card(at, orbit((0, 0, 0), 1, turn, tilt + 20))
    samples[name].hide_render = False
    sc.view_settings.exposure += LIFT.get(name, 0)
    for view in a.views.split(","):
        if view == "close":
            c_at, d, tu, ti = close
            c_at = Vector(c_at) + off
            aim(cam, orbit(c_at, d, tu, ti), c_at)
            cam.data.dof.use_dof = True
            cam.data.dof.focus_distance, cam.data.dof.aperture_fstop = d, 11
        else:
            tu = {"front": turn, "left": turn - 58, "right": turn + 28}[view]
            aim(cam, orbit(at, dist, tu, tilt + (8 if view == "right" else 0)), at)
            cam.data.dof.use_dof = False
        sc.render.filepath = str(Path(a.out) / f"{name}{'_baked' if a.baked else ''}_{view}.png")
        bpy.ops.render.render(write_still=True)
        print("wrote", sc.render.filepath, flush=True)
