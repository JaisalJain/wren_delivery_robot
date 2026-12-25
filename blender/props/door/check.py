"""Measures the doors against the floor plan and the fitting sizes. Exit code 1 when anything is off.

    tools/render --blend assets/props/door/door.blend blender/props/door/check.py
"""
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sizes import (CFG, DEPTH, FACE_Y, FRAME_TOP, FRAME_X, GAP, HALF, HIGH, LEVER_REACH, PLATE, PLATE_Z, ROOMS, SUNK, THICK, WIDE)  # noqa: E402
from design import PLAN  # noqa: E402

LIMIT, bad = 15000, 0
YAW = {"north": 0, "south": 180, "east": -90}


def say(ok, text):
    global bad
    bad += not ok
    print("CHECK", "ok  " if ok else "FAIL", text)


def box(objects, matrix=Matrix()):
    p = [matrix @ o.matrix_world @ v.co for o in objects for v in o.data.vertices]
    return [min(q[k] for q in p) for k in range(3)], [max(q[k] for q in p) for k in range(3)]


def near(a, b, tol=.0006):
    return abs(a - b) <= tol


solids = {b["name"]: b for b in PLAN["solids"]}
grains = {}
for c in sorted(bpy.data.collections, key=lambda q: q.name):
    if c.library or not c.name.startswith("door_"):
        continue
    n, name = {o.name: o for o in c.objects}, c.name[5:]
    room = int(name) if name.isdigit() else None
    is_open = ROOMS.get(room, False)
    frame = n["door_frame_open" if is_open else f"door_frame_{name}"]
    leaf = n[f"door_leaf_open_{name}" if is_open else f"door_leaf_{name}"]
    for o in c.objects:
        if any(abs(a - b) > 1e-6 for a, b in zip(o.matrix_world.to_3x3().row[0], (1, 0, 0))) or o.scale[:] != (1, 1, 1):
            say(False, f"{o.name}: transform not applied")
    tris = sum(len(p.vertices) - 2 for o in c.objects for p in o.data.polygons)
    say(tris <= LIMIT, f"{c.name}: {tris} triangles of {LIMIT}")
    lo, hi = box([frame])
    say(all(near(a, b) for a, b in zip((lo[0], lo[1], hi[0], hi[1], hi[2]), (-FRAME_X, 0, FRAME_X, DEPTH, FRAME_TOP))) and -.012 < lo[2] <= 0,
        f"{frame.name}: x {lo[0]:.4f} {hi[0]:.4f}, y {lo[1]:.4f} {hi[1]:.4f}, z {lo[2]:.4f} {hi[2]:.4f}")
    # Clear opening in front of the stop (closed) or the rebate (open). The jamb is straight, so its points are at its front edge and its end.
    deep = .15 if is_open else FACE_Y + THICK
    v = [q.co for q in frame.data.vertices if .0015 < q.co.y < deep]
    left, right = max(q.x for q in v if q.x < 0), min(q.x for q in v if q.x > 0)
    head = min(q.z for q in v if abs(q.x) < HALF - .05) if any(abs(q.x) < HALF - .05 for q in v) else min(q.z for q in v if q.z > 1)
    say(near(right - left, WIDE) and near(head, HIGH), f"{frame.name}: opening {right - left:.4f} x {head:.4f}")
    lo, hi = box([leaf])
    if is_open:
        d = next(r for r in CFG["rooms"] if r["number"] == room)
        q = PLAN["rooms"][room]
        r = {"north": lambda x, y: (x, y), "south": lambda x, y: (-x, -y), "east": lambda x, y: (y, -x)}[d["wall"]]
        b = CFG["building"]
        line = {"north": b["corridor"]["y"][1], "south": -b["corridor"]["y"][0], "east": b["wing"]["x"][1]}[d["wall"]] + CFG["doors"]["recess_depth"]
        cx, cy = {"north": (d["center"], line), "south": (d["center"], -line), "east": (line, d["center"])}[d["wall"]]
        pts = [r(x, y) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])]
        x0, x1, y0, y1 = cx + min(p[0] for p in pts), cx + max(p[0] for p in pts), cy + min(p[1] for p in pts), cy + max(p[1] for p in pts)
        s = solids[f"door_leaf_{room}"]
        slack = [x0 - s["x0"], s["x1"] - x1, y0 - s["y0"], s["y1"] - y1]
        say(all(-.0002 <= k <= .008 for k in slack), f"{leaf.name}: inside its box in the plan, spare on each side {['%.4f' % k for k in slack]}")
        say(near(leaf.location.y, DEPTH) and near(abs(leaf.location.x), HALF), f"{leaf.name}: hinge line at {leaf.location.x:.3f}, {leaf.location.y:.3f}")
        handle = n[f"metal_handles_{name}"]
    else:
        say(near(lo[1], FACE_Y) and near(hi[1] - lo[1], THICK) and near(hi[0] - lo[0], WIDE - 2 * GAP) and near(hi[2], HIGH - GAP),
            f"{leaf.name}: {hi[0] - lo[0]:.4f} x {hi[2] - lo[2]:.4f} x {hi[1] - lo[1]:.4f}, face at y {lo[1]:.4f}, gaps {right - hi[0]:.4f} {lo[0] - left:.4f} {HIGH - hi[2]:.4f}")
    low = min((o.matrix_world @ q.co).y for o in c.objects for q in o.data.vertices if (o.matrix_world @ q.co).z < .9)
    far = min((o.matrix_world @ q.co).y for o in c.objects for q in o.data.vertices)
    say(low >= -1e-5 and far >= -LEVER_REACH, f"{c.name}: nothing before y = 0 below 0.9 m ({low:.4f}); furthest forward {far:.4f}")
    a, b = box([n[f"metal_number_{name}"]])
    mid = [(p + q) / 2 for p, q in zip(a, b)]
    if not is_open:
        say(near(mid[0], 0) and near(mid[2], PLATE_Z), f"metal_number_{name}: middle at x {mid[0]:.4f}, z {mid[2]:.4f}")
    grains[name] = leaf.data.name
    # No two things may share the same space: leaf against frame
    from mathutils.bvhtree import BVHTree
    trees = []
    for o in (frame, leaf):
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.transform(o.matrix_world)
        trees.append(BVHTree.FromBMesh(bm))
        bm.free()
    say(not trees[0].overlap(trees[1]), f"{c.name}: leaf clear of the frame")
print("GRAIN", grains)
for a, b in (("102", "104"), ("104", "106"), ("103", "105"), ("101", "103"), ("107", "108"), ("linen", "102"), ("103", "104"), ("105", "106")):
    say(grains[a] != grains[b], f"doors {a} and {b} are cut from different wood")
for i in bpy.data.libraries:
    say(i.filepath.startswith("//"), f"linked by a relative path: {i.filepath}")
for i in bpy.data.images:
    say(i.library is not None or not i.filepath or i.filepath.startswith("//"), f"image path {i.filepath}")
sys.exit(1 if bad else 0)
