"""Measures the finished shell against the floor plan. Called by build.py; raises if a wall stands in the robot's way."""
import numpy as np

from design import CEILING, PLAN


def _world(ob):
    v = np.empty(len(ob.data.vertices) * 3, "f4")
    ob.data.vertices.foreach_get("co", v)
    v = v.reshape(-1, 3)
    m = np.array(ob.matrix_world)
    return v @ m[:3, :3].T + m[:3, 3]


def how_far_in(points, poly):
    """How far each point stands from the walkable outline, measured square to the walls (which all run along x or y):
    positive inside the rooms, negative in the walls."""
    a, b = poly, np.roll(poly, -1, 0)
    best, inside = np.full(len(points), 1e9), np.zeros(len(points), bool)
    for (x0, y0), (x1, y1) in zip(a, b):
        d = np.array([x1 - x0, y1 - y0])
        t = np.clip(((points - (x0, y0)) @ d) / (d @ d), 0, 1)
        best = np.minimum(best, np.abs(points - ((x0, y0) + t[:, None] * d)).max(1))
        up = (y0 > points[:, 1]) != (y1 > points[:, 1])
        with np.errstate(divide="ignore", invalid="ignore"):
            inside ^= up & (points[:, 0] < (x1 - x0) * (points[:, 1] - y0) / (y1 - y0) + x0)
    return np.where(inside, best, -best)


def check(objects):
    poly, worst, tris, low = np.array(PLAN["outline"]), {}, 0, 9
    for ob in objects:
        tris += sum(len(p.vertices) - 2 for p in ob.data.polygons)
        if ob["zone"].startswith("room") or ob["part"] in ("stone", "slabs", "grout", "ceiling", "light_cove"):
            if ob["part"] == "ceiling" and not ob["zone"].startswith("room"):
                v = _world(ob)
                flat = np.array([p.center[2] for p in ob.data.polygons if abs(p.normal[2]) > .999 and p.area > .05])
                low = min(low, float(flat.min()))
            continue
        v = _world(ob)
        for name, sel, limit in (("up to 0.12 m", v[:, 2] < .1201, .0152), ("0.12 to 0.70 m", (v[:, 2] > .121) & (v[:, 2] < .70), .0040)):
            if sel.any():
                k = float(how_far_in(v[sel, :2], poly).max())
                worst[name] = max(worst.get(name, -9), k)
                if k > limit:
                    raise SystemExit(f"{ob.name}: stands {k * 1000:.1f} mm in front of the wall line {name}")
    for k, v in worst.items():
        print(f"check: furthest in front of the wall line, {k}: {v * 1000:.1f} mm")
    print(f"check: lowest flat ceiling {low:.4f} m, layout {CEILING} m")
    print(f"check: {len(objects)} objects, {tris} triangles")
