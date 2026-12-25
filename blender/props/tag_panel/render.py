"""Photographs the tag panel on plain plaster, with the tag of a room where the world script puts it.

    tools/render --blend assets/props/tag_panel/tag_panel.blend blender/props/tag_panel/render.py [--views front,left,below,close]
        [--samples 96] [--size 900] [--live] [--tag 103] [--hotel-lamp] [--exr] [--prefix TEXT] [--out FOLDER]
"""
import argparse
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit  # noqa: E402
import studio  # noqa: E402
from sizes import ROOT, TAG, TAG_FACE, TAGS  # noqa: E402

VIEWS = {
    "front": ((0, -.02, .07), 1.45, 0, 2, 85, .82, 16),
    "left": ((0, -.03, .07), 1.20, -42, 12, 85, .82, 16),
    "right": ((0, -.03, .05), 1.20, 55, 20, 85, .82, 16),
    "below": ((0, -.03, .10), 1.05, 28, -24, 85, .82, 16),
    "close": ((.075, -.03, -.075), .42, 26, 14, 85, 1.25, 18),
    "lamp": ((.0, -.045, .215), .42, 38, 16, 85, 1.25, 18),
    "camera": ((0, 0, 0), .90, 0, 0, 28.3, 16 / 9, 22),             # about what Wren sees when it reads the tag
    "tag": ((0, 0, 0), 1.0, 0, 0, 180, 1.0, 64),
}

ap = argparse.ArgumentParser()
ap.add_argument("--views", default="front,left,below,close")
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--size", type=int, default=900)
ap.add_argument("--live", action="store_true")
ap.add_argument("--tag", type=int, default=103)
ap.add_argument("--white", action="store_true", help="a blank card in place of the tag, for measuring its light")
ap.add_argument("--hotel-lamp", action="store_true", help="the lamp as blender/world/assemble.py makes it now")
ap.add_argument("--cove", type=float, default=1.0)
ap.add_argument("--exr", action="store_true")
ap.add_argument("--prefix", default="")
ap.add_argument("--out", default=str(ROOT / "generated/renders/tag_panel"))
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

sc = bpy.context.scene
studio.quality(sc, a.samples)
studio.colours(sc)
for c in ("tag_panel", "tag_panel_fine"):
    bpy.data.collections[c].hide_render = (c == "tag_panel") != a.live
stage = studio.room(sc, -TAGS["height"], cove=a.cove)
if a.hotel_lamp:
    import math
    from mathutils import Matrix
    bpy.data.collections["tag_panel_light"].hide_render = True
    kit.lights.strip(stage, "hotel_lamp", Matrix.Translation(bpy.data.objects["light_0"].location) @ Matrix.Rotation(math.radians(-28), 4, "X"), .13, .008,
                     kit.lights.LUMENS["tag"])

# The printed tag, as the world script places it
h = TAG / 2
me = bpy.data.meshes.new("tag")
me.from_pydata([(-h, -TAG_FACE, -h), (h, -TAG_FACE, -h), (h, -TAG_FACE, h), (-h, -TAG_FACE, h)], [], [(0, 1, 2, 3)])
me.uv_layers.new(name="UVMap").data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
m, t, p = kit.principled("tag", (.8, .8, .8), .9, .1)
if not a.white:
    n = t.nodes.new("ShaderNodeTexImage")
    n.image, n.interpolation = bpy.data.images.load(str(ROOT / f"assets/tags/tag36h11_{a.tag}.png")), "Closest"
    t.links.new(n.outputs[0], p.inputs["Base Color"])
me.materials.append(m)
stage.objects.link(bpy.data.objects.new("tag", me))
studio.shoot(sc, stage, VIEWS, a.views.split(","), a.size, a.out, a.prefix, a.exr)
