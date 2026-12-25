"""Photographs modelled pile straight from above, in even light, to make the carpet pictures. Writes raw arrays to generated/.

    tools/render blender/props/materials_fabric/bake_pile.py strip corner end rug
    python3 blender/props/materials_fabric/finish_pile.py                 then turns them into textures
"""
import sys
from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fabrics
import pile
from draw_sizes import HAIR, LINE

OUT = fabrics.ROOT / "generated" / "materials_fabric" / "bake"
FAR = 1e6
NO = dict(w=-FAR, e=FAR, s=-FAR, n=FAR, ix=FAR, iy=FAR)
W = fabrics.RUNNER
PLANS = dict(strip=dict(NO, w=0, e=W), corner=dict(NO, e=W, s=0, ix=0, iy=W), end=dict(NO, w=0, e=W, s=0))


def height_material(depth):
    g = fabrics.Graph("height")
    z = g.n("ShaderNodeSeparateXYZ", ins={0: g.n("ShaderNodeNewGeometry").outputs["Position"]}).outputs[2]
    k = g.math("DIVIDE", g.math("ADD", z, depth), depth)
    e = g.n("ShaderNodeEmission", ins={"Strength": k})
    return g.end(e.outputs[0])


def render(path, w, h, samples):
    r = bpy.context.scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
    bpy.context.scene.cycles.samples = samples
    r.image_settings.file_format = "OPEN_EXR"
    r.image_settings.color_depth = "32"
    r.image_settings.color_mode = "RGB"
    r.filepath = str(path.with_suffix(".exr"))
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(str(path.with_suffix(".exr")))
    img.colorspace_settings.name = "Non-Color"
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    np.save(path.with_suffix(".npy"), a.reshape(h, w, 4)[::-1, :, :3].astype(np.float32))
    bpy.data.images.remove(img)
    path.with_suffix(".exr").unlink()


def bake(kind):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "OPTIX"
    s.cycles.device = "GPU"
    s.cycles.use_denoising = False
    s.cycles.use_adaptive_sampling = False
    s.cycles.max_bounces = 6
    s.view_settings.view_transform = "Raw"
    w = bpy.data.worlds.new("even")
    s.world = w
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (1, 1, 1, 1)
    bg.inputs[1].default_value = 1.0
    if kind == "rug":
        lx, ly, res, spp, depth = 3.6, 2.6, (3600, 2600), 40, 0.0055
        m = pile.rug_material("pile", (lx, ly), True)
        make = pile.rug_square
        back = "#9A8B72"
    else:
        lx, ly, res, spp, depth = W, W, (4096, 4096), 40, 0.0070
        m = pile.runner_material("pile", PLANS[kind], LINE, HAIR, True)
        make = pile.runner_square
        back = "#1F3A30"
    nx, ny = round(lx / pile.CELL), round(ly / pile.CELL)
    cells = [(i, j, "") for i in range(-1, nx + 1) for j in range(-1, ny + 1)]
    pile.lay(s.collection, make, m, cells, (0, 0), 4, 7, 0.0, wrap=(nx, ny))
    bpy.ops.mesh.primitive_plane_add(size=1, location=(lx / 2, ly / 2, -depth + 0.0008))
    p = bpy.context.object
    p.scale = (lx + 1, ly + 1, 1)
    b = bpy.data.materials.new("back")
    next(n for n in b.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = fabrics.srgb(back)
    p.data.materials.append(b)
    c = bpy.data.cameras.new("top")
    c.type, c.ortho_scale = "ORTHO", max(lx, ly)
    o = bpy.data.objects.new("top", c)
    o.location = (lx / 2, ly / 2, 1)
    s.collection.objects.link(o)
    s.camera = o
    OUT.mkdir(parents=True, exist_ok=True)
    render(OUT / f"{kind}_colour", *res, spp)
    if kind in ("strip", "rug"):
        h = height_material(depth)
        for me in list(bpy.data.hair_curves) + [p.data]:
            me.materials.clear()
            me.materials.append(h)
        bg.inputs[1].default_value = 0
        render(OUT / f"{kind}_height", *res, 16)
    print("BAKED", kind)


for k in sys.argv[sys.argv.index("--") + 1:]:
    bake(k)
