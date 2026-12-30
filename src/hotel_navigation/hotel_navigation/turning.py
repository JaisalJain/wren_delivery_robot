"""Turning on the spot beside people.

While the robot turns, its corners sweep a circle that is wider than its sides. Somebody who stands far enough away for the
robot to drive past may be too near for it to turn. So a turn is held while anything that is not on the map stands within
that circle and a person's distance around it. The collision monitor does the holding, whoever asked for the turn; people_ahead
tells it what is not on the map, and where there would be room if whatever stands there stays.
"""
import math

import numpy as np

DISTANCE = 0.30             # m, body to body while the robot moves
NOISE = 0.01                # of the LiDAR
SOON = 0.5                  # s: a scan is up to 0.1 s old, and the turn takes a moment to end. Where will somebody be by then?
SAME = 0.5                  # m around the middle of somebody who walks, the points on them
FEW = 3                     # points, as in the collision monitor's zones: fewer are noise
STEP, FAR = 0.05, 1.50      # m ahead or back in search of room: past a trolley that stands along the way
CURVES = 0.0, 0.7, -0.7, 1.0, -1.0, 1.4, -1.4          # 1/m
MORE, LEAST = 0.15, 0.03    # m of spare room to look for, and to be content with


def planned(robot):
    """How far the planner keeps the robot's middle from everything. Less than the turning circle: past a cabinet it drives straight, and
    with the whole circle on that side a gap with room to spare counted as closed. In the open the costs keep it much further away."""
    return robot["width"] / 2 + 0.09


def around(robot):
    """How far the floor is closed around whatever could be a person, so that the planner keeps the body their distance away. The robot is not
    quite on its path nor quite straight in it: that takes up to 4 cm."""
    return DISTANCE + robot["width"] / 2 + 0.04 + NOISE - planned(robot)


def circle(robot):
    """How far from the robot's middle everything must be that is not on the map, or it does not turn."""
    return robot["turning_radius"] + DISTANCE + NOISE


def with_next_steps(points, walking):
    """points on the map, and for those on somebody who walks (x, y, direction, speed) also where they will be in a moment."""
    points = np.asarray(points, float).reshape(-1, 2)
    out = [points]
    for x, y, way, speed in walking:
        theirs = points[np.hypot(points[:, 0] - x, points[:, 1] - y) < SAME]
        out += [theirs + speed * t * np.array([math.cos(way), math.sin(way)]) for t in (SOON / 2, SOON)]
    return np.concatenate(out)


def seen_from(points, robot):
    """Points on the map, in the frame of a robot at x, y, yaw."""
    dx, dy, c, s = points[:, 0] - robot[0], points[:, 1] - robot[1], math.cos(robot[2]), math.sin(robot[2])
    return np.stack([dx * c + dy * s, -dx * s + dy * c], axis=1)


def steady(points):
    """The same points, in scan order, with the LiDAR's noise mostly taken out: the mean of each and its neighbours on the same surface.
    Of a hundred noisy points the nearest is always some 2 cm too near, and beside a trolley that decides whether there is a way past it."""
    total, count = points.copy(), np.ones(len(points))
    for k in (1, 2):
        same = np.hypot(*(points[k:] - points[:-k]).T) < 0.03 * k + 0.02
        total[k:][same] += points[:-k][same]
        total[:-k][same] += points[k:][same]
        count[k:] += same
        count[:-k] += same
    return total / count[:, None]


def _nearest(distances):
    """For each row the third smallest, so that one or two stray readings count for nothing."""
    return np.partition(distances, FEW - 1, axis=1)[:, FEW - 1] if distances.shape[1] >= FEW else np.full(len(distances), math.inf)


def way_to_room(robot, strangers, around, stop, beside):
    """The way to a place with room to turn, as metres ahead (+) or back (-) and radians to the left (+) or right (-) on that way, at an even curve.
    0, 0: there is room here. None: nowhere in reach.

    strangers: points of what is not on the map; around: every point of the scan; both in the robot's frame. stop, beside: m of free way that
    the collision monitor wants to see before the body and beside it. On the way there the robot keeps a person's distance as well, so
    with somebody nearer than that it stays where it is.
    """
    long, wide, enough = robot["length"] / 2, robot["width"] / 2, circle(robot)
    strangers = steady(strangers)
    if _nearest(np.hypot(*strangers.T)[None])[0] >= enough + LEAST:
        return 0.0, 0.0
    around = around[np.hypot(*around.T) < FAR + long + stop + 0.2]
    found = {MORE: [], LEAST: []}
    for curve in CURVES:
        for sign in (1, -1):
            s = sign * np.arange(0, FAR + STEP / 2, STEP)
            yaw = curve * s
            x, y = (np.sin(yaw) / curve, (1 - np.cos(yaw)) / curve) if curve else (s, 0 * s)
            c, n = np.cos(yaw)[:, None], np.sin(yaw)[:, None]
            seen = lambda p: ((p[None, :, 0] - x[:, None]) * c + (p[None, :, 1] - y[:, None]) * n,
                              (p[None, :, 1] - y[:, None]) * c - (p[None, :, 0] - x[:, None]) * n)
            a, b = seen(strangers)
            off = _nearest(np.hypot(np.maximum(np.abs(a) - long, 0), np.maximum(np.abs(b) - wide, 0)))
            room = _nearest(np.hypot(a, b)) - enough
            a, b = seen(around)
            before = (a * sign > 0) & (a * sign < long + stop + NOISE) & (np.abs(b) < wide + beside + NOISE)
            free = np.logical_and.accumulate((off >= DISTANCE) & (before.sum(axis=1) < FEW))
            fits = free & (_nearest(np.hypot(a, b)) > robot["turning_radius"] + beside + 0.02)
            for spare, ways in found.items():
                k = np.flatnonzero(fits & (room >= spare))
                if len(k):                                  # rather straight than in a curve, rather ahead than back
                    ways.append((abs(s[k[0]]) + 0.3 * (curve != 0) + 0.1 * (sign < 0), float(s[k[0]]), float(yaw[k[0]])))
    ways = found[MORE] or found[LEAST]
    return min(ways)[1:] if ways else None
