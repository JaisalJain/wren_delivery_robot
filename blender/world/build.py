"""Builds the whole hotel from nothing and saves it as one Blender file.

    tools/render blender/world/build.py [--out FILE.blend] [--shell-only] [--live]

--live builds the real-time version instead: lighter props, everything joined by finish, and room for baked light.
"""
import argparse
import sys
import time
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_shell  # noqa: E402
import shell  # noqa: E402
from design import ROOT  # noqa: E402

FABRICS = ROOT / "assets/props/materials_fabric/materials_fabric.blend"


def link_collection(blend, name, parent):
    with bpy.data.libraries.load(str(blend), link=True, relative=True) as (src, dst):
        if name not in src.collections:
            raise KeyError(f"{blend.name} has no collection {name}")
        dst.collections = [name]
    ob = bpy.data.objects.new(name, None)
    ob.instance_type, ob.instance_collection = "COLLECTION", dst.collections[0]
    parent.objects.link(ob)
    return ob


def lay_runner(ob, parent):
    """Swaps the linked carpet for objects of this file, so its pile can show how people walk here."""
    import finishes
    seen = {}
    for src in list(ob.instance_collection.all_objects):
        c = src.copy()
        parent.objects.link(c)
        for slot in c.material_slots:
            if slot.material:
                m = slot.material
                slot.link = "OBJECT"
                slot.material = seen.get(m.name) or seen.setdefault(m.name, finishes.walked(m))
    bpy.data.objects.remove(ob)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "blender/world/the_solenne.blend"))
    ap.add_argument("--shell-only", action="store_true")
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    t = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out))      # saved first, so links to the libraries are relative
    scene = bpy.context.scene
    coll = bpy.data.collections.new("shell")
    scene.collection.children.link(coll)
    s = shell.build(coll)
    check_shell.check([o for o in coll.objects])
    if a.live:
        import live
        live.build(s, coll)
    else:
        ob = link_collection(FABRICS, "runner_fine", scene.collection)
        lay_runner(ob, scene.collection)
    if not (a.shell_only or a.live):
        import assemble
        assemble.build(s)
    bpy.ops.file.make_paths_relative()                  # so the file opens on any computer, with this folder beside it
    bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=True)
    print(f"saved {out} ({out.stat().st_size / 1e6:.1f} MB) in {time.time() - t:.0f} s")


main()
