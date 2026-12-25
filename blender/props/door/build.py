"""Models the hotel's doors and saves assets/props/door/door.blend.

    tools/render blender/props/door/build.py

One collection per door, named like its room: door_101 to door_108 and door_linen. Origin: middle of the opening, on the back
plane of the recess, at floor level; the front faces -Y. export.py writes the GLB afterwards.
"""
import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lettering  # noqa: E402
import parts  # noqa: E402
from joinery import Matrix, Part, triangles, weigh  # noqa: E402
from sizes import DEPTH, FACE_Y, HALF, HINGE_X, HINGE_Y, LW, ROOMS, ROOT, SERVICE, THICK  # noqa: E402

sys.path.insert(0, str(ROOT / "blender/props/materials_hard"))
import hotel_materials as hm  # noqa: E402

OUT = ROOT / "assets/props/door/door.blend"
AIR = .0055                                 # between an open leaf and the frame it hangs on
GRAINS = {"a": (11, 0), "b": (23, 1), "c": (37, 0), "d": (41, 1), "e": (59, 0)}         # seed, half of the veneer picture
GRAIN_OF = {101: "d", 102: "a", 103: "b", 104: "c", 105: "a", 106: "b", 107: "e", 108: "c", "linen": "b"}
FRAME_OF = {102: "a", 103: "b", 104: "a", 105: "a", 106: "b", 108: "b", "linen": "b"}


OWN = {"door_enamel": ((.012, .009, .007), .42), "door_glass": ((.006, .0055, .005), .07), "door_ink": ((.62, .55, .44), .55)}    # colour, roughness


def material(name):
    if name not in OWN:
        return hm.load(name)[name]
    m = bpy.data.materials.get(name)
    if not m:
        m = bpy.data.materials.new(name)
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (*OWN[name][0], 1), OWN[name][1]
    return m


def mesh(part, name, matrix=None, **kw):
    me = part.mesh(name, matrix, **kw)
    for n in part.names:
        me.materials.append(material(n))
    return me


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wip = OUT.with_name("door_wip.blend")           # links are stored relative to it, and door.blend stays usable meanwhile
    bpy.ops.wm.save_as_mainfile(filepath=str(wip), check_existing=False)

    shared, fresh = {}, []

    def once(key, make):
        if key not in shared:
            shared[key] = make()
        return shared[key]

    def add(coll, name, me, at=(0, 0, 0)):
        o = bpy.data.objects.new(name, me)
        o.location = at
        coll.objects.link(o)
        fresh.append(o)
        return o

    for key in [*ROOMS, *[v[0] for v in SERVICE.values()]]:
        text = str(key) if key in ROOMS else dict(SERVICE.values())[key]
        is_open, h, g = ROOMS.get(key, False), 1, GRAIN_OF[key]
        coll = bpy.data.collections.new(f"door_{key}")
        sc.collection.children.link(coll)
        if is_open:
            h = 1 if HINGE_X[key] > 0 else -1
            hinge = (h * HALF, HINGE_Y, 0)
            # The leaf turned by 90 degrees round its hinges, into the room. Its shape is stored in that position.
            place = Matrix.Translation((0, AIR, 0)) @ Matrix.Rotation(-h * math.pi / 2, 4, "Z") @ Matrix.Translation((-h * LW / 2, 0, 0))
        else:
            hinge = (HALF, FACE_Y + THICK, 0)
            place = Matrix.Translation((-HALF, -THICK, 0))
        pose = f"{key}" if is_open else "closed"
        tag = f"open_{key}" if is_open else f"{key}"
        fr = "open" if is_open else FRAME_OF[key]
        frame = once(("frame", fr), lambda: mesh(parts.frame(dict(a=2, b=3, open=4)[fr], is_open), f"door_frame_{fr}"))
        if is_open and "door_frame_open" in bpy.data.objects:
            coll.objects.link(bpy.data.objects["door_frame_open"])
        else:
            add(coll, "door_frame_open" if is_open else f"door_frame_{key}", frame)
        add(coll, f"metal_threshold_{key}", once(("threshold", is_open), lambda: mesh(parts.threshold(*((.112, .212) if is_open else (.010, .110))), f"door_threshold_{'open' if is_open else 'closed'}")))
        add(coll, f"door_leaf_{tag}", once(("leaf", g, pose), lambda: mesh(parts.leaf(*GRAINS[g]), f"door_leaf_{g}", place)), hinge)
        brass, other = once(("fit", pose), lambda: [mesh(q, f"door_{n}_{pose}", place) for q, n in zip(parts.handles(h), ("handles", "fittings"))])
        add(coll, f"metal_handles_{key}", brass, hinge)
        add(coll, f"door_fittings_{key}", other, hinge)
        add(coll, f"metal_inlay_{key}", once(("inlay", pose), lambda: mesh(parts.inlay(), f"door_inlay_{pose}", place, sharp=60)), hinge)
        plate, ink = Part(100 + len(text) + sum(map(ord, text))), Part(1)
        lettering.plate(plate, ink, text, parts.PLATE_AT)
        add(coll, f"metal_number_{key}", mesh(plate, f"door_number_{key}", place, sharp=30, weld=1e-6), hinge)
        add(coll, f"door_number_fill_{key}", mesh(ink, f"door_number_fill_{key}", place), hinge)
        if is_open:
            add(coll, f"metal_hinges_{key}", mesh(parts.hinges(h), f"door_hinges_{key}"))
            add(coll, f"door_strike_{key}", mesh(parts.strike_holes(h), f"door_strike_{key}"))
        coll["size"] = "1.30 x 0.20 x 2.42 m, lever 0.02 m in front of y = 0"
        coll.asset_mark()

    done = set()
    for o in fresh:
        if o.data.name not in done and not o.data.name.startswith(("door_number", "door_strike")):
            weigh(o) if o.data.users == 1 else _weigh_shared(o)
        done.add(o.data.name)
    bpy.context.view_layer.update()
    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT), check_existing=False, relative_remap=True)
    wip.unlink(missing_ok=True)
    for c in sc.collection.children:
        n = {o.name: triangles(o.data) for o in c.objects}
        print("TRIS", c.name, sum(n.values()), n)
    print("saved", OUT, f"{OUT.stat().st_size / 1e6:.2f} MB")


def _weigh_shared(o):
    """A modifier cannot be applied to a mesh with several users, so it is worked out on a copy and swapped in."""
    users = [q for q in bpy.data.objects if q.data == o.data]
    old, name = o.data, o.data.name
    o.data = old.copy()
    weigh(o)
    for q in users:
        q.data = o.data
    bpy.data.meshes.remove(old)
    o.data.name = name


main()
