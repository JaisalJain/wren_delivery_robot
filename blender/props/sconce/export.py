"""Bakes the lit shade into pictures and writes assets/props/sconce/sconce.glb for the real-time hotel.

    tools/render --blend assets/props/sconce/sconce.blend blender/props/sconce/export.py [--samples 1024] [--px 1024] [--keep-glow]

The .blend is only read. In real time nothing shines through cloth, so the shade's glow is a photograph of the fine version,
taken with the camera of studio.py: textures/shade_glow.jpg. The plaster round the lamp gets its light from the light map.
"""
import argparse
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shapes as sh  # noqa: E402
import looks  # noqa: E402
from studio import FILL, camera_colours, graphics_card, room  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--samples", type=int, default=1024)
ap.add_argument("--px", type=int, default=1024)
ap.add_argument("--keep-glow", action="store_true", help="use the glow picture that is there already")
ap.add_argument("--fill", type=float, default=FILL)
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
CLOTH_KEEPS = .45         # the glow already holds the room's light on the cloth, so the cloth itself is darkened by this much
FABRIC = looks.FABRICS.parent / "textures"
sc = bpy.context.scene
live = bpy.data.objects["glow_sconce_shade"]


def read(path):
    im = bpy.data.images.load(str(path))
    im.colorspace_settings.name = "Non-Color"
    w, h = im.size
    p = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(p)
    bpy.data.images.remove(im)
    return p.reshape(h, w, 4)[..., :3]


def write(p, name):
    h, w = p.shape[:2]
    im = bpy.data.images.new(name, w, h)
    im.colorspace_settings.name = "Non-Color"
    im.pixels.foreach_set(np.dstack([np.clip(p, 0, 1), np.ones((h, w))]).astype(np.float32).ravel())
    im.file_format, im.filepath_raw = "JPEG", str(looks.TEX / name)
    im.save(quality=93)
    bpy.data.images.remove(im)


def cloth_pictures():
    """Cuts the shade's own albedo, normal and roughness pictures out of the shared linen, laid as on the model."""
    n = a.px
    v, u = np.meshgrid((np.arange(n) + .5) / n, (np.arange(n) + .5) / n, indexing="ij")
    inside = v < sh.SPLIT
    k = np.where(inside, 1 - v / sh.SPLIT, (v - sh.SPLIT) / (1 - sh.SPLIT))
    cut = live["cut"]
    x = cut[0] + u * sh.AROUND / sh.CLOTH
    y = cut[1] + k * (sh.SHADE_Z[1] - sh.SHADE_Z[0]) / sh.CLOTH
    edge = np.minimum(k, 1 - k) * (sh.SHADE_Z[1] - sh.SHADE_Z[0]) < sh.HEM

    def cut_out(file):
        p = read(FABRIC / file)
        h, w = p.shape[:2]
        step = max(int(sh.AROUND / sh.CLOTH * w / n), 1)          # average what falls on one pixel
        t = 0
        for i in range(step):
            for j in range(step):
                t = t + p[((y * h).astype(int) + i) % h, ((x * w).astype(int) + j) % w]
        return t / step ** 2

    c = cut_out("shade_albedo.jpg")
    c = np.where(inside[..., None], np.array(looks.PAPER) ** (1 / 2.2), c * np.where(edge, .93, 1)[..., None])
    write(c * CLOTH_KEEPS ** (1 / 2.2), "shade_albedo.jpg")
    flat = np.array([.5, .5, 1])
    write(np.where(inside[..., None], flat, cut_out("shade_normal.jpg")), "shade_normal.jpg")
    write(np.where(inside[..., None], .85, cut_out("shade_roughness.jpg")), "shade_roughness.jpg")


def glow_picture():
    """Bakes the light that leaves the fine shade on to the real-time one."""
    graphics_card(sc)
    camera_colours(sc)
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_adaptive_sampling, sc.cycles.use_denoising = a.samples, False, False
    sc.cycles.max_bounces, sc.cycles.diffuse_bounces, sc.cycles.transparent_max_bounces = 16, 12, 16
    sc.cycles.sample_clamp_indirect = 0
    room(sc, "sconce_fine", a.fill)
    bpy.data.collections["sconce"].hide_render = False
    for o in bpy.data.collections["sconce"].objects:
        o.hide_render = o is not live
    im = bpy.data.images.new("baked", a.px, a.px, float_buffer=True)
    m = bpy.data.materials.new("target")
    t = m.node_tree
    t.nodes.clear()
    out, clear, node = (t.nodes.new("ShaderNode" + q) for q in ("OutputMaterial", "BsdfTransparent", "TexImage"))
    t.links.new(clear.outputs[0], out.inputs[0])
    node.image = im
    t.nodes.active = node
    mine = live.data.materials[0]
    live.data.materials[0] = m
    fine = bpy.data.objects["glow_sconce_shade_fine"]
    for o in bpy.context.view_layer.objects:
        o.select_set(o in (live, fine))
    bpy.context.view_layer.objects.active = live
    b = sc.render.bake
    b.use_selected_to_active, b.cage_extrusion, b.max_ray_distance, b.margin = True, .0016, .0045, 8
    b.use_pass_direct = b.use_pass_indirect = True
    bpy.ops.object.bake(type="COMBINED")
    p = np.empty(a.px ** 2 * 4, np.float32)
    im.pixels.foreach_get(p)
    p = p.reshape(a.px, a.px, 4)[..., :3]
    y = p @ np.array([.2126, .7152, .0722]) * 2 ** sc.view_settings.exposure
    row = lambda q: float(y[int((sh.SPLIT + (1 - sh.SPLIT) * q) * a.px)].mean())
    print("light leaving the shade, exposed: " + ", ".join(f"{int(q * 100)}% up {row(q):.2f}" for q in (.02, .1, .25, .45, .6, .8, .95, .985)))
    sc.render.image_settings.file_format, sc.render.image_settings.quality = "JPEG", 95
    im.save_render(str(looks.TEX / "shade_glow.jpg"), scene=sc)
    live.data.materials[0] = mine


def export():
    for c in ("sconce_fine", "sconce_light", "stage"):
        if c in bpy.data.collections:
            for o in list(bpy.data.collections[c].objects):
                if o.name != "light_0":
                    bpy.data.objects.remove(o)
    metal, bulb = bpy.data.objects["metal_sconce"], bpy.data.objects["glow_sconce_bulb"]
    looks.hm.to_baked([metal])
    for im in bpy.data.images:
        if im.name.startswith("sconce_shade_"):
            im.reload()
    bpy.ops.object.select_all(action="DESELECT")
    for o in (metal, live, bulb, bpy.data.objects["light_0"]):
        o.hide_render = False
        o.select_set(True)
    f = sh.ROOT / "assets/props/sconce/sconce.glb"
    bpy.ops.export_scene.gltf(filepath=str(f), export_format="GLB", use_selection=True, export_yup=False, export_lights=False,
                              export_image_format="AUTO", export_apply=True, export_tangents=False)
    n = {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons) for o in (metal, live, bulb)}
    print(f"wrote {f} {f.stat().st_size / 1e6:.2f} MB, triangles {sum(n.values())} {n}")


looks.TEX.mkdir(parents=True, exist_ok=True)
cloth_pictures()
if not a.keep_glow:
    glow_picture()
export()
