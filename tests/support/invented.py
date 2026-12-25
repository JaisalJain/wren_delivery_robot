"""Invented runs: a robot that keeps every rule, and the pieces to spoil it with.

They prove that the measurements can tell a good run from a bad one, without any simulator.
"""
import math

import numpy as np

from . import geometry as geo
from . import plan
from .plan import DOCK, LAYOUT
from .recording import Run

STEP = 0.02
CORNER = (sum(plan.CONFIG["building"]["wing"]["x"]) / 2, 0.0)


class Drive:
    """Builds a movement piece by piece: turn, go straight, wait. Speeds stay inside the limits unless told otherwise."""

    def __init__(self, x, y, yaw, t=0.0, things=()):
        self.rows, self.things = [(t, x, y, yaw)], things

    @property
    def now(self):
        return self.rows[-1]

    def wait(self, seconds):
        t, x, y, yaw = self.now
        self.rows += [(t + k * STEP, x, y, yaw) for k in range(1, round(seconds / STEP) + 1)]
        return self

    def turn(self, to, speed=0.5, gain=1.0):
        t, x, y, yaw = self.now
        angle = float(geo.wrap(to - yaw))
        for part in _ramp(abs(angle), lambda s: speed, gain, gain):
            t += STEP
            self.rows.append((t, x, y, yaw + math.copysign(part, angle)))
        self.rows[-1] = (t, x, y, yaw + angle)
        return self

    def straight(self, distance, speed=None, up=0.36, down=0.36, careful=True):
        t, x, y, yaw = self.now
        way = math.copysign(1, distance)
        top = min(speed or plan.TOP_SPEED, plan.REVERSING if way < 0 else 9)
        c, s = math.cos(yaw) * way, math.sin(yaw) * way
        spots = np.arange(0, abs(distance) + 0.05, 0.05)
        pose = np.stack([spots * 0, x + spots * c, y + spots * s, spots * 0 + yaw], axis=1)
        gap = np.full(len(spots), np.inf)
        if careful:
            for corners in [geo.box_corners(b) for b in geo.fixed_boxes()] + [geo.rectangle(*q)[0] for q in self.things]:
                gap = np.minimum(gap, geo.ahead_of_polygon(pose, corners[None], way < 0))
        allowed = np.where(gap < plan.SLOW_DISTANCE + 0.05, min(top, 0.28), top)
        for part in _ramp(abs(distance), lambda q: float(np.interp(q, spots, allowed)) if careful else top, up, down, spots, allowed):
            t += STEP
            self.rows.append((t, x + part * c, y + part * s, yaw))
        return self

    def to(self, x, y, **how):
        _, x0, y0, _ = self.now
        if math.hypot(x - x0, y - y0) > 0.02:
            self.turn(math.atan2(y - y0, x - x0))
            self.straight(math.hypot(x - x0, y - y0), **how)
        return self

    def goal(self, x, y, yaw):
        """Drive along the corridor's middle line to a pose, turning on the spot at each bend."""
        _, x0, y0, _ = self.now
        here = _on_line(x0, y0)
        there = _on_line(x, y)
        if math.hypot(x - x0, y - y0) > 0.02:
            self.to(*here)
            if (here[1] > 0.3) != (there[1] > 0.3):
                self.to(*CORNER)
            self.to(*there).to(x, y)
        return self.turn(yaw)

    @property
    def pose(self):
        return np.array(self.rows)


def _on_line(x, y):
    if y > 1.2 and x > 20:
        return CORNER[0], y
    return min(max(x, 2.4), CORNER[0]), 0.0


def _ramp(length, limit, up, down, spots=None, allowed=None):
    """Distances covered at each step, speeding up and braking inside the limits."""
    if spots is not None:                     # brake early enough for every slower place ahead
        reach = np.sqrt(np.maximum(np.minimum.accumulate((allowed ** 2 + 2 * down * 0.9 * spots)[::-1])[::-1] - 2 * down * 0.9 * spots, 0.0))
        limit = lambda q: float(np.interp(q, spots, reach))
    out, s, v = [], 0.0, 0.0
    while s < length - 1e-4 and len(out) < 200000:
        v = min(v + up * STEP, max(limit(s), 0.01), math.sqrt(2 * down * max(length - s, 1e-6)) + 0.002)
        s = min(s + v * STEP, length)
        out.append(s)
    return out


def finish(drive, **more):
    """A recording of a drive, with everything else that a good run would show."""
    pose = drive.pose
    more.setdefault("states", [])
    more.setdefault("command_sources", [[0.0, ["collision_monitor"]]])
    return Run(pose=pose, belief=pose[::2] + [0, 0.01, 0, 0], odom=pose[::2].copy(), scans=list(np.arange(pose[0, 0], pose[-1, 0], 0.1)), **more)


def trip(room=105, wait=8.0, tag_right=True, fetched=True):
    """A whole delivery that keeps every rule."""
    d, states = DOCK["docked"], []
    drive = Drive(d["x"], d["y"], d["yaw"])
    say = lambda state, order="o1", number=room: states.append([drive.now[0], state, order, number, ""])
    say("DOCKED", "", 0)
    drive.wait(2)
    say("WAITING_FOR_LOAD")
    drive.wait(3)
    loaded = drive.now[0]
    say("UNDOCKING")
    drive.straight(-0.7).wait(0.5)
    say("TRAVELLING")
    stop, announced, checks = LAYOUT["rooms"][room]["stop"], [], []
    drive.goal(stop["x"], stop["y"], stop["yaw"]).wait(0.6)
    arrived = drive.now[0]
    say("VERIFYING")
    drive.wait(1)
    checks.append([drive.now[0] - 0.9, drive.now[0] - 0.1, tag_right, LAYOUT["rooms"][room]["tag_id"] if tag_right else -1])
    if tag_right:
        say("WAITING_FOR_PICKUP")
        announced.append([drive.now[0], room, "o1"])
        drive.wait(wait)
    left = drive.now[0]
    say("RETURNING")
    s = DOCK["staging"]
    drive.goal(s["x"], s["y"], s["yaw"]).wait(0.5)
    say("DOCKING")
    drive.straight(0.7, speed=0.15).wait(1)
    say("DOCKED", "", 0)
    drive.wait(2)
    end = drive.now[0]
    battery = [[t, 1.0 if t < loaded or t > end - 2 else -0.5] for t in np.arange(0, end, 0.5)]
    run = finish(drive, states=states, announced=announced, checks=checks, battery=battery,
                 cargo=[[0.0, "", {}], [loaded, "o1", {"water_still": 2}], [left if fetched else end, "", {}]])
    run.marks = [[arrived, "arrived", room]]
    return run


def walker(track, radius=0.25, gone=None):
    return {"kind": "person", "person": True, "radius": radius, "track": track, "gone": gone}


def thing(kind, x, y, size, yaw=0.0, t=0.0, gone=None):
    return {"kind": kind, "person": False, "size": size, "track": [[t, x, y, yaw]], "gone": gone}


def paint_map(cell=0.025, shift=(0.0, 0.0), turn=0.0, wall_missing=None, extra=None):
    """The map a perfect mapping run would give, or a spoiled one."""
    x0, y0 = -1.0, -4.5
    grid = np.full((int(17 / cell), int(32 / cell)), -1, np.int16)
    boxes = geo.fixed_boxes(plan.ROBOT["lidar_height"])
    from .measure import _viewpoints, visible_surfaces
    angles = np.radians(np.arange(0, 360, 0.25))
    c, s = math.cos(turn), math.sin(turn)

    def put(px, py, value):
        qx, qy = px * c - py * s + shift[0], px * s + py * c + shift[1]
        col, row = ((qx - x0) / cell).astype(int), ((qy - y0) / cell).astype(int)
        ok = (row >= 0) & (row < grid.shape[0]) & (col >= 0) & (col < grid.shape[1])
        grid[row[ok], col[ok]] = value

    for x, y in _viewpoints():
        reach = np.minimum(geo.cast_rays(x, y, angles, boxes), 12.0)
        for k in np.arange(0, 1, cell / 14):
            put(x + reach * k * np.cos(angles), y + reach * k * np.sin(angles), 0)
    for x, y, name, _ in visible_surfaces():
        if name != wall_missing:
            put(np.array([x]), np.array([y]), 100)
    if extra:
        put(np.array([extra[0]]), np.array([extra[1]]), 100)
    return grid, cell, (x0, y0, 0.0)
