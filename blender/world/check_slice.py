"""Cuts the assembled hotel at the height of the LiDAR and compares every object with its box in the layout file.

    tools/render --blend HOTEL.blend blender/world/check_slice.py [--height 0.60] [--allow 0.03] [--strict]

Wren's map shows what crosses this height, so an object must end where its box does. For each object it prints how far it
stands out of its box and how far it stays behind each of the box's sides (metres). Sides against a wall do not count.
"""
import argparse
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from design import CFG, PLAN, PROPS  # noqa: E402

SKIP = ("Wren", "view", "tag_", "light_", "runner", "skyline")


def cut(me, matrix, z):
    """Points where the edges of a mesh cross the plane."""
    v = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", v)
    v = v.reshape(-1, 3) @ np.array(matrix)[:3, :3].T + np.array(matrix)[:3, 3]
    if not len(v) or v[:, 2].min() > z or v[:, 2].max() < z:
        return np.empty((0, 2))
    e = np.empty(len(me.edges) * 2, "i4")
    me.edges.foreach_get("vertices", e)
    a, b = v[e[::2]], v[e[1::2]]
    c = (a[:, 2] - z) * (b[:, 2] - z) < 0
    a, b = a[c], b[c]
    t = (z - a[:, 2]) / (b[:, 2] - a[:, 2])
    return (a + (b - a) * t[:, None])[:, :2]


def outside(p, boxes):
    """How far each point is from the nearest of the boxes, seen from above."""
    d = np.full(len(p), np.inf)
    for b in boxes:
        dx = np.maximum(np.maximum(b["x0"] - p[:, 0], p[:, 0] - b["x1"]), 0)
        dy = np.maximum(np.maximum(b["y0"] - p[:, 1], p[:, 1] - b["y1"]), 0)
        d = np.minimum(d, np.hypot(dx, dy))
    return d


def behind(z, boxes, allow):
    """Looks straight at every open side of every box, as the LiDAR would, and measures where the first surface is."""
    scene, dg, rows = bpy.context.scene, bpy.context.evaluated_depsgraph_get(), []
    hide = [o for o in scene.objects if o.name.startswith(SKIP)]
    for o in hide:
        o.hide_viewport = True
    dg = bpy.context.evaluated_depsgraph_get()
    inside = lambda x, y: any(b["x0"] <= x <= b["x1"] and b["y0"] <= y <= b["y1"] for b in boxes)
    for b in boxes:
        for side, (nx, ny) in {"west": (-1, 0), "east": (1, 0), "south": (0, -1), "north": (0, 1)}.items():
            gaps, along = [], (b["y0"], b["y1"]) if nx else (b["x0"], b["x1"])
            for t in np.arange(along[0] + .02, along[1] - .02, .02):
                x, y = (b["x1"] if nx > 0 else b["x0"], t) if nx else (t, b["y1"] if ny > 0 else b["y0"])
                if any(inside(x + nx * k, y + ny * k) for k in (.02, .1, .2, .3)) or not in_rooms(x + nx * .45, y + ny * .45):
                    continue
                hit, at, *_ = scene.ray_cast(dg, (x + nx * .3, y + ny * .3, z), (-nx, -ny, 0), distance=1.5)
                gaps.append(((x - at[0]) * nx + (y - at[1]) * ny) if hit else 9.0)
            if gaps:
                g = np.array(gaps)
                rows.append((f"{b['name']} {side}", len(g), float(np.median(g)), float(g.max()), float(g.min()), float((np.abs(g) > allow).mean())))
    for o in hide:
        o.hide_viewport = False
    return rows


def in_rooms(x, y):
    """Where Wren can see: lobby, corridor, wing, the window seat, and the rooms whose doors stand open."""
    c = CFG["building"]
    seen = [c["lobby"], c["corridor"], c["wing"], c["alcove"]] + [r["interior"] for r in CFG["rooms"] if r["open"]]
    return any(r["x"][0] <= x <= r["x"][1] and r["y"][0] <= y <= r["y"][1] for r in seen)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--height", type=float, default=PLAN.get("lidar_height", 0.60))
    ap.add_argument("--allow", type=float, default=0.03)
    ap.add_argument("--strict", action="store_true", help="fail when something is out of line")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    z, found = a.height, {}
    for q in bpy.context.evaluated_depsgraph_get().object_instances:
        o = q.object
        if o.type != "MESH":
            continue
        name = q.parent.name if q.is_instance and q.parent else o.name
        if name.startswith(SKIP):
            continue
        p = cut(o.data, q.matrix_world, z)
        if len(p):
            found.setdefault(name, []).append(p)
    at_height = lambda bs: [b for b in bs if b["z0"] < z < b["z1"]]
    walls, solids = at_height(PLAN["walls"]), {b["name"]: b for b in at_height(PLAN["solids"])}
    home = {p["id"]: p["at"]["solid"] for p in PROPS["placements"] if "solid" in p["at"]}
    bad, met = 0, set()
    print(f"slice at {z:.2f} m: {len(found)} objects cross it")
    for name, parts in sorted(found.items()):
        p = np.concatenate(parts)
        own = [s for s in solids.values() if (outside(p, [s]) == 0).any()] if name in home else []      # a bed fills three boxes
        met |= {s["name"] for s in solids.values() if (outside(p, [s]) < 1e-6).any()}
        b = own[0] if len(own) == 1 else None
        out = outside(p, own or walls + list(solids.values())).max()
        line, worst = f"  {name:22s} out {out * 1000:5.0f} mm", out
        if b:
            lo, hi = p.min(0), p.max(0)
            for side, gap, at in (("west", lo[0] - b["x0"], (b["x0"] - .03, (b["y0"] + b["y1"]) / 2)), ("east", b["x1"] - hi[0], (b["x1"] + .03, (b["y0"] + b["y1"]) / 2)),
                                  ("south", lo[1] - b["y0"], ((b["x0"] + b["x1"]) / 2, b["y0"] - .03)), ("north", b["y1"] - hi[1], ((b["x0"] + b["x1"]) / 2, b["y1"] + .03))):
                hidden = outside(np.array([at]), walls)[0] == 0
                line += f"  {side} {'wall' if hidden else f'{gap * 1000:.0f}'}"
                worst = worst if hidden else max(worst, gap)
        if worst > a.allow:
            bad += 1
            line += "   <-- more than allowed"
        print(line)
    print("seen straight on, mm behind the box (minus: in front):")
    empty = []
    for name, n, mid, most, least, share in behind(z, walls + list(solids.values()), a.allow):
        if mid > 1:
            empty.append(name)
        elif share > 0:
            bad += share > .02
            print(f"  {name:22s} middle {mid * 1000:4.0f}  from {least * 1000:5.0f} to {most * 1000:5.0f}  {share:4.0%} of {n} out of line")
    print("nothing to see there:", ", ".join(empty) or "none")
    print("boxes that nothing fills yet:", ", ".join(sorted(set(solids) - met)) or "none")
    print(f"{bad} objects out of line by more than {a.allow * 1000:.0f} mm")
    if bad and a.strict:
        raise SystemExit(1)


main()
