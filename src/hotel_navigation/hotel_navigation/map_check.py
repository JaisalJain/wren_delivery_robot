"""Lays a map over the floor plan and measures both ways: is everything mapped real, and is everything real mapped?"""
import json
import math
from pathlib import Path

import numpy as np
import yaml
from hotel_layout import config, layout
from scipy.spatial import cKDTree

OCCUPIED, FREE = 65, 25


def read_map(path):
    """A saved map: rows from south to north with -1 unknown, 0 free, 100 occupied; the cell size; the origin."""
    from PIL import Image
    path = Path(path)
    about = yaml.safe_load(path.read_text())
    dark = 1.0 - np.asarray(Image.open(path.parent / about["image"]).convert("L"), float)[::-1] / 255.0
    grid = np.full(dark.shape, -1, np.int16)
    grid[dark > about["occupied_thresh"]] = 100
    grid[dark < about["free_thresh"]] = 0
    return grid, about["resolution"], about["origin"]


def write_map(path, grid, cell, origin):
    """path.yaml and path.pgm, the way nav2_map_server reads them."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    shade = np.where(grid < 0, 205, np.where(grid >= OCCUPIED, 0, 254)).astype(np.uint8)[::-1]
    path.with_suffix(".pgm").write_bytes(b"P5\n%d %d\n255\n" % (shade.shape[1], shade.shape[0]) + shade.tobytes())
    path.with_suffix(".yaml").write_text(yaml.safe_dump({
        "image": path.name + ".pgm", "mode": "trinary", "resolution": round(float(cell), 4), "origin": [round(float(v), 4) for v in origin],
        "negate": 0, "occupied_thresh": 0.65, "free_thresh": 0.196}, sort_keys=False))


def at_lidar_height(boxes):
    height = layout()["robot"]["lidar_height"]
    return [b for b in boxes if b["z0"] < height < b["z1"]]


def occupied_cells(grid, cell, origin):
    rows, cols = np.nonzero(np.asarray(grid) >= OCCUPIED)
    return np.stack([origin[0] + (cols + 0.5) * cell, origin[1] + (rows + 0.5) * cell], axis=1)


def to_nearest_face(points, boxes):
    """For every point the vector to the nearest face of any box: n x 2."""
    best, reach = np.full((len(points), 2), np.inf), np.full(len(points), np.inf)
    for b in boxes:
        for axis, lo, hi in ((0, "y0", "y1"), (1, "x0", "x1")):
            for face in (("x0", "x1") if axis == 0 else ("y0", "y1")):
                v = np.empty_like(best)
                v[:, axis] = b[face] - points[:, axis]
                other = points[:, 1 - axis]
                v[:, 1 - axis] = np.clip(other, b[lo], b[hi]) - other
                d = np.hypot(v[:, 0], v[:, 1])
                near = d < reach
                best[near], reach[near] = v[near], d[near]
    return best


def best_fit(points, vectors):
    """How far the whole map is shifted and turned: x, y in metres and degrees, found from cells near a face."""
    x, y, turn = 0.0, 0.0, 0.0
    middle = points.mean(axis=0)
    flat = np.minimum(np.abs(vectors[:, 0]), np.abs(vectors[:, 1])) < 1e-6         # opposite a face, not beyond a corner
    near = flat & (np.hypot(*vectors.T) < 0.15)
    p, v = points[near] - middle, vectors[near]
    across = np.abs(v[:, 0]) >= np.abs(v[:, 1])                                     # these cells measure x, the others y
    rows = np.where(across[:, None], np.stack([np.ones(len(p)), np.zeros(len(p)), -p[:, 1]], 1), np.stack([np.zeros(len(p)), np.ones(len(p)), p[:, 0]], 1))
    wanted = np.where(across, v[:, 0], v[:, 1])
    x, y, turn = np.linalg.lstsq(rows, wanted, rcond=None)[0]
    return -x, -y, -math.degrees(turn)


def driving_line():
    """Where Wren drives on every trip, a point every 0.5 m: the middle of the lobby and the corridor, then of the wing."""
    b = config()["building"]
    middle, wing = sum(b["corridor"]["y"]) / 2, sum(b["wing"]["x"]) / 2
    return [(x, middle) for x in np.arange(2.0, wing, 0.5)] + [(wing, y) for y in np.arange(middle, b["wing"]["y"][1] - 0.9, 0.5)]


def beside_floor(points):
    """Which points lie on the edge of a floor Wren drives on, and not inside a guest room."""
    b, edge = config()["building"], 0.01
    floors = [(*b[name]["x"], *b[name]["y"]) for name in ("lobby", "corridor", "wing", "alcove")]
    floors += [(k["x0"], k["x1"], k["y0"], k["y1"]) for k in layout()["keepouts"] if k["name"].startswith("doorway_")]
    x, y = points.T
    return np.any([(x >= x0 - edge) & (x <= x1 + edge) & (y >= y0 - edge) & (y <= y1 + edge) for x0, x1, y0, y1 in floors], axis=0)


def in_sight(boxes, places):
    """Points on the boxes, 2 cm apart, that a LiDAR with a ray every half degree hits three times or more from these
    places. Looks along a face, flatter than 15 degrees, do not count."""
    edge = np.array([[b["x0"], b["x1"], b["y0"], b["y1"]] for b in boxes]).T
    way = np.radians(np.arange(0, 360, 0.5))
    found = []
    for x, y in places:
        with np.errstate(divide="ignore", invalid="ignore"):
            to_x = (edge[:2, None] - x) / np.cos(way)[:, None]
            to_y = (edge[2:, None] - y) / np.sin(way)[:, None]
        near_x, near_y = to_x.min(axis=0), to_y.min(axis=0)
        enters, leaves = np.maximum(near_x, near_y), np.minimum(to_x.max(axis=0), to_y.max(axis=0))
        enters[(enters >= leaves) | (enters <= 0)] = np.inf
        ray, box = np.arange(len(way)), enters.argmin(axis=1)
        reach = enters[ray, box]
        square = np.where(near_x[ray, box] >= near_y[ray, box], np.abs(np.cos(way)), np.abs(np.sin(way)))
        good = np.isfinite(reach) & (square > 0.26)
        found.append(np.stack([x + reach[good] * np.cos(way[good]), y + reach[good] * np.sin(way[good])], axis=1))
    found = np.concatenate(found)
    _, first, times = np.unique(np.round(found / 0.02).astype(int), axis=0, return_index=True, return_counts=True)
    return found[first[times >= 3]]


def compare(grid, cell, origin):
    """Numbers for a map against the plan. Distances in metres. "worst" is how far a mapped cell is from the plan at most,
    "missing" how far a wall or piece of furniture that can be seen from the driving line is from the nearest mapped cell."""
    plan = layout()
    walls, solids = at_lidar_height(plan["walls"]), at_lidar_height(plan["solids"])
    points = occupied_cells(grid, cell, origin)
    vectors = to_nearest_face(points, walls + solids)
    distance = np.hypot(*vectors.T)
    worst = int(distance.argmax())
    x, y, turn = best_fit(points, vectors)
    planned = in_sight(walls + solids, driving_line())
    planned = planned[beside_floor(planned)]
    gap = cKDTree(points).query(planned)[0]
    return {"cells": len(points), "missing": float(gap.max()), "missing_at": planned[gap.argmax()].round(3).tolist(), "worst": float(distance.max()), "worst_at": points[worst].round(3).tolist(),
            "95 %": float(np.percentile(distance, 95)), "mean": float(distance.mean()), "over 5 cm": int((distance > 0.05).sum()),
            "shift_x": float(x), "shift_y": float(y), "turned_deg": float(turn)}


def draw(grid, cell, origin, path, numbers, trail=None):
    """The map in grey, the plan's outlines over it, and cells further than 3 cm from the plan marked."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot
    from matplotlib.patches import Rectangle
    plan = layout()
    boxes = at_lidar_height(plan["walls"] + plan["solids"])
    points = occupied_cells(grid, cell, origin)
    far = np.hypot(*to_nearest_face(points, boxes).T) > 0.03
    extent = (origin[0], origin[0] + grid.shape[1] * cell, origin[1], origin[1] + grid.shape[0] * cell)
    views = [((-0.5, 30.2), (-3.9, 11.4)), ((13.5, 18.5), (-1.8, 1.8)), ((20.0, 24.0), (7.8, 11.3))]
    figure, axes = pyplot.subplot_mosaic([["all", "all"], ["corridor", "wing"]], figsize=(17, 15), height_ratios=[1, 0.72],
                                         width_ratios=[1.5, 1], constrained_layout=True)
    for (name, ax), (xs, ys) in zip(axes.items(), views):
        shade = np.where(grid < 0, 0.75, np.where(grid >= OCCUPIED, 0.0, 1.0))
        ax.imshow(shade, cmap="gray", vmin=0, vmax=1, origin="lower", extent=extent, interpolation="nearest")
        for b in boxes:
            ax.add_patch(Rectangle((b["x0"], b["y0"]), b["x1"] - b["x0"], b["y1"] - b["y0"], fill=False, ec="#257de0", lw=0.8 if name == "all" else 1.4))
        if trail is not None and name == "all":
            ax.plot(trail[:, 0], trail[:, 1], color="#1a9e6b", lw=1, label="driven route")
        ax.scatter(*points[far].T, s=14, color="#e0402f", label="cells over 3 cm from the plan", zorder=3)
        ax.set(xlim=xs, ylim=ys, aspect="equal", xlabel="x, m", ylabel="y, m")
    axes["all"].legend(loc="upper left")
    axes["all"].set_title(f"Map (black) under the floor plan (blue). Worst cell {100 * numbers['worst']:.1f} cm, 95 % within {100 * numbers['95 %']:.1f} cm, "
                          f"planned walls within {100 * numbers['missing']:.1f} cm of the map.\n"
                          f"Whole map off by x {1000 * numbers['shift_x']:+.0f} mm, y {1000 * numbers['shift_y']:+.0f} mm, {numbers['turned_deg']:+.3f} degrees", loc="left")
    figure.savefig(path, dpi=80)


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("map", help="a saved map's .yaml")
    ap.add_argument("--picture")
    args = ap.parse_args()
    grid, cell, origin = read_map(args.map)
    numbers = compare(grid, cell, origin)
    print(json.dumps(numbers, indent=1))
    if args.picture:
        draw(grid, cell, origin, args.picture, numbers)


if __name__ == "__main__":
    main()
