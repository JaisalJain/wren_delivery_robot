"""Bakes the light of the real-time hotel, one zone at a time, and pictures of the surroundings for reflections.

    tools/render --blend LIVE.blend blender/world/bake.py ZONE... [--samples 256] [--size 4096] [--out DIR]
    tools/render --blend LIVE.blend blender/world/bake.py --probe NAME:x,y,z ... [--out DIR]

Writes ZONE_light.exr (light falling on every surface, real values), ZONE_colour.exr (the colour of the pictures Gazebo
will use) and ZONE_seen.exr (the colour as it should look, with the wear that only the renderer knows) to DIR, default
generated/world/bake. blender/world/export.py turns them into what Gazebo reads.
"""
import argparse
import math
import sys
import time
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import finishes  # noqa: E402
from design import ROOT, SIDES  # noqa: E402


def gpu(scene):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "OPTIX"
    scene.cycles.device = "GPU"


def hang(mat, image):
    """Puts the picture to bake into a material, as the active node."""
    t = mat.node_tree
    n = t.nodes.get("bake") or t.nodes.new("ShaderNodeTexImage")
    n.name, n.image = "bake", image
    u = t.nodes.get("bake_uv") or t.nodes.new("ShaderNodeUVMap")
    u.name, u.uv_map = "bake_uv", "Lightmap"
    t.links.new(u.outputs[0], n.inputs[0])
    t.nodes.active = n


def bake(zone, size, out, part=0, only=None):
    scene = bpy.context.scene
    obs = [o for o in bpy.data.objects if o.get("zone") == zone and o.get("kind") in ("lit", "brass")]
    if not obs:
        raise SystemExit(f"nothing to bake in {zone}")
    size = min(size, obs[0].get("map", size))
    # One joined copy: each separate mesh would cost a pass over the whole picture
    for o in obs:
        hang(o.data.materials[0], None)
    copies = []
    for o in obs:
        q = o.copy()
        q.data = o.data.copy()
        scene.collection.objects.link(q)
        copies.append(q)
        o.hide_render = True
    bpy.ops.object.select_all(action="DESELECT")
    for q in copies:
        q.select_set(True)
    bpy.context.view_layer.objects.active = copies[0]
    bpy.ops.object.join()
    whole = bpy.context.view_layer.objects.active
    for m in whole.data.materials:              # metal shows no light of its own to bake, so its brass counts as paint here
        if m.name.split(".")[0].endswith("_lit"):
            p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            for l in list(p.inputs["Metallic"].links):
                m.node_tree.links.remove(l)
            p.inputs["Metallic"].default_value = 0.0
    for what, passes in (("light", {"DIRECT", "INDIRECT"}), ("seen", {"COLOR"}), ("colour", {"COLOR"})):
        if part and what != "light" or only and what != only:
            continue
        scene.cycles.seed = part
        t0 = time.time()
        im = bpy.data.images.new(f"{zone}_{what}", size, size, alpha=True, float_buffer=True)
        im.colorspace_settings.name = "Linear Rec.709"
        for m in whole.data.materials:
            hang(m, im)
            finishes.bare(m, what == "colour")
        keep = scene.cycles.samples
        if what != "light":
            scene.cycles.samples = 16
        bpy.ops.object.bake(type="DIFFUSE", pass_filter=passes, uv_layer="Lightmap", use_clear=True, margin=6, margin_type="EXTEND")
        scene.cycles.samples = keep
        im.filepath_raw, im.file_format = str(out / f"{zone}_{what}{part or ''}.exr"), "OPEN_EXR"
        im.save()
        bpy.data.images.remove(im)
        print(f"baked {zone} {what}: {len(obs)} meshes in {time.time() - t0:.0f} s", flush=True)
    bpy.data.objects.remove(whole)
    for o in obs:
        o.hide_render = zone == "wren"


def probe(name, at, out, size=512):
    """Six pictures from one point, in real light values."""
    scene = bpy.context.scene
    cam = bpy.data.objects.new("probe", bpy.data.cameras.new("probe"))
    scene.collection.objects.link(cam)
    cam.data.angle, cam.data.clip_start, cam.location = math.pi / 2, .02, at
    scene.camera = cam
    r = scene.render
    r.resolution_x = r.resolution_y = size
    r.resolution_percentage, r.image_settings.file_format, r.image_settings.color_depth = 100, "OPEN_EXR", "16"
    for o in bpy.data.objects:
        if o.get("kind") == "glow" or name == "sconce" and o.name.endswith("_by_lamp"):
            o.hide_render = True
    folder = out / f"probe_{name}"
    folder.mkdir(parents=True, exist_ok=True)
    for side, turn in SIDES.items():
        cam.rotation_euler = [math.radians(v) for v in turn]
        r.filepath = str(folder / f"{side}.exr")
        bpy.ops.render.render(write_still=True)
    print(f"probe {name} at {at}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("zones", nargs="*")
    ap.add_argument("--probe", nargs="*", default=[])
    ap.add_argument("--samples", type=int, default=256)
    ap.add_argument("--only", choices=("light", "seen", "colour"), help="just one of the three pictures")
    ap.add_argument("--size", type=int, default=4096)
    ap.add_argument("--part", type=int, default=0, help="bake the light once more with other random numbers, as part N; export.py takes the mean")
    ap.add_argument("--out", default=str(ROOT / "generated/world/bake"))
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    gpu(scene)
    c = scene.cycles
    c.samples, c.use_adaptive_sampling, c.use_denoising = a.samples, False, bool(a.probe)
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 10, 8, 3
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect = 4.0
    scene.render.use_persistent_data = True
    for o in bpy.data.objects:                  # the robot is not part of the building: it leaves no shadow in it
        if o.get("zone") == "wren":
            o.hide_render = not (a.zones == ["wren"] and o["kind"] not in ("glow", "shadow"))
    for z in a.zones:
        bake(z, a.size, out, a.part, a.only)
    for p in a.probe:
        name, xyz = p.split(":")
        probe(name, tuple(map(float, xyz.split(","))), out)


main()
