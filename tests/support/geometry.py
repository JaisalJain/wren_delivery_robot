"""Distances between the robot's body and everything around it, for many moments at once.

Bodies are seen from above. Boxes are convex polygons, walking people are circles. Arrays are N moments long.
"""
import math

import numpy as np

from .plan import LAYOUT, ROBOT

HALF_LENGTH, HALF_WIDTH = ROBOT["length"] / 2, ROBOT["width"] / 2


def wrap(angle):
    return (np.asarray(angle) + math.pi) % (2 * math.pi) - math.pi


def rectangle(x, y, yaw, length, width):
    """Corners of a rectangle at N poses: an N x 4 x 2 array, anticlockwise."""
    x, y, yaw = (np.atleast_1d(np.asarray(v, float)) for v in (x, y, yaw))
    c, s = np.cos(yaw)[:, None], np.sin(yaw)[:, None]
    a = np.array([1, -1, -1, 1]) * length / 2
    b = np.array([1, 1, -1, -1]) * width / 2
    return np.stack([x[:, None] + a * c - b * s, y[:, None] + a * s + b * c], axis=2)


def body(pose):
    """The robot's outline at each row of (t, x, y, yaw)."""
    pose = np.atleast_2d(pose)
    return rectangle(pose[:, 1], pose[:, 2], pose[:, 3], ROBOT["length"], ROBOT["width"])


def box_corners(b):
    return np.array([[b["x1"], b["y1"]], [b["x0"], b["y1"]], [b["x0"], b["y0"]], [b["x1"], b["y0"]]], float)


def _point_segments(points, polygon):
    """Distance from each of N x P points to the nearest edge of N x Q polygons."""
    a = polygon[:, None, :, :]
    d = np.roll(polygon, -1, axis=1)[:, None, :, :] - a
    p = points[:, :, None, :] - a
    length = np.maximum((d ** 2).sum(-1), 1e-12)
    along = np.clip((p * d).sum(-1) / length, 0, 1)
    return np.sqrt(((p - along[..., None] * d) ** 2).sum(-1)).min(axis=(1, 2))


def _overlap(p, q):
    """True where two convex polygons share any area."""
    apart = np.zeros(len(p), bool)
    for polygon in (p, q):
        edge = np.roll(polygon, -1, axis=1) - polygon
        normal = np.stack([-edge[..., 1], edge[..., 0]], axis=2)
        for k in range(polygon.shape[1]):
            n = normal[:, k][:, None, :]
            a, b = (p * n).sum(-1), (q * n).sum(-1)
            apart |= (a.max(1) < b.min(1)) | (b.max(1) < a.min(1))
    return ~apart


def polygon_distance(p, q):
    """Body to body, 0 where they touch or overlap."""
    if len(q) == 1 and len(p) > 1:
        q = np.repeat(q, len(p), axis=0)
    gap = np.minimum(_point_segments(p, q), _point_segments(q, p))
    return np.where(_overlap(p, q), 0.0, gap)


def circle_distance(p, centre, radius):
    """Distance from polygons to circles, 0 where they touch or overlap."""
    centre = np.atleast_2d(centre)
    if len(centre) == 1 and len(p) > 1:
        centre = np.repeat(centre, len(p), axis=0)
    gap = _point_segments(centre[:, None, :], p)
    edge = np.roll(p, -1, axis=1) - p
    to = centre[:, None, :] - p
    side = edge[..., 0] * to[..., 1] - edge[..., 1] * to[..., 0]
    inside = (side >= 0).all(1) | (side <= 0).all(1)
    return np.where(inside, 0.0, np.maximum(gap - radius, 0.0))


def _to_robot(points, pose):
    dx, dy = points[..., 0] - pose[:, None, 1], points[..., 1] - pose[:, None, 2]
    c, s = np.cos(pose[:, None, 3]), np.sin(pose[:, None, 3])
    return dx * c + dy * s, -dx * s + dy * c


def ahead_of_polygon(pose, q, backwards=False):
    """Free distance in front of the body, within its own width, up to a polygon. inf when it is not in the way."""
    pose = np.atleast_2d(pose)
    if len(q) == 1 and len(pose) > 1:
        q = np.repeat(q, len(pose), axis=0)
    x, y = _to_robot(q, pose)
    if backwards:
        x = -x
    x2, y2 = np.roll(x, -1, 1), np.roll(y, -1, 1)
    near = [np.where(np.abs(y) <= HALF_WIDTH, x, np.nan)]
    for edge in (HALF_WIDTH, -HALF_WIDTH):
        with np.errstate(divide="ignore", invalid="ignore"):
            k = (edge - y) / (y2 - y)
            near.append(np.where((k >= 0) & (k <= 1), x + k * (x2 - x), np.nan))
    near = np.concatenate(near, axis=1)
    hit = ~np.isnan(near).all(1)
    first, last = (np.where(hit, f(np.where(np.isnan(near), other, near), axis=1), other)
                   for f, other in ((np.min, np.inf), (np.max, -np.inf)))
    return np.where(hit & (last > HALF_LENGTH), np.maximum(first - HALF_LENGTH, 0.0), np.inf)


def ahead_of_circle(pose, centre, radius, backwards=False):
    pose, centre = np.atleast_2d(pose), np.atleast_2d(centre)
    if len(centre) == 1 and len(pose) > 1:
        centre = np.repeat(centre, len(pose), axis=0)
    x, y = (v[:, 0] for v in _to_robot(centre[:, None, :], pose))
    if backwards:
        x = -x
    side = np.maximum(np.abs(y) - HALF_WIDTH, 0)
    reach = np.sqrt(np.maximum(radius ** 2 - side ** 2, 0))
    hit = (side < radius) & (x + reach > HALF_LENGTH)
    return np.where(hit, np.maximum(x - reach - HALF_LENGTH, 0.0), np.inf)


def fixed_boxes(height=None):
    """Walls and furniture that stand in the robot's way, or that cross one height."""
    boxes = LAYOUT["walls"] + LAYOUT["solids"]
    if height is None:
        return [b for b in boxes if b["z0"] < ROBOT["total_height"]]
    return [b for b in boxes if b["z0"] < height < b["z1"]]


def cast_rays(x, y, angles, boxes, reach=None, which=False):
    """What a perfect LiDAR would measure from (x, y): one distance per angle, inf beyond its reach.

    With which=True, also the number of the box that each ray hits.
    """
    angles = np.asarray(angles, float)
    c, s = np.cos(angles), np.sin(angles)
    best, first = np.full(len(angles), np.inf), np.full(len(angles), -1)
    for i, b in enumerate(boxes):
        with np.errstate(divide="ignore", invalid="ignore"):
            tx = np.stack([(b["x0"] - x) / c, (b["x1"] - x) / c])
            ty = np.stack([(b["y0"] - y) / s, (b["y1"] - y) / s])
        near = np.maximum(np.nanmin(tx, 0), np.nanmin(ty, 0))
        far = np.minimum(np.nanmax(tx, 0), np.nanmax(ty, 0))
        hit = (far >= near) & (far > 0) & (np.maximum(near, 0) < best)
        best, first = np.where(hit, np.maximum(near, 0), best), np.where(hit, i, first)
    best = np.where(best <= (reach or ROBOT["lidar_range"]), best, np.inf)
    return (best, first) if which else best


def edge_distance(points, boxes):
    """Distance from each point to the nearest box outline, whether the point is outside or inside the box."""
    points = np.atleast_2d(np.asarray(points, float))
    best = np.full(len(points), np.inf)
    for b in boxes:
        dx = np.maximum(b["x0"] - points[:, 0], points[:, 0] - b["x1"])
        dy = np.maximum(b["y0"] - points[:, 1], points[:, 1] - b["y1"])
        outside = np.hypot(np.maximum(dx, 0), np.maximum(dy, 0))
        inside = -np.maximum(dx, dy)
        best = np.minimum(best, np.where((dx < 0) & (dy < 0), inside, outside))
    return best
