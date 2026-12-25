"""Renders the viewpoints of config/viewpoints.yaml with Cycles.

    tools/render --blend FILE.blend blender/world/render_views.py VIEW... [--samples 256] [--size 1600x900] [--out FOLDER]

VIEW is a name from the file (V12 is enough) or `name:ex,ey,ez:tx,ty,tz`.
"""
import argparse
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from design import ROOT, yaml  # noqa: E402


def use_graphics_card(scene):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        found = [d for d in prefs.devices if d.type == kind]
        for d in prefs.devices:
            d.use = d.type == kind
        if found:
            scene.cycles.device = "GPU"
            return found[0].name
    return "processor"


def quality(scene, samples):
    c = scene.cycles
    c.samples, c.use_adaptive_sampling, c.adaptive_threshold = samples, True, .012
    c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces = 14, 8, 6, 8
    c.sample_clamp_indirect, c.caustics_reflective, c.caustics_refractive = 6.0, False, False
    c.use_light_tree = True
    scene.render.use_persistent_data = True


def camera(scene, eye, target, hfov):
    d = bpy.data.cameras.new("view")
    ob = bpy.data.objects.new("view", d)
    scene.collection.objects.link(ob)
    ob.location = eye
    ob.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
    d.sensor_fit, d.angle, d.clip_start, d.clip_end = "HORIZONTAL", math.radians(hfov), .02, 2000
    scene.camera = ob


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("views", nargs="+")
    ap.add_argument("--samples", type=int, default=256)
    ap.add_argument("--size", default="1600x900")
    ap.add_argument("--out", default=str(ROOT / "generated/world/views"))
    ap.add_argument("--exposure", type=float)
    ap.add_argument("--exr", action="store_true", help="also keep the picture's real light values")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    cfg = yaml.safe_load((ROOT / "config/viewpoints.yaml").read_text())
    scene = bpy.context.scene
    print("rendering on", use_graphics_card(scene))
    quality(scene, a.samples)
    scene.render.resolution_x, scene.render.resolution_y = map(int, a.size.split("x"))
    scene.render.image_settings.file_format = "PNG"
    if a.exposure is not None:
        scene.view_settings.exposure = a.exposure
    for v in a.views:
        if ":" in v:
            name, eye, target = v.split(":")
            eye, target = ([float(x) for x in p.split(",")] for p in (eye, target))
        else:
            name = next(k for k in cfg["views"] if k == v or k.startswith(v + "_"))
            eye, target = cfg["views"][name]["eye"], cfg["views"][name]["target"]
        camera(scene, eye, target, cfg["lens_hfov"])
        scene.render.filepath = str(Path(a.out).resolve() / f"{name}.png")
        t = time.time()
        bpy.ops.render.render(write_still=True)
        if a.exr:
            f = scene.render.image_settings
            f.file_format, f.color_depth = "OPEN_EXR", "16"
            bpy.data.images["Render Result"].save_render(str(Path(a.out).resolve() / f"{name}.exr"), scene=scene)
            f.file_format = "PNG"
        print(f"{name}: {time.time() - t:.0f} s -> {scene.render.filepath}")


if __name__ == "__main__":
    main()
