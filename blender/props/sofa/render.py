"""Photographs the furniture in a piece of the lobby.

    tools/render blender/props/sofa/render.py --view seats|lifts|rest [--samples 96] [--size 1200] [--out FOLDER]
"""
import argparse
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cabinet"))
import kit  # noqa: E402
import studio  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--view", default="seats")
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--size", type=int, default=1200)
ap.add_argument("--out", default="")
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
SETS = {   # prop, collection, place, turn
    "seats": [("sofa", "sofa", (0, -.02, 0), 0), ("armchairs", "west", (-1.50, -1.52, 0), 52), ("armchairs", "east", (1.42, -1.62, 0), -58),
              ("armchairs", "room", (2.35, -.72, 0), -22), ("lobby_table_rug", "table", (0, -1.55, 0), 0), ("lobby_table_rug", "rug", (0, -1.55, 0), 0)],
    "lifts": [("lift_doors", "lift_doors", (0, 0, 0), 0)],
    "rest": [("bed", "bed", (-1.55, -.02, 0), 0), ("bed", "nightstand", (-.10, -.02, 0), 0), ("window_seat", "wing_curtains", (1.60, -.005, 0), 0),
             ("branches", "branches", (.45, -.32, 0), 0), ("window_seat", "alcove", (2.05, -.40, 0), 0), ("lobby_table_rug", "table", (1.35, -1.75, 0), 0),
             ("lobby_table_rug", "rug", (1.35, -1.75, 0), 0)],
}
VIEWS = {"seats": ((.30, -.95, .42), 4.4, 4, 15, 34, 1.6, 11), "lifts": ((0, 0, 1.16), 4.4, -17, 2, 44, .8, 11), "rest": ((.35, -.95, .72), 4.5, 7, 16, 26, 1.6, 13)}
sc = bpy.context.scene
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
studio.quality(sc, a.samples)
studio.camera_colours(sc)
studio.WIDE = 5.5                                       # as deep as the lobby
stage = studio.room(sc)
bpy.data.objects.remove(bpy.data.objects["runner"])
floor = bpy.data.objects["floor"]
floor.location.z = -studio.STONE_Z - .0005
floor.data.materials[0] = kit.hm.load("travertine_slabs")["travertine_slabs"]
studio.lights.spot(stage, "near", Vector((.6, -3.0, studio.CEILING - .01)), (.2, -.9, .4), .7 * studio.lights.LUMENS["beam"], 70, 1.0)
if a.view == "lifts":                                   # the opening for the doors
    for n in ("flutes", "skirting", "cap", "metal_rail", "wall"):
        me = bpy.data.objects[n].data
        bm = bmesh.new()
        bm.from_mesh(me)
        for co, no in (((-.61, 0, 0), (1, 0, 0)), ((.61, 0, 0), (1, 0, 0)), ((0, 0, 2.31), (0, 0, 1))):
            bmesh.ops.bisect_plane(bm, geom=[*bm.verts, *bm.edges, *bm.faces], plane_co=co, plane_no=no)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if abs((c := f.calc_center_median()).x) < .61 and c.z < 2.31], context="FACES")
        bm.to_mesh(me)
        bm.free()
for prop, coll, at, yaw in SETS[a.view]:
    if (kit.ROOT / f"assets/props/{prop}/{prop}.blend").exists():
        got = studio.bring(f"assets/props/{prop}/{prop}.blend", coll)
        studio.place(stage, got[coll], at, yaw)
studio.photograph(sc, stage, VIEWS, [a.view], a.size, Path(a.out or kit.ROOT / "generated/renders/furniture"))
