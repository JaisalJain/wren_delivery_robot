"""Writes GLB files from door.blend, with picture-only materials that any viewer and Gazebo can show.

    tools/render blender/props/door/export.py [103 101 107 ...]

One complete closed door goes to door.glb, any other to door_NAME.glb. Bare brass stays in objects named metal_*.
"""
import sys
from pathlib import Path

import bpy

HERE = Path(__file__).resolve()
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "blender/props/materials_hard"))
import hotel_materials as hm  # noqa: E402

BLEND = ROOT / "assets/props/door/door.blend"
names = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
for name in names or ["103", "101", "107"]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(BLEND), link=False) as (src, dst):
        dst.collections = [f"door_{name}"]
    c = dst.collections[0]
    bpy.context.scene.collection.children.link(c)
    for o in c.objects:
        o.data = o.data.copy()
    hm.to_baked(c.objects)
    for o in c.objects:
        o.select_set(True)
    out = BLEND.with_name("door.glb" if name == "103" else f"door_{name}.glb")
    bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", use_selection=True, export_yup=False, export_apply=True, export_lights=False,
                              export_image_format="JPEG", export_image_quality=88)
    print("GLB", out.name, f"{out.stat().st_size / 1e6:.2f} MB")
