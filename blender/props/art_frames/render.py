"""Hangs the pictures on plain plaster under the corridor's light and photographs them.

    tools/render --blend assets/props/art_frames/art_frames.blend blender/props/art_frames/render.py [--views all,front,left,far,close]
        [--samples 96] [--size 700] [--live] [--prefix TEXT] [--out FOLDER]
"""
import argparse
import sys
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tag_panel"))
import kit  # noqa: E402
import studio  # noqa: E402

Z = 1.66                    # height of the middle of a picture above the floor
SALON = {"wide": (-1.95, .10), "landscape_1": (-.68, .16), "landscape_2": (.36, .16), "landscape_3": (1.32, .36), "pair": (2.35, .20),
         "portrait_1": (-2.55, -.72), "portrait_2": (-1.90, -.72), "portrait_3": (-1.20, -.72), "portrait_4": (-.50, -.72),
         "portrait_5": (.20, -.72), "portrait_6": (.90, -.72)}
# pictures hung (name: x, z), then point looked at, distance, turn, tilt, lens, width / height, stop
VIEWS = {
    "all": (SALON, ((0, 0, -.26), 6.2, 0, 2, 38, 2.2, 16)),
    "front": ({"landscape_1": (0, 0)}, ((0, 0, .02), 2.1, 0, 0, 62, 1.35, 11)),
    "left": ({"landscape_2": (-.42, .06), "portrait_1": (.62, 0)}, ((.08, 0, .02), 2.6, -38, 1, 52, 1.5, 11)),
    "far": ({"landscape_1": (.35, 0), "portrait_3": (-.75, 0)}, ((0, 0, -.02), 2.9, 62, 0, 50, 1.5, 11)),
    "close": ({"landscape_2": (0, 0)}, ((-.235, 0, .215), .62, 30, 12, 60, 1.35, 9)),
    "corner": ({"portrait_3": (0, 0)}, ((-.175, 0, -.255), .55, -28, 8, 60, 1.35, 9)),
    "wide": ({"wide": (0, .04)}, ((0, 0, .06), 2.25, 14, 1, 46, 1.4, 11)),
}

ap = argparse.ArgumentParser()
ap.add_argument("--views", default="front,left,far,close")
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--size", type=int, default=700)
ap.add_argument("--live", action="store_true")
ap.add_argument("--prefix", default="")
ap.add_argument("--out", default=str(kit.ROOT / "generated/renders/art_frames"))
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

sc = bpy.context.scene
studio.quality(sc, a.samples)
studio.colours(sc)
sc.cycles.use_light_tree = True
for c in bpy.data.collections:
    c.hide_render = True
for view in a.views.split(","):
    studio.WIDE, studio.LONG = (7.0, 3.4) if view == "all" else (2.4, 3.0)
    stage = studio.room(sc, -Z)
    for name, (x, z) in VIEWS[view][0].items():
        src = bpy.data.collections[name + ("" if a.live else "_fine")]
        src.hide_render = False
        ob = bpy.data.objects.new("hung_" + name, None)
        ob.instance_type, ob.instance_collection, ob.location = "COLLECTION", src, (x, 0, z)
        stage.objects.link(ob)
        top = studio.HIGH - Z
        kit.lights.spot(stage, "spot_" + name, (x, -.17, top - .01), (x, 0, 1.55 - Z + z), kit.lights.LUMENS["picture_spot"], 34, .8)
    for c in sc.collection.children:                    # only the hung copies show
        c.hide_render = False
        for lc in bpy.context.view_layer.layer_collection.children:
            lc.exclude = lc.collection is not stage
    studio.shoot(sc, stage, {view: VIEWS[view][1]}, [view], a.size, a.out, a.prefix)
    for o in list(stage.objects):
        bpy.data.objects.remove(o)
    bpy.data.collections.remove(stage)
