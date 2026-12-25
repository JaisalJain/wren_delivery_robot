"""Makes sure a saved hotel opens on its own: every linked library, picture and object is found, all by relative paths.

    tools/render --blend blender/world/the_solenne.blend blender/world/check_file.py
"""
from pathlib import Path

import bpy

bad = []
for lib in bpy.data.libraries:
    f = Path(bpy.path.abspath(lib.filepath, library=lib.parent))
    if not lib.filepath.startswith("//"):
        bad.append(f"library by absolute path: {lib.filepath}")
    if not f.exists():
        bad.append(f"library not found: {f}")
pictures = 0
for im in bpy.data.images:
    if im.source not in ("FILE", "TILED") or im.packed_file:
        continue
    pictures += 1
    if not Path(bpy.path.abspath(im.filepath, library=im.library)).exists():
        bad.append(f"picture not found: {im.filepath} ({im.library.filepath if im.library else 'this file'})")
    if im.library is None and not im.filepath.startswith("//"):
        bad.append(f"picture by absolute path: {im.filepath}")
for kind in ("objects", "meshes", "materials", "collections", "node_groups", "images"):
    bad += [f"missing from its library: {kind} {d.name}" for d in getattr(bpy.data, kind) if getattr(d, "is_missing", False)]
empty = [o.name for o in bpy.data.objects if o.instance_type == "COLLECTION" and (o.instance_collection is None or not len(o.instance_collection.all_objects))]
bad += [f"nothing in it: {n}" for n in empty]
if "Wren" not in bpy.data.objects:
    bad.append("Wren is not standing in it")
size = Path(bpy.data.filepath).stat().st_size / 1e6
if size > 50:
    bad.append(f"too large for git: {size:.0f} MB")
print(f"{Path(bpy.data.filepath).name}: {size:.1f} MB, {len(bpy.data.objects)} objects, {len(bpy.data.libraries)} libraries, {pictures} pictures")
for b in bad:
    print("  problem:", b)
print("everything found" if not bad else f"{len(bad)} problems")
raise SystemExit(1 if bad else 0)
