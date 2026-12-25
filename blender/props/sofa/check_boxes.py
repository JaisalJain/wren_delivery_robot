"""Checks that all furniture stays inside its boxes in config/hotel_layout.yaml, because the robot plans around the boxes.

    tools/render blender/props/sofa/check_boxes.py

Every point must lie over one of the piece's boxes; whatever reaches the LiDAR's height (0.60 m) must lie inside a box that is as high
as that. Arms and seat edges between a low box's top and 0.57 m are allowed. Also prints where the LiDAR meets each piece, and triangles.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
import soft  # noqa: E402
import yaml  # noqa: E402

B, LIDAR, ARMS, SLACK = soft.SOLIDS, .60, .57, .0005
RULES = yaml.safe_load((soft.kit.ROOT / "blender/world/props.yaml").read_text())["placements"]
ALONG = {"room_101_window": 4.925, "room_107_window": 26.925}


def turn(x, y, yaw):
    return Matrix.Translation((x, y, 0)) @ Matrix.Rotation(math.radians(yaw), 4, "Z")


def on_solid(name, yaw, centred):
    b, f = B[name], (math.sin(math.radians(yaw)), -math.cos(math.radians(yaw)))
    x, y = (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2
    if not centred:
        x, y = x - f[0] * (b["x1"] - b["x0"]) / 2, y - f[1] * (b["y1"] - b["y0"]) / 2
    return turn(x, y, yaw)


def placed(name):
    """The same rule as blender/world/placements.py, for what stands on a box."""
    p = next(q for q in RULES if q["id"] == name)
    return on_solid(p["at"]["solid"], p.get("yaw", 0), p["at"].get("centred"))


PIECES = [   # file, collection, where, boxes
    ("sofa", "sofa", placed("sofa"), ["lobby_sofa", "lobby_sofa_back"]),
    ("armchairs", "west", placed("armchair_w"), ["armchair_west", "armchair_west_back"]),
    ("armchairs", "east", placed("armchair_e"), ["armchair_east", "armchair_east_back"]),
    ("armchairs", "room", placed("chair_101"), ["chair_101"]),
    ("armchairs", "room", placed("chair_107"), ["chair_107"]),
    ("lobby_table_rug", "table", placed("low_table"), ["lobby_table"]),
    ("window_seat", "alcove", placed("window_seat"), ["alcove_bench", "alcove_cushions_south", "alcove_cushions_north", "alcove_curtain_south", "alcove_curtain_north"]),
    ("window_seat", "wing_curtains", turn(21.8, B["wing_curtain_west"]["y1"], 0), ["wing_curtain_west", "wing_curtain_east"]),
    ("window_seat", "room_curtains_101", turn(B["curtain_101_south"]["x0"], ALONG["room_101_window"], 90), ["curtain_101_south", "curtain_101_north"]),
    ("window_seat", "room_curtains_107", turn(ALONG["room_107_window"], B["curtain_107_west"]["y0"], 180), ["curtain_107_west", "curtain_107_east"]),
    ("branches", "branches", placed("branches"), ["lobby_branches"]),
    ("bed", "bed", placed("bed_101"), ["bed_101", "pillows_101", "headboard_101"]),
    ("bed", "bed", placed("bed_107"), ["bed_107", "pillows_107", "headboard_107"]),
    ("bed", "nightstand", on_solid("nightstand_101", 0, False), ["nightstand_101"]),
    ("bed", "nightstand", on_solid("nightstand_107", -90, False), ["nightstand_107"]),
]
LIMITS = {"sofa": 25000, "west": 15000, "east": 15000, "room": 15000, "lift_doors": 6000, "alcove": 15000 + 8000, "wing_curtains": 8000, "room_curtains_101": 8000, "room_curtains_107": 8000,
          "table+rug": 6000, "branches": 12000, "bed+nightstand": 25000}


def points(file, coll):
    """Corners and edges of a whole collection in its own axes."""
    f = soft.kit.ROOT / f"assets/props/{file}/{file}.blend"
    if not f.exists():
        return None
    with bpy.data.libraries.load(str(f), link=True) as (src, dst):
        if coll not in src.collections:
            return None
        dst.collections = [coll]
    v, e, n = [], [], 0
    for o in dst.collections[0].objects:
        if o.type == "MESH":
            me = o.data
            e.append(np.array([q.vertices for q in me.edges]).reshape(-1, 2) + n)
            v.append(np.array([o.matrix_basis @ q.co for q in me.vertices]))
            n += len(me.vertices)
    count[coll] = soft.kit.count(dst.collections[0].objects)
    return np.vstack(v), np.vstack(e)


count, bad = {}, 0
for file, coll, M, names in PIECES:
    got = points(file, coll)
    if got is None:
        print(f"MISSING {file}/{coll}")
        bad += 1
        continue
    m = np.array(M)
    v, e = got[0] @ m[:3, :3].T + m[:3, 3], got[1]
    out = np.stack([np.max([B[n]["x0"] - v[:, 0], v[:, 0] - B[n]["x1"], B[n]["y0"] - v[:, 1], v[:, 1] - B[n]["y1"], 0 * v[:, 0]], 0) for n in names])
    high = np.stack([np.where((v[:, 2] <= B[n]["z1"] + SLACK) | (v[:, 2] < ARMS), 0, 9.0) for n in names])
    miss, near = (out + high).min(0), (out + high).argmin(0)
    a, b = v[e[:, 0]], v[e[:, 1]]
    c = (a[:, 2] - LIDAR) * (b[:, 2] - LIDAR) < 0
    t = ((LIDAR - a[c, 2]) / (b[c, 2] - a[c, 2]))[:, None]
    cut = (a[c] + t * (b[c] - a[c]))[:, :2]
    far = np.stack([np.max([B[n]["x0"] - cut[:, 0], cut[:, 0] - B[n]["x1"], B[n]["y0"] - cut[:, 1], cut[:, 1] - B[n]["y1"]], 0) + (B[n]["z1"] < LIDAR) for n in names])
    at = far.argmin(0)                                          # the box each point of the slice belongs to
    for k, n in enumerate(names):
        q, w = B[n], (near == k)
        worst = miss[w].max() if w.any() else 0.0
        ok = worst <= SLACK
        bad += not ok
        inside = cut[at == k] if len(cut) else cut
        see = "" if q["z1"] < LIDAR or not len(inside) else " | at 0.60 m, short of the box by mm: " + ", ".join(
            f"{s} {g * 1000:.0f}" for s, g in (("x0", inside[:, 0].min() - q["x0"]), ("x1", q["x1"] - inside[:, 0].max()), ("y0", inside[:, 1].min() - q["y0"]), ("y1", q["y1"] - inside[:, 1].max())))
        print(f"{'PASS' if ok else 'FAIL'} {n:22s} {coll:14s} outside by {worst * 1000:6.1f} mm, top {v[w, 2].max() if w.any() else 0:.3f} of {q['z1']:.2f}{see}")
for file, coll in (("lobby_table_rug", "rug"), ("lift_doors", "lift_doors")):
    got = points(file, coll)
    if got is None:
        print(f"MISSING {file}/{coll}")
        bad += 1
        continue
    v = got[0]
    if coll == "rug":
        at = placed("rug").translation
        end, ok = v[:, 1].max() + at.y, v[:, 1].max() + at.y <= 2.30 + 1e-4 and v[:, 2].max() < .02
        print(f"{'PASS' if ok else 'FAIL'} rug: x {v[:, 0].min() + at.x:.3f} to {v[:, 0].max() + at.x:.3f}, y {v[:, 1].min() + at.y:.3f} to {end:.3f} (limit 2.30), {v[:, 2].max() * 1000:.1f} mm thick")
    else:
        ok = v[:, 1].min() >= -.03 and v[:, 1].max() <= .0501
        print(f"{'PASS' if ok else 'FAIL'} lift_doors: {-v[:, 1].min() * 1000:.1f} mm in front of the wall line (limit 30), {v[:, 1].max() * 1000:.1f} mm behind (limit 50), x {v[:, 0].min():.3f} to {v[:, 0].max():.3f}, top {v[:, 2].max():.3f}")
    bad += not ok
for n, most in LIMITS.items():
    k = sum(count.get(q, 0) for q in n.split("+"))
    bad += k > most
    print(f"{'PASS' if k <= most else 'FAIL'} {n}: {k} triangles of {most}")
print("RESULT:", "all inside" if not bad else f"{bad} problems")
