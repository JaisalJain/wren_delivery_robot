"""Photographs the sconce in a piece of the corridor: three angles and a close-up. The wall opposite carries two more, and a
low light comes from the ceiling cove, so the brass has something true to mirror.

    tools/render --blend assets/props/sconce/sconce.blend blender/props/sconce/render.py [--views front,left,below,close] [--samples 96]
        [--size 900] [--live] [--unlit] [--exposure STOPS] [--white KELVIN] [--fill 0.8] [--prefix TEXT] [--out FOLDER]

The default folder is generated/renders/sconce.
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shapes as sh  # noqa: E402
from studio import EXPOSURE, FILL, WHITE, camera_colours, graphics_card, room  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--views", default="front,left,below,close")
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--size", type=int, default=900)
ap.add_argument("--live", action="store_true", help="the real-time shape instead of the fine one")
ap.add_argument("--unlit", action="store_true")
ap.add_argument("--exposure", type=float, default=EXPOSURE)
ap.add_argument("--white", type=float, default=WHITE, help="colour temperature that the camera shows as white")
ap.add_argument("--fill", type=float, default=FILL, help="light from the cove; 1 is about what the hotel has")
ap.add_argument("--exr", action="store_true", help="also save the light itself, for measuring")
ap.add_argument("--prefix", default="")
ap.add_argument("--out", default=str(sh.ROOT / "generated/renders/sconce"))
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

# view: point looked at, distance, turn to the right, tilt upwards (negative looks up), lens, width / height, stop
VIEWS = {
    "front": ((0, -.03, .02), 1.90, 0, 1, 70, .80, 16),
    "left": ((0, -.05, .00), 1.25, -48, 5, 70, .80, 16),
    "right": ((0, -.05, .00), 1.25, 62, 2, 70, .80, 16),
    "below": ((0, -.05, -.02), 1.05, 32, -38, 70, .80, 16),
    "close": ((.010, -.075, -.055), .42, 34, 6, 85, 1.0, 22),
    "cloth": ((.02, -.12, .10), .34, 22, 4, 85, 1.0, 22),
    "wall": ((0, 0, -.10), 3.6, -24, 0, 50, 1.25, 16),
}

sc = bpy.context.scene
sc.render.engine = "CYCLES"
graphics_card(sc)
c = sc.cycles
c.samples, c.use_adaptive_sampling, c.adaptive_threshold, c.use_denoising = a.samples, True, .01, True
c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transparent_max_bounces = 16, 12, 6, 16
c.sample_clamp_indirect = 8
camera_colours(sc, a.exposure, a.white)
stage = room(sc, "sconce" if a.live else "sconce_fine", a.fill, not a.unlit)
if a.unlit:
    for o in bpy.data.objects:
        if o.name.startswith("glow_sconce_bulb"):
            o.hide_render = True

cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.sensor_width, cam.data.sensor_fit, cam.data.clip_start = 36, "HORIZONTAL", .01
stage.objects.link(cam)
sc.camera = cam
Path(a.out).mkdir(parents=True, exist_ok=True)
for name in a.views.split(","):
    at, dist, turn, tilt, lens, shape, stop = VIEWS[name]
    tu, ti = math.radians(turn), math.radians(tilt)
    at = Vector(at)
    eye = at + dist * Vector((math.sin(tu) * math.cos(ti), -math.cos(tu) * math.cos(ti), math.sin(ti)))
    cam.location, cam.rotation_euler = eye, (at - eye).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    cam.data.dof.use_dof, cam.data.dof.focus_distance, cam.data.dof.aperture_fstop = True, dist - (.05 if dist < .5 else 0), stop
    sc.render.resolution_x, sc.render.resolution_y = (a.size, round(a.size / shape)) if shape >= 1 else (round(a.size * shape), a.size)
    sc.render.image_settings.file_format = "PNG"
    sc.render.filepath = str(Path(a.out) / f"{a.prefix}{name}.png")
    bpy.ops.render.render(write_still=True)
    print("WROTE", sc.render.filepath)
    if a.exr:
        sc.render.image_settings.file_format = "OPEN_EXR"
        bpy.data.images["Render Result"].save_render(sc.render.filepath[:-4] + ".exr")
