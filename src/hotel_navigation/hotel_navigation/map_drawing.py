"""Draws the map from the scans of a mapping drive, at the positions SLAM Toolbox found for them.

SLAM Toolbox's own picture has two faults that cannot be set right in its settings. The whole map comes out turned by a
few hundredths of a degree, a little differently in every drive, and turning a finished picture costs up to a cell. And
its walls grow thicker the longer they are looked at, because it takes a fixed number of readings for a wall, and with
time even rare noise reaches that. Here the positions are turned before anything is drawn, and a cell is a wall if it
holds a fair share of the readings across the surface it lies on. That is a comparison and not a count, so a wall that is
only seen through a gap is drawn as well as one that is seen all the time.
"""
import math

import numpy as np
from hotel_layout import layout
from hotel_navigation import map_check
from scipy.ndimage import maximum_filter, maximum_filter1d, uniform_filter1d

NEAREST, REACH = 0.15, 7.0      # m. Further out the rays lie 6 cm apart, and a tenth of a degree is worth a centimetre
READINGS = 5                    # fewer than this may be stray ones
HIT_SHARE = 0.2                 # of the rays that come to a cell, this many must end there. Along a short face many pass by
FAIR_SHARE = 0.45               # of the readings in the strongest cell across the surface: walls are one or two cells thick


def together(a, b):
    """Position b, given as seen from position a."""
    c, s = math.cos(a[2]), math.sin(a[2])
    return np.array([a[0] + c * b[0] - s * b[1], a[1] + s * b[0] + c * b[1], a[2] + b[2]])


def ends(scan, pose):
    """Where the rays of a scan (ranges, first angle, step) end, and which of them hit something."""
    ranges, first, step = scan
    ranges = np.nan_to_num(np.asarray(ranges, float), nan=0.0, posinf=99.0)
    ranges, way = ranges[ranges > NEAREST], pose[2] + first + step * np.flatnonzero(ranges > NEAREST)
    far = np.minimum(ranges, REACH)
    return np.stack([pose[0] + far * np.cos(way), pose[1] + far * np.sin(way)], 1), ranges < REACH


def correction(scans, poses):
    """The shift and turn (x, y, radians) that lay the drive straight on the floor plan. Nothing is stretched."""
    plan = layout()
    boxes = map_check.at_lidar_height(plan["walls"] + plan["solids"])
    hits = np.concatenate([p[hit] for p, hit in map(ends, scans[::8], poses[::8])])
    total = np.zeros(3)
    for _ in range(8):
        c, s = math.cos(total[2]), math.sin(total[2])
        now = hits @ np.array([[c, s], [-s, c]]) + total[:2]
        x, y, turn = map_check.best_fit(now, map_check.to_nearest_face(now, boxes))
        middle, turn = now.mean(axis=0), -math.radians(turn)
        about = middle - together((0, 0, turn), (*middle, 0))[:2]
        total = together((about[0] - x, about[1] - y, turn), total)
    return total


def on_a_surface(hits):
    """Cells that hold a fair share of the readings, compared with two cells to either side. The comparison runs across the
    surface, for which three cells along it are taken together; one all round would lose short faces to their neighbours
    round the corner."""
    fair = np.ones(hits.shape, bool)
    for axis in (0, 1):
        along = uniform_filter1d(hits, 3, axis=1 - axis, mode="constant")
        fair &= along >= FAIR_SHARE * maximum_filter1d(along, 5, axis=axis) - 1e-9
    return fair


def draw(scans, poses, cell):
    """The map (rows from south to north, -1 unknown, 0 free, 100 wall) and the position of its corner."""
    drawn = [ends(scan, pose) for scan, pose in zip(scans, poses)]
    low = np.floor(np.min([p.min(axis=0) for p, _ in drawn], axis=0) / cell - 2) * cell
    high = np.max([p.max(axis=0) for p, _ in drawn], axis=0)
    cols, rows = (np.ceil((high - low) / cell) + 2).astype(int)
    count = lambda at: np.bincount(np.concatenate(at), minlength=rows * cols)
    seen, hits = np.zeros(rows * cols), np.zeros(rows * cols)
    for some in range(0, len(drawn), 50):
        passed, stopped = [], []
        for (points, hit), pose in zip(drawn[some:some + 50], poses[some:some + 50]):
            start, end = (np.asarray(pose[:2]) - low) / cell, (points - low) / cell
            steps = np.abs(np.floor(end) - np.floor(start)).max(axis=1).astype(int)
            ray = np.repeat(np.arange(len(end)), steps + 1)
            along = np.arange(len(ray)) - np.repeat(np.cumsum(steps + 1) - steps - 1, steps + 1)
            at = np.floor(start + (along / np.maximum(steps[ray], 1))[:, None] * (end[ray] - start)).astype(int)
            passed.append(at[:, 1] * cols + at[:, 0])
            at = np.floor(end[hit]).astype(int)
            stopped.append(at[:, 1] * cols + at[:, 0])
        seen, hits = seen + count(passed), hits + count(stopped)
    seen, hits = seen.reshape(rows, cols), hits.reshape(rows, cols)
    solid = (hits >= READINGS) & (hits > HIT_SHARE * seen) & on_a_surface(hits)
    # Something was hit here, but not often enough to draw it: the floor in front of it is not called free either
    hint = (hits >= 2) & (hits > HIT_SHARE * seen) & ~maximum_filter(solid, 7)
    grid = np.full((rows, cols), -1, np.int16)
    grid[(seen >= 3) & (hits <= HIT_SHARE * seen) & ~maximum_filter(hint, 7)] = 0
    grid[solid] = 100
    return grid, (float(low[0]), float(low[1]), 0.0)
