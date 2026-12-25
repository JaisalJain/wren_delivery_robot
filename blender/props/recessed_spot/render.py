"""Photographs the ceiling fittings from below, one at a time, on plain plaster.

    tools/render --blend assets/props/recessed_spot/recessed_spot.blend blender/props/recessed_spot/render.py [--items recessed_spot,smoke_detector]
        [--views front,left,far,close] [--samples 96] [--size 700] [--live] [--prefix TEXT] [--out FOLDER]
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tag_panel"))
import kit  # noqa: E402
import studio  # noqa: E402

ITEMS = ("recessed_spot", "smoke_detector", "sprinkler", "exit_sign")
# point looked at, distance, turn, tilt (from below), lens, width / height, stop
SMALL = {"front": ((0, 0, -.010), .95, 0, -48, 100, 1.25, 16), "left": ((0, 0, -.010), .80, -50, -28, 100, 1.25, 16),
         "far": ((0, 0, -.010), 1.70, 25, -40, 70, 1.25, 16), "close": ((.004, 0, -.008), .40, 30, -42, 100, 1.25, 22)}
SIGN = {"front": ((0, 0, -.098), 1.60, 0, -14, 100, 1.5, 16), "left": ((0, 0, -.095), 1.50, -42, -20, 100, 1.5, 16),
        "far": ((0, 0, -.095), 3.20, 0, -22, 70, 1.5, 16), "back": ((0, 0, -.095), 1.50, 150, -20, 100, 1.5, 16), "close": ((.050, 0, -.070), .55, 28, -16, 100, 1.5, 18)}

ap = argparse.ArgumentParser()
ap.add_argument("--items", default=",".join(ITEMS))
ap.add_argument("--views", default="front,left,far,close")
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--size", type=int, default=700)
ap.add_argument("--live", action="store_true")
ap.add_argument("--prefix", default="")
ap.add_argument("--out", default=str(kit.ROOT / "generated/renders/recessed_spot"))
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

sc = bpy.context.scene
studio.quality(sc, a.samples)
studio.colours(sc)
sc.cycles.use_light_tree = True
for item in a.items.split(","):
    spot = item == "recessed_spot"
    stage = studio.room(sc, -studio.HIGH, holes=[(0, -studio.WIDE / 2, .037)] if spot else (), overhead=True)
    for o in stage.objects:                             # the fitting hangs in the middle of the ceiling
        o.location.y += studio.WIDE / 2
    if item == "exit_sign":                             # and the sign looks along the corridor
        bpy.context.view_layer.update()
        for o in stage.objects:
            o.matrix_world = Matrix.Rotation(math.pi / 2, 4, "Z") @ o.matrix_world
    show = item if a.live or item + "_fine" not in bpy.data.collections else item + "_fine"
    for c in bpy.data.collections:
        if c is not stage:
            c.hide_render = c.name != show and not (spot and c.name == "recessed_spot_light")
    studio.shoot(sc, stage, SIGN if item == "exit_sign" else SMALL, a.views.split(","), a.size, a.out, f"{a.prefix}{item}_")
    for o in list(stage.objects):
        bpy.data.objects.remove(o)
    bpy.data.collections.remove(stage)
