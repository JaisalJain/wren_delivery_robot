"""Photographs the lamps in a piece of the corridor, each on what it stands on.

    tools/render --blend assets/props/lamps/lamps.blend blender/props/lamps/render.py [--views table,table_close,...]
        [--samples 128] [--size 900] [--live] [--prefix TEXT] [--out FOLDER]

The default folder is generated/renders/lamps.
"""
import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shapes as sh  # noqa: E402
import studio  # noqa: E402

VIEWS = {                       # the lamp's name comes first
    "table_front": ((.30, -.19, 1.07), 1.55, 0, 6, 55, .80, 13),
    "table_left": ((.30, -.19, 1.07), 1.45, -42, 16, 55, .80, 13),
    "table_right": ((.36, -.19, 1.08), 1.35, 50, 28, 55, .80, 13),
    "table_close": ((.36, -.19, 1.02), .62, 24, 8, 62, .80, 13),
    "table_below": ((.36, -.19, 1.10), .85, -28, -14, 55, .80, 13),
    "bedside": ((.36, -.19, 1.02), 1.15, -30, 12, 55, .80, 13),
    "counter": ((.36, -.19, 1.05), 1.25, 28, 14, 55, .80, 13),
    "floor": ((.02, -.42, .86), 1.95, -24, 5, 27, .60, 11),
    "floor_foot": ((.02, -.42, .10), .95, 30, 24, 50, 1.3, 11),
    "floor_shade": ((.0, -.42, 1.38), 1.10, 24, 3, 50, .80, 11),
}
ap = argparse.ArgumentParser()
ap.add_argument("--views", default=",".join(VIEWS))
ap.add_argument("--samples", type=int, default=128)
ap.add_argument("--size", type=int, default=900)
ap.add_argument("--live", action="store_true", help="the real-time shape instead of the fine one")
ap.add_argument("--exposure", type=float, default=studio.EXPOSURE)
ap.add_argument("--prefix", default="")
ap.add_argument("--out", default=str(sh.kit.ROOT / "generated/renders/lamps"))
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

sc = bpy.context.scene
studio.quality(sc, a.samples)
studio.camera_colours(sc, a.exposure)
stage = studio.room(sc)
stand = studio.place(stage, studio.bring("assets/props/cabinet/cabinet.blend", "b_fine")["b_fine"], (0, 0, 0))
for c in bpy.context.view_layer.layer_collection.children:
    c.exclude = c.collection is not stage
for name in sh.LAMPS:
    views = [v for v in a.views.split(",") if v.split("_")[0] == name]
    if not views:
        continue
    at = Vector((0, -.42, 0)) if name == "floor" else Vector((.36, -.19, .85))
    stand.hide_render = name == "floor"
    here = [studio.place(stage, bpy.data.collections[c], at) for c in (name + ("" if a.live else "_fine"), name + "_light")]
    studio.photograph(sc, stage, VIEWS, views, a.size, Path(a.out), a.prefix)
    for o in here:
        bpy.data.objects.remove(o)
