"""Photographs the doors where they stand, in the finished building with its own lamps.

    tools/render --blend HOTEL.blend blender/props/door/render.py [--views front,...] [--samples 128] [--size 1400] [--out FOLDER]

HOTEL.blend is any file made by blender/world/build.py. Whatever doors it holds are swapped for assets/props/door/door.blend.
"""
import argparse
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve()
ROOT = HERE.parents[3]
DOORS = ROOT / "assets/props/door/door.blend"

# view: door, eye, point looked at (both in the door's own axes), lens in mm on a 36 mm wide sensor, width / height, stop
VIEWS = {
    "closed_front": (103, (0, -2.45, 1.30), (0, 0, 1.18), 30, .70, 8),
    "closed_left": (103, (-1.05, -1.75, 1.50), (.05, 0, 1.18), 28, .70, 8),
    "closed_low": (104, (.75, -1.55, .62), (-.05, 0, 1.12), 26, .70, 8),
    "lever": (103, (-.02, -.62, 1.30), (-.36, .02, 1.035), 50, 1.0, 5.6),
    "number": (103, (.16, -.50, 1.60), (0, .04, 1.525), 60, 1.25, 5.6),
    "foot": (103, (-.05, -.85, .55), (-.42, .02, .10), 40, 1.0, 8),
    "open_101": (101, (-.45, -1.75, 1.45), (.22, .55, 1.08), 24, .80, 11),
    "open_107": (107, (.45, -1.75, 1.45), (-.22, .55, 1.08), 24, .80, 11),
    "hinge": (101, (.05, -.40, 1.35), (.48, .22, 1.44), 45, 1.0, 5.6),
    "inside_101": (101, (-.55, 2.6, 1.45), (.10, .1, 1.05), 24, .80, 11),
    "row": (103, (-3.4, -1.75, 1.45), (3.2, -.55, 1.10), 26, 1.6, 11),
}


def use_graphics_card(scene):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == kind
        scene.cycles.device = "GPU"
        return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--views", default="closed_front,closed_left,open_101,open_107,lever")
    ap.add_argument("--samples", type=int, default=128)
    ap.add_argument("--size", type=int, default=1400, help="longer side in pixels")
    ap.add_argument("--exposure", type=float)
    ap.add_argument("--room-light", type=float, default=0.0, help="lumens hung in the two open rooms while they have no lamps of their own")
    ap.add_argument("--out", default=str(ROOT / "generated/renders/door"))
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    sc = bpy.context.scene
    use_graphics_card(sc)
    c = sc.cycles
    c.samples, c.use_adaptive_sampling, c.adaptive_threshold, c.use_denoising = a.samples, True, .01, True
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.sample_clamp_indirect = 14, 8, 6, 6
    c.caustics_reflective = c.caustics_refractive = False
    sc.render.use_persistent_data = True
    sc.render.image_settings.file_format = "PNG"
    if a.exposure is not None:
        sc.view_settings.exposure = a.exposure

    # The hotel's own doors make room for these
    place = {}
    with bpy.data.libraries.load(str(DOORS), link=True, relative=True) as (src, dst):
        dst.collections = [n for n in src.collections if n.startswith("door_")]
    new = {q.name: q for q in dst.collections}
    for o in list(bpy.data.objects):
        name = o.name.split(".")[0]
        if o.instance_type == "COLLECTION" and name in new:
            place[name] = o.matrix_world.copy()
            o.instance_collection = new[name]
    print("doors:", sorted(place))
    if a.room_light:
        for n, x in ((101, -.6), (107, .6)):
            d = bpy.data.lights.new("room", "AREA")
            d.shape, d.size, d.energy, d.color = "DISK", .5, a.room_light / 177, (1, .62, .32)
            o = bpy.data.objects.new("room", d)
            o.matrix_world = place[f"door_{n}"] @ Matrix.Translation((x, 2.2, 2.3))
            sc.collection.objects.link(o)

    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.sensor_width, cam.data.sensor_fit, cam.data.clip_start = 36, "HORIZONTAL", .01
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    for name in a.views.split(","):
        door, eye, at, lens, shape, stop = VIEWS[name]
        M = place[f"door_{door}"]
        eye, at = M @ Vector(eye), M @ Vector(at)
        cam.location, cam.rotation_euler = eye, (at - eye).to_track_quat("-Z", "Y").to_euler()
        # Upright lines stay upright, as with a shift lens
        flat = Vector((at.x - eye.x, at.y - eye.y, 0))
        if name not in ("lever", "number", "foot", "hinge"):
            cam.rotation_euler = flat.to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens * (min(1, shape) if shape < 1 else 1)
        cam.data.shift_y = 0
        w, h = (a.size, round(a.size / shape)) if shape >= 1 else (round(a.size * shape), a.size)
        if name not in ("lever", "number", "foot", "hinge"):
            cam.data.shift_y = (at.z - eye.z) / flat.length * cam.data.lens / 36
        cam.data.dof.use_dof, cam.data.dof.focus_distance, cam.data.dof.aperture_fstop = True, (at - eye).length, stop
        sc.render.resolution_x, sc.render.resolution_y = w, h
        sc.render.filepath = str(out / f"{name}.png")
        t = time.time()
        bpy.ops.render.render(write_still=True)
        print(f"WROTE {sc.render.filepath} {time.time() - t:.0f} s")


main()
