"""Photographs the niche at the end of a corridor of the hotel's size, lit by its own hidden lamp and the corridor's coves.

    tools/render --blend assets/props/niche_sculpture/niche_sculpture.blend blender/props/niche_sculpture/render.py
        [--views front,left,far,close] [--samples 96] [--size 700] [--live] [--prefix TEXT] [--out FOLDER]
"""
import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Matrix

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tag_panel"))
import kit  # noqa: E402
import studio  # noqa: E402
from design import CFG, JOINS  # noqa: E402

J = JOINS["niche_sculpture"]
W, H, SILL = J["opening"][0] / 2, J["opening"][1], J["sill_z"]
# point looked at, distance, turn, tilt, lens, width / height, stop
VIEWS = {"front": ((0, 0, .52), 2.6, 0, 1, 50, .8, 8), "left": ((0, .06, .46), 1.9, -34, 4, 50, .8, 8), "right": ((0, .06, .46), 1.9, 40, 6, 50, .8, 8),
         "far": ((0, 0, .05), 13.5, 1.2, 1, 50, 1.6, 11), "close": ((-.01, .12, .52), .85, 22, 6, 60, .85, 8),
         "low": ((0, .05, .60), 1.5, 12, -36, 45, .8, 8)}

ap = argparse.ArgumentParser()
ap.add_argument("--views", default="front,left,far,close")
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--size", type=int, default=700)
ap.add_argument("--live", action="store_true")
ap.add_argument("--prefix", default="")
ap.add_argument("--out", default=str(kit.ROOT / "generated/renders/niche_sculpture"))
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

sc = bpy.context.scene
studio.quality(sc, a.samples)
studio.colours(sc)
sc.cycles.use_light_tree = True
for c in list(sc.collection.children):
    c.hide_render = c.name != "niche_sculpture" + ("" if a.live else "_fine")
corridor = CFG["building"]["corridor"]
long, wide = corridor["x"][1] - corridor["x"][0], corridor["y"][1] - corridor["y"][0]
studio.WIDE, studio.LONG = long, wide / 2
stage = studio.room(sc, -SILL)
bpy.data.objects.remove(stage.objects["wall"])
x, lo, hi = wide / 2, -SILL, studio.HIGH - SILL
dado = 1.05 - SILL
for n, (x0, x1, z0, z1) in enumerate(((-x, -W, dado, hi), (W, x, dado, hi), (-W, W, dado, 0), (-W, W, H, hi))):
    studio.panel(stage, f"wall_{n}", [(x0, 0, z0), (x1, 0, z0), (x1, 0, z1), (x0, 0, z1)], "plaster_ivory")
studio.panel(stage, "wall_dado", [(-x, -.01, lo), (x, -.01, lo), (x, -.01, dado), (-x, -.01, dado)], "walnut_veneer")
for o in stage.objects:
    if o.type == "LIGHT":               # the coves run the whole length
        o.data.size_y, o.data.energy = long - .4, o.data.energy * long / wide * .75
mark = next(o for o in bpy.data.collections["niche_sculpture"].objects if o.name.startswith("light_0")).location
kit.lights.strip(stage, "lamp", Matrix.Translation(mark) @ Matrix.Rotation(0.4363, 4, "X"), .5, .01, kit.lights.LUMENS["niche"])
studio.shoot(sc, stage, VIEWS, a.views.split(","), a.size, a.out, a.prefix)
