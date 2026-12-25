"""Photographs a cabinet in a piece of the corridor.

    tools/render --blend assets/props/cabinet/cabinet.blend blender/props/cabinet/render.py [--variant a] [--views front,left,right,close]
        [--samples 128] [--size 1000] [--live] [--lamp] [--prefix TEXT] [--out FOLDER]

--lamp stands the table lamp on it. The default folder is generated/renders/cabinet.
"""
import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit  # noqa: E402
import studio  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--variant", default="a")
ap.add_argument("--views", default="front,left,right,close")
ap.add_argument("--samples", type=int, default=128)
ap.add_argument("--size", type=int, default=1000)
ap.add_argument("--live", action="store_true", help="the real-time shape instead of the fine one")
ap.add_argument("--lamp", action="store_true")
ap.add_argument("--exposure", type=float, default=studio.EXPOSURE)
ap.add_argument("--prefix", default="")
ap.add_argument("--out", default=str(kit.ROOT / "generated/renders/cabinet"))
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

VIEWS = {
    "front": ((0, -.19, .50), 2.15, 0, 6, 42, 1.3, 11),
    "left": ((0, -.19, .46), 2.1, -38, 14, 42, 1.3, 11),
    "right": ((.05, -.19, .46), 2.0, 47, 20, 42, 1.3, 11),
    "close": ((.10, -.37, .74), .85, 27, 17, 62, 1.3, 13),
    "foot": ((.52, -.33, .12), .75, 32, 12, 62, 1.3, 13),
    "lamp": ((.12, -.19, .92), 2.15, -20, 7, 42, 1.0, 11),
}
sc = bpy.context.scene
studio.quality(sc, a.samples)
studio.camera_colours(sc, a.exposure)
stage = studio.room(sc)
for c in ("a", "b", "a_fine", "b_fine"):
    bpy.data.collections[c].hide_render = c != a.variant + ("" if a.live else "_fine")
if a.lamp:
    end = "" if a.live else "_fine"
    lamp = studio.bring("assets/props/lamps/lamps.blend", "table" + end)["table" + end]
    at = Vector((.36 if a.variant == "b" else .38, -.19, .85))
    studio.place(stage, lamp, at)
    mark = next(o for o in lamp.objects if o.name.startswith("light_0"))
    studio.lights.bulb(stage, "lamp", at + mark.location, studio.lights.LUMENS["table_lamp"], .03)
studio.photograph(sc, stage, VIEWS, a.views.split(","), a.size, Path(a.out), a.prefix)
