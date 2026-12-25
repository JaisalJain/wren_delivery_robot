"""Builds Wren: the Blender file, one GLB for each moving or separately coloured part, and the numbers that go with them.

    tools/render blender/robot/build_robot.py [--keep-blend]

Writes assets/robot/wren.blend, wren_*.glb and wren.json. The Blender file uses the hotel's full materials; the GLBs use
their picture-only versions, because Gazebo cannot run shader nodes.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import materials  # noqa: E402
import sets  # noqa: E402
from wren import BAY, CASTER, CONTACT, DEPTH, R, ROOT, SLOT, WHEEL, build  # noqa: E402

OUT = ROOT / "assets/robot"
OUT.mkdir(parents=True, exist_ok=True)
AT = {"wheel": [("left", (0, WHEEL["y"], WHEEL["radius"])), ("right", (0, -WHEEL["y"], WHEEL["radius"]))],
      "caster": [("front", (CASTER["x"], 0, CASTER["radius"])), ("back", (-CASTER["x"], 0, CASTER["radius"]))],
      "turret": [("", (0, 0, R["lidar_height"]))]}
AT["metal_wheel"], AT["metal_turret"] = AT["wheel"], AT["turret"]
OWN_ORIGIN = ("wheel", "metal_wheel", "caster")             # modelled around their own origin already


def objects(parts, collection):
    made = {}
    for name, g in parts.items():
        spots = AT.get(name, [("", (0, 0, 0))])
        first = None
        for tag, p in spots:
            label = name + (f"_{tag}" if tag else "")
            if first is None:
                o = first = g.to_object(label, collection, origin=(0, 0, 0) if name in OWN_ORIGIN else p)
                first.data.name = name
            else:
                o = bpy.data.objects.new(label, first.data)
                collection.objects.link(o)
            o.location = p
        made[name] = first
    return made


def export(parts):
    """One GLB for each part, around its own origin, in Gazebo's axes."""
    sets.reset()
    materials.make_for_gazebo()
    done = objects(parts, bpy.context.scene.collection)
    files = {}
    for name, o in done.items():
        keep = o.location.copy()
        o.location = (0, 0, 0)
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        path = OUT / f"wren_{name}.glb"
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_yup=False, export_lights=False,
                                  export_cameras=False, export_animations=False, export_image_format="AUTO", export_apply=True)
        o.location = keep
        files[name] = path
    return files


def facing(parts, views=60, rays=70):
    """Looks at Wren from all round and counts first hits on the back of a face. Gazebo hides those, so there must be none."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    V, F, M, n = [], [], [], 0
    for name, g in parts.items():
        for _, p in AT.get(name, [("", (0, 0, 0))]):
            v = g.points() + (np.array(p) if name in OWN_ORIGIN else 0)
            V.append(v); F += [tuple(i + n for i in f) for f in g.f]; M += [(name, m) for m in g.m]; n += len(v)
    tree = BVHTree.FromPolygons(np.vstack(V).tolist(), F)
    hits, wrong = 0, {}
    for i in range(views):
        z = -0.15 + 1.1 * (i + 0.5) / views
        a = i * 2.39996
        eye = Vector((1.6 * math.cos(a), 1.6 * math.sin(a), 0.3 + 1.3 * z))
        fwd = (Vector((0, 0, 0.3)) - eye).normalized()
        side = fwd.cross(Vector((0, 0, 1))).normalized(); up = side.cross(fwd)
        for u in np.linspace(-0.24, 0.24, rays):
            for v in np.linspace(-0.24, 0.24, rays):
                d = (fwd + side * u + up * v).normalized()
                _, nrm, k, _ = tree.ray_cast(eye, d)
                if k is None:
                    continue
                hits += 1
                if nrm.dot(d) > 0.02:
                    wrong[M[k]] = wrong.get(M[k], 0) + 1
    print("faces seen from outside:", hits, "rays; from behind:", sum(wrong.values()), wrong)
    return hits, sum(wrong.values())


def numbers(parts, files):
    r3 = lambda v: [round(float(x), 4) for x in v]
    t = lambda n: parts[n].triangles()
    visuals = []
    for name, path in files.items():
        spots = AT.get(name, [("", (0, 0, 0))])
        p = parts[name].points()
        off = np.array(spots[0][1]) if name not in OWN_ORIGIN else np.zeros(3)
        visuals.append(dict(name=name, file=path.name, at=[r3(q) for _, q in spots], triangles=t(name), min=r3(p.min(0) - off), max=r3(p.max(0) - off)))
    w = BAY["wall"]
    floor = BAY["z0"] + w + 0.0025
    full = parts["body"].points()
    base = full[full[:, 2] < 0.1555 + 1e-4]
    top = full[full[:, 2] > 0.2125]
    mid = full[(full[:, 2] > 0.1575) & (full[:, 2] < 0.1990)]
    box = lambda n, p, z0, z1: dict(name=n, shape="box", size=r3([p[:, 0].max() - p[:, 0].min(), p[:, 1].max() - p[:, 1].min(), z1 - z0]),
                                    centre=r3([(p[:, 0].max() + p[:, 0].min()) / 2, 0, (z0 + z1) / 2]))
    H, TOP = R["body_height"], R["total_height"]
    return dict(
        visuals=visuals,
        triangles_total=sum(t(n) * len(AT.get(n, [0])) for n in parts),
        collision=[box("base", base, 0.045, 0.1555), box("shoulder", mid, 0.1555, 0.2125), box("cabinet", top, 0.2125, H),
                   dict(name="turret", shape="cylinder", radius=0.07, length=round(TOP - H, 4), centre=r3([0, 0, (H + TOP) / 2])),
                   dict(name="wheel", shape="cylinder", radius=WHEEL["radius"], length=WHEEL["width"], axis="y", centre=[r3(q) for _, q in AT["wheel"]]),
                   dict(name="caster", shape="sphere", radius=CASTER["radius"], centre=[r3(q) for _, q in AT["caster"]])],
        camera=dict(x=R["camera_forward"], z=R["camera_height"], tilt_deg=0, hfov_deg=R["camera_hfov"]),
        depth_camera=dict(x=DEPTH["x"], z=DEPTH["z"], tilt_deg=DEPTH["tilt"], hfov_deg=DEPTH["hfov"], vfov_deg=DEPTH["vfov"]),
        lidar=dict(x=0, z=R["lidar_height"], open_from=round(SLOT[0], 4), open_to=round(SLOT[1], 4), stem_radius=0.0235),
        charging=dict(x=[-CONTACT["length"] / 2, CONTACT["length"] / 2], y=[-CONTACT["y"], CONTACT["y"]], width=CONTACT["width"], above_floor=CONTACT["clear"]),
        bay=dict(x=r3([BAY["x0"] + w, BAY["x1"] - w]),
                 bottle_side=dict(y=[0.0, 0.147], floor=round(floor, 4), clear_height=round(BAY["z1"] - w - floor, 4)),
                 shelf_side_floor=dict(y=[-0.147, 0.0], floor=round(floor, 4), clear_height=round(0.357 - floor, 4)),
                 shelf=dict(y=[-0.145, -0.008], floor=0.3714, clear_height=round(BAY["z1"] - w - 0.3714, 4)),
                 note="Above z = 0.42 the front of the bay rakes back with the screen, by 0.65 m for each metre of height."))


def readme(spec):
    mm = lambda v: f"{v * 1000:.0f}"
    at = lambda q: "(" + ", ".join(f"{x:g}" for x in q) + ")"
    rows = "\n".join(f"| `{v['name']}` | `{v['file']}` | {'; '.join(at(q) for q in v['at'])} | "
                     f"{' x '.join(mm(b - a) for a, b in zip(v['min'], v['max']))} | {v['triangles']:,} |" for v in spec["visuals"])
    hit = []
    for c in spec["collision"]:
        where = "; ".join(at(q) for q in (c["centre"] if isinstance(c["centre"][0], list) else [c["centre"]]))
        size = " x ".join(f"{x:g}" for x in c["size"]) if c["shape"] == "box" else f"radius {c['radius']:g}" + (f", length {c['length']:g}" if "length" in c else "")
        hit.append(f"| {c['name']} | {c['shape']} | {size} | {where} |")
    b, d, s, c = spec["bay"], spec["depth_camera"], spec["lidar"], spec["charging"]
    return f"""# Wren

Wren's exterior, built by `blender/robot/build_robot.py`. Change the script, not these files. All numbers here are also in `wren.json`.

Metres, unless a table says millimetres. Axes: x forward, y left, z up. Origin: on the floor, midway between the driven wheels.

| File | What it is |
| --- | --- |
| `wren.blend` | The whole robot in the collection `wren`, with every part under the empty `wren`. Move that empty to move Wren. Uses the hotel's shared materials by link |
| `wren_*.glb` | One part each, for Gazebo, with z up |
| `wren.json` | Positions, sizes, collision shapes, sensor windows and the space in the bay |

## Parts
| Part | File | Origin, from Wren's own origin | Size, mm | Triangles |
| --- | --- | --- | --- | --- |
{rows}

{spec['triangles_total']:,} triangles in all, counting the wheels and casters twice.

- **Wheels** turn about y through their origin. **Casters** swivel about z through theirs, which lies at axle height; the wheels trail 12 mm behind it.
- **Turret:** its origin is the middle of the LiDAR's scan plane.
- **Brass** is in the `metal_*` files. Gazebo shows metal black unless the visual has an SDF material with an environment map.
- **Light band:** one object with one plain material, no pictures. Never bake light into it: the baked light would replace the glow.
  Give its visual a plain SDF material with ambient, diffuse and emissive. To change the colour while Gazebo runs, send a
  `gz.msgs.MaterialColor` on `/world/<world>/material_color`, with the visual's name, type `VISUAL` and the same three colours.
- Leave the SDF material out for all other parts. It would replace their own.

## Collision shapes
| Part | Shape | Size | Centre |
| --- | --- | --- | --- |
{chr(10).join(hit)}

## Keep clear for the sensors
- **LiDAR** at z = {s['z']:g}: the turret is open all round from z = {s['open_from']:g} to {s['open_to']:g}, except for a stem of radius {s['stem_radius']:g} on the axis.
  Keep the LiDAR's shortest distance above that radius.
- **Tag camera** at x = {spec['camera']['x']:g}, z = {spec['camera']['z']:g}, level. **Depth camera** at x = {d['x']:g}, z = {d['z']:g}, tilted {d['tilt_deg']:g} degrees down.
  Both sit behind the smoked glass. The glass has a face on the outside only, so in Gazebo the cameras look straight through it.
- `blender/robot/sensor_check.py` proves all of this. Run it again after any change to the shape.

## Charging
Two sprung brass shoes under the body, out of sight, at y = {c['y'][0]:g} and {c['y'][1]:g}, from x = {c['x'][0]:g} to {c['x'][1]:g}. Each is {mm(c['width'])} mm wide and is drawn
raised, {mm(c['above_floor'])} mm above the floor. The brass strips in the floor under the dock belong at the same y, running along x.

## The bay
Between x = {b['x'][0]:g} and {b['x'][1]:g}. {b['note']}

| Place | y | Stand things on z | Clear height, mm |
| --- | --- | --- | --- |
| Left, for upright bottles | {b['bottle_side']['y'][0]:g} to {b['bottle_side']['y'][1]:g} | {b['bottle_side']['floor']:g} | {mm(b['bottle_side']['clear_height'])} |
| Right, under the shelf | {b['shelf_side_floor']['y'][0]:g} to {b['shelf_side_floor']['y'][1]:g} | {b['shelf_side_floor']['floor']:g} | {mm(b['shelf_side_floor']['clear_height'])} |
| Right, on the shelf | {b['shelf']['y'][0]:g} to {b['shelf']['y'][1]:g} | {b['shelf']['floor']:g} | {mm(b['shelf']['clear_height'])} |

## Credits
Lacquer, walnut, brass, glass, rubber, steel and leather come from `assets/props/materials_hard` and `assets/props/materials_fabric`, which list
their sources. The lettering is Linux Libertine Display (SIL Open Font License), turned into shapes.
"""


parts = build("stereo")
print({k: g.triangles() for k, g in parts.items()})
facing(parts)
files = export(parts)
spec = numbers(parts, files)
(OUT / "wren.json").write_text(json.dumps(spec, indent=1) + "\n")
(OUT / "README.md").write_text(readme(spec))
print("triangles in all:", spec["triangles_total"])
for f in files.values():
    print(f"{f.name:24s} {f.stat().st_size / 1e6:6.2f} MB")

if "--keep-blend" not in sys.argv:
    sets.reset()
    bpy.context.scene.unit_settings.length_unit = "METERS"
    blend = OUT / "wren.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))             # first, so that linked materials get relative paths
    materials.make()
    c = bpy.data.collections.new("wren")
    bpy.context.scene.collection.children.link(c)
    root = bpy.data.objects.new("wren", None)
    root.empty_display_type, root.empty_display_size = "ARROWS", 0.15
    c.objects.link(root)
    objects(parts, c)
    for o in c.objects:
        if o is not root:
            o.parent = root
    c.asset_mark()
    bpy.ops.file.make_paths_relative()
    bpy.ops.wm.save_mainfile(compress=True)
    print("saved", blend)
