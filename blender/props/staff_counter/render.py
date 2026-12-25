"""Photographs the staff counter or the dock against a piece of the lobby's wall.

    tools/render --blend assets/props/NAME/NAME.blend blender/props/staff_counter/render.py --prop NAME [--views left] [--samples 64]
        [--size 900] [--live] [--card] [--out FOLDER]

--card puts a blank white card in place of the dock's tag and prints how evenly it is lit.
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cabinet"))
import kit  # noqa: E402
import studio  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--prop", default="staff_counter")
ap.add_argument("--views", default="left")
ap.add_argument("--samples", type=int, default=64)
ap.add_argument("--size", type=int, default=900)
ap.add_argument("--live", action="store_true", help="the real-time shape instead of the fine one")
ap.add_argument("--card", action="store_true")
ap.add_argument("--out", default="")
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
VIEWS = {
    "staff_counter": {"front": ((0, -.25, .60), 4.6, 0, 8, 42, 1.6, 11), "left": ((0, -.25, .55), 4.3, -36, 14, 38, 1.5, 11),
                      "right": ((0, -.25, .55), 4.3, 40, 14, 38, 1.5, 11), "close": ((.35, -.48, .72), 1.5, 30, 14, 50, 1.4, 13)},
    "dock": {"front": ((0, -.10, .42), 2.2, 0, 6, 50, 1.0, 11), "left": ((0, -.45, .30), 2.6, -36, 24, 42, 1.3, 11),
             "right": ((0, -.45, .30), 2.6, 40, 24, 42, 1.3, 11), "close": ((0, -.12, .55), 1.0, 28, 12, 50, 1.2, 13),
             "tag": ((0, -.12, .45), 1.0, 0, 0, 180, 1.0, 64)}}[a.prop]
sc = bpy.context.scene
studio.quality(sc, a.samples)
studio.camera_colours(sc)
studio.WIDE = 5.5                                       # the lobby is deeper than the corridor
stage = studio.room(sc)
bpy.data.objects.remove(bpy.data.objects["runner"])
floor = bpy.data.objects["floor"]
floor.location.z = -studio.STONE_Z                      # the lobby's stone lies level with the carpet
floor.data.materials[0] = kit.hm.load("travertine_slabs")["travertine_slabs"]
at = Vector((0, -1.7, studio.CEILING - .01))
studio.lights.spot(stage, "near", at, (0, -.5, .5), studio.lights.LUMENS["beam"], 60, 1.0)
for c in (a.prop, a.prop + "_fine"):
    bpy.data.collections[c].hide_render = c.endswith("_fine") == a.live
if a.prop == "dock":
    sys.path.insert(0, str(kit.ROOT / "tools"))
    from layout import load
    cfg = load()
    h, y, z = cfg["tags"]["size"] * 5 / 8, -(cfg["dock"]["back_panel"]["x"][1] + cfg["tags"]["panel_depth"]), cfg["tags"]["height"]
    s = kit.Skin("tag", False)
    s.cap([(-h, y, z - h), (h, y, z - h), (h, y, z + h), (-h, y, z + h)], [(0, 0), (1, 0), (1, 1), (0, 1)])
    m = bpy.data.materials.new("tag")
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value, p.inputs["Specular IOR Level"].default_value = (.8, .8, .8, 1), .9, .1
    if not a.card:
        t = m.node_tree.nodes.new("ShaderNodeTexImage")
        t.image, t.interpolation = bpy.data.images.load(str(kit.ROOT / f"assets/tags/tag36h11_{cfg['dock']['tag_id']}.png")), "Closest"
        m.node_tree.links.new(t.outputs[0], p.inputs["Base Color"])
    s.make("tag", stage, [m], weigh=False)
out = Path(a.out or kit.ROOT / "generated/renders" / a.prop)
studio.photograph(sc, stage, VIEWS, a.views.split(","), a.size, out)
if a.card:
    f = sc.render.image_settings
    f.file_format, f.color_depth = "OPEN_EXR", "32"
    bpy.data.images["Render Result"].save_render(str(out / "card.exr"), scene=sc)
    im = bpy.data.images.load(str(out / "card.exr"))
    v = np.array(im.pixels).reshape(im.size[1], im.size[0], 4)[..., 1]
    k = 2 * h / (36 / 180 * 1.0) * .94                  # the card's share of the picture's width
    n = im.size[0]
    v = v[round(n * (.5 - k / 2)):round(n * (.5 + k / 2)), round(n * (.5 - k / 2)):round(n * (.5 + k / 2))]
    rows = v.reshape(10, -1).mean(1) if v.shape[0] % 10 == 0 else np.array([q.mean() for q in np.array_split(v, 10)])
    print(f"card: brightest / darkest {np.percentile(v, 99) / np.percentile(v, 1):.2f}; rows from the bottom up", (rows / rows.mean()).round(2))
