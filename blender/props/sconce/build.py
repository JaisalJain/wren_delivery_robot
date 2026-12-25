"""Models the corridor sconce and saves assets/props/sconce/sconce.blend.

    tools/render blender/props/sconce/build.py

The collection sconce_fine is for Cycles: its shade lets the lamp's light through. The collection sconce is for real time: its
shade glows by a picture, which export.py bakes afterwards together with the GLB.
"""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shapes as sh  # noqa: E402
import looks  # noqa: E402

OUT = sh.ROOT / "assets/props/sconce/sconce.blend"


def weigh(obj):
    """Shade by the large faces, so flats stay flat and only the bevels turn."""
    m = obj.modifiers.new("weighted", "WEIGHTED_NORMAL")
    m.keep_sharp, m.weight = True, 60
    bpy.context.view_layer.objects.active = obj
    with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
        bpy.ops.object.modifier_apply(modifier=m.name)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT), check_existing=False)       # so that links are stored relative to it

    def coll(name, note):
        c = bpy.data.collections.new(name)
        sc.collection.children.link(c)
        c["note"] = note
        return c

    live = coll("sconce", "Real-time version. Origin: centre of the back plate, on the plaster.")
    fine = coll("sconce_fine", "For path-traced pictures. Same outline and origin.")
    light = coll("sconce_light", "The lamp itself, at light_0. Use it with either version.")

    def add(c, name, skin, mats, sharp=38.0):
        o = bpy.data.objects.new(name, skin.mesh(name, sharp))
        c.objects.link(o)
        for m in mats:
            o.data.materials.append(m)
        return o

    cut = looks.quiet_cut(sh.AROUND / sh.CLOTH, (sh.SHADE_Z[1] - sh.SHADE_Z[0]) / sh.CLOTH)
    print("cloth cut at", cut)
    for c, is_live, end in ((live, True, ""), (fine, False, "_fine")):
        metal = add(c, "metal_sconce" + end, sh.brass(is_live), looks.brass(is_live))
        if not is_live:                                        # the shared brass finds its own worn edges here
            metal.data.polygons.foreach_set("material_index", [0] * len(metal.data.polygons))
        weigh(metal)
        shade = sh.Skin()
        if is_live:
            sh.shade_live(shade)
        else:
            sh.shade_fine(shade, cut=cut)
        o = add(c, "glow_sconce_shade" + end, shade, [looks.shade_live()] if is_live else [looks.linen(), looks.lining()], 60 if is_live else 180)
        if is_live:
            o["cut"] = cut                                     # export.py cuts the same piece of cloth for its pictures
            weigh(o)
        add(c, "glow_sconce_bulb" + end, sh.bulb(is_live), [looks.bulb_live() if is_live else looks.bulb_fine()], 180)

    e = bpy.data.objects.new("light_0", None)
    e.empty_display_type, e.empty_display_size = "PLAIN_AXES", .02
    e.location = (0, sh.LAMP_Y, sh.LIGHT_Z)
    live.objects.link(e)
    fine.objects.link(e)
    lamp = bpy.data.lights.new("lamp_sconce", "POINT")
    lamp.energy, lamp.shadow_soft_size = looks.WATTS, looks.LAMP_RADIUS
    lamp.color = looks.warm(looks.KELVIN)
    o = bpy.data.objects.new("lamp_sconce", lamp)
    o.location = e.location
    light.objects.link(o)

    for c in (live, fine):
        c.asset_mark()
    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT), check_existing=False, relative_remap=True)
    for c in (live, fine):
        n = {q.name: sum(len(p.vertices) - 2 for p in q.data.polygons) for q in c.objects if q.type == "MESH"}
        print("TRIS", c.name, sum(n.values()), n)


main()
