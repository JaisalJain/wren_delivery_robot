"""Finds people in LiDAR scans: who is walking, where to, and which floor to leave to them."""
import math
from collections import deque

import numpy as np

from .matching import FAR

WALKING = 0.35              # m/s. A thing that stands still seems to creep when the robot passes and sees another side of it
WINDOW = 1.0                # s over which the speed is measured
LARGEST = 0.9               # m: a larger thing is furniture or a barrier
COUPLE = 1.5                # m: two people side by side. Whatever closes a corridor is larger
MEETING = 1.4               # m before and after the place where the two meet
LEAVE = 1.25                # m that stay open before the robot, or it would stand on forbidden floor itself
SPARE = 0.08                # m between the turning circle and the wall; live, walls seem a few centimetres thicker
LEAD = 0.2                  # m that the robot drives on until it has the new path
STEEPEST = 0.62             # of the S in its middle. Any steeper, and pure pursuit stops and turns on the spot first
SLOW_AHEAD = 1.45           # m before the nose, where the collision monitor allows half the speed
NOSE = 0.42                 # m of free way that the collision monitor wants to see before the robot's nose
PAST = 1.1                  # m beyond the robot: somebody the robot stood still for is a step away
STOP_FOR = 3.5              # s before the two meet, when there is no place to go
SNAP = math.radians(14)     # people walk along corridors; a small slant is measuring error
KEEP_OFF = 1.2, 1.55, 2.0   # m of free floor between somebody who stands on the goal and the robot that waits for it: least, best, most


def clusters(points, gap=0.25, largest=LARGEST):
    """Groups of points in scan order with less than a gap between neighbours."""
    if not len(points):
        return []
    cuts = np.flatnonzero(np.hypot(*np.diff(points, axis=0).T) > gap) + 1
    groups = np.split(points, cuts)
    if len(groups) > 1 and math.dist(points[0], points[-1]) < gap:      # the scan starts and ends in the same direction
        groups[0] = np.concatenate([groups.pop(), groups[0]])
    return [g for g in groups if len(g) >= 3 and np.hypot(*np.ptp(g, axis=0)) < largest]


class Track:
    """One thing on the floor, over the last second."""

    def __init__(self, t, x, y):
        self.seen, self.walked_at, self.walking, self.standing = deque([(t, x, y)]), None, False, False

    @property
    def here(self):
        return self.seen[-1][1:]

    def speed(self):
        """vx, vy, and how far the places lie from a straight and even walk."""
        a = np.array(self.seen)
        s = a[:, 0] - a[:, 0].mean()
        v = (s @ (a[:, 1:] - a[:, 1:].mean(axis=0))) / (float((s ** 2).sum()) or 1.0)
        left = a[:, 1:] - a[:, 1:].mean(axis=0) - s[:, None] * v
        return float(v[0]), float(v[1]), float(np.hypot(*left.T).max())

    def add(self, t, x, y):
        self.seen.append((t, x, y))
        while t - self.seen[0][0] > WINDOW:
            self.seen.popleft()
        self.walking = self.standing = False
        if len(self.seen) >= 5 and t - self.seen[0][0] >= 0.45:
            vx, vy, rough = self.speed()
            self.standing = math.hypot(vx, vy) < 0.15
            self.walking = math.hypot(vx, vy) >= WALKING and rough < 0.15 and math.dist(self.seen[0][1:], (x, y)) > 0.2
        if self.walking:
            self.walked_at = t


class Walkers:
    def __init__(self):
        self.tracks, self.things = [], np.zeros((0, 2))

    def see(self, t, points, robot):
        """points: n x 2 on the map, in scan order, without walls and furniture. robot: x, y."""
        groups, seen = clusters(points), []
        self.things = np.concatenate(groups) if groups else np.zeros((0, 2))
        for g in groups:
            middle = g.mean(axis=0)
            away = middle - np.asarray(robot)
            seen.append(tuple(map(float, middle + 0.12 * away / max(np.hypot(*away), 0.1))))     # only the near side is seen
        self.tracks = [k for k in self.tracks if t - k.seen[-1][0] < 0.6]
        free = list(range(len(seen)))
        for k in sorted(self.tracks, key=lambda k: len(k.seen), reverse=True):
            vx, vy, _ = k.speed() if len(k.seen) > 4 else (0.0, 0.0, 0.0)
            dt = t - k.seen[-1][0]
            guess = (k.here[0] + vx * dt, k.here[1] + vy * dt)
            near = min(free, key=lambda i: math.dist(seen[i], guess), default=None)
            if near is not None and math.dist(seen[near], guess) < 0.35 + 0.5 * dt:
                k.add(t, *seen[near])
                free.remove(near)
        self.tracks += [Track(t, *seen[i]) for i in free]

    def others(self, points=None):
        """The points of everything that does not walk."""
        points, here = self.things if points is None else points, [k.here for k in self.tracks if k.walking]
        if not here or not len(points):
            return points
        off = points[:, None] - np.array(here)[None]
        return points[np.hypot(off[..., 0], off[..., 1]).min(axis=1) > 0.6]

    def walking(self):
        """x, y, direction and speed of everybody who is walking."""
        out = []
        for k in self.tracks:
            if k.walking:
                vx, vy, _ = k.speed()
                way = math.atan2(vy, vx)
                straight = round(way / (math.pi / 2)) * math.pi / 2
                x, y = k.here
                if abs(way - straight) < SNAP:
                    way, middle = straight, np.array(k.seen)[:, 1:].mean(axis=0)     # steadier than the last place alone
                    x, y = (x, float(middle[1])) if abs(math.cos(way)) > 0.5 else (float(middle[0]), y)
                out.append((x, y, way, math.hypot(vx, vy)))
        return out

    def stepping(self, within=0.25, least=0.2):
        """x, y, direction and speed of everything that has moved in the last two or three scans. Quick rather than sure: for a robot that
        stands on one spot, where somebody has only a step to go and a false alarm costs nothing."""
        out = []
        for k in self.tracks:
            t, x, y = k.seen[-1]
            t0, x0, y0 = next(s for s in k.seen if t - s[0] <= within)
            if t > t0 and math.hypot(x - x0, y - y0) > least * (t - t0):
                out.append((x, y, math.atan2(y - y0, x - x0), math.hypot(x - x0, y - y0) / (t - t0)))
        return out

    def just_stopped(self, t, within=2.0):
        """x, y of everybody who was walking until a moment ago and stands now. Not to know somebody's pace is not enough:
        that happens when they walk past and the scan sees another side of them."""
        return [k.here for k in self.tracks if k.standing and k.walked_at is not None and t - k.walked_at < within]


class Aside:
    """Chooses where to be when a walker passes: far enough beside their line, clear of doors, and as far on as time allows, so
    that the robot glides aside while driving and stands only for a moment, or not at all.

    from_wall(points): distance to the nearest wall or piece of furniture, 0 where there is no free floor.
    robot: length, width, turning_radius. doors: rectangles x0, x1, y0, y1 that must stay free.
    """

    def __init__(self, from_wall, robot, doors, side, body):
        self.from_wall, self.doors, self.side = from_wall, doors, side
        self.long, self.wide, self.turning = robot["length"] / 2, robot["width"] / 2, robot["turning_radius"]
        self.enough = body + self.wide + 0.12                   # from their line to the middle of a robot that stands still

    @staticmethod
    def _seen_from(walker, robot):
        """Along the walk: how far the robot is before them; to the left of it: how far beside; and whether it goes their way."""
        c, s = math.cos(walker[2]), math.sin(walker[2])
        dx, dy = robot[0] - walker[0], robot[1] - walker[1]
        return dx * c + dy * s, -dx * s + dy * c, math.cos(robot[2] - walker[2])

    def way(self, walker, robot, cruise=0.6):
        """The way aside, as points x, y, yaw 5 cm apart, or None when nothing is in reach in time.

        Where there is room, the robot shifts over in a soft S and drives straight on past them. Where there is not, the S ends
        as close to the wall as it can turn, and the robot is to stand there when they pass. A path planned by cost would keep to
        the middle for as long as it can and then turn with its nose to the wall, where the collision monitor stops it.
        """
        ahead, beside, along = self._seen_from(walker, robot)
        on = -1 if along < 0 else 1                             # the robot's own direction, seen along their walk
        d, e = (v.ravel() for v in np.meshgrid(np.arange(0.9, 4.1, 0.2), np.concatenate([-np.arange(self.enough, 1.42, 0.03), np.arange(self.enough, 1.42, 0.03)])))
        across = np.abs(e - beside)
        steep = 1.5 * across / d
        long_way = LEAD + np.hypot(d, across)
        glides = (np.abs(e) >= self.side) & (LEAD + d < cruise * time_left(walker, robot) - 0.3)
        there = (ahead + on * (LEAD + d)) / walker[3]           # s until they are level with that place
        stands = long_way / cruise < there                      # a first look; the curve itself tells how long it takes
        cost = 2.0 * steep + 0.5 * across + np.where(glides, 0, 10 + 30.0 * np.maximum(self.side - 0.03 - np.abs(e), 0) + 0.5 * d)
        fits = (glides | stands) & (steep < STEEPEST)
        for k in np.flatnonzero(fits)[np.argsort(cost[fits])]:
            for run in (3.0, 2.0, 1.0) if glides[k] else (0.0,):
                points = self._curve(walker, ahead, beside, on, d[k], e[k], run, math.inf if glides[k] else there[k])
                if points is not None:
                    return points
        return None

    def _curve(self, walker, ahead, beside, on, d, e, run, within, cruise=0.6):
        """Straight for a moment, a soft S over the length d to the distance e from their line, straight on for run. None if it is not free, or
        takes longer than within."""
        u = np.arange(0, LEAD + d + run + 0.01, 0.05)
        t = np.clip((u - LEAD) / d, 0, 1)
        go, off = ahead + on * u, beside + (e - beside) * (3 * t ** 2 - 2 * t ** 3)
        slant = np.arctan2((e - beside) * 6 * (t - t ** 2) / d, on)
        c, s = math.cos(walker[2]), math.sin(walker[2])
        px, py = walker[0] + go * c - off * s, walker[1] + go * s + off * c
        if self._blocks_a_door(px[-1], py[-1], abs(c) > 0.7):
            return None
        wall = self.from_wall(np.stack([px, py], axis=1))
        # Along the way the body, and before its nose what the collision monitor wants to see. At the end room to turn.
        tilt = np.abs(np.sin(slant))
        room = np.maximum(self.turning + 0.03, (self.long + NOSE) * tilt + (self.wide + 0.03) * np.sqrt(1 - tilt ** 2) + 0.02)
        room[t >= 1] = self.turning + SPARE
        if (wall[4:] <= room[4:]).any():
            return None
        # Half speed where the monitor sees a wall ahead, and the controller slows down over the last 0.9 m
        sees_wall = (wall - self.wide) / np.maximum(tilt, 1e-3) - self.long < SLOW_AHEAD
        speed = np.minimum(np.where(sees_wall & (tilt > 0.05), cruise / 2, cruise), cruise * np.maximum(u[-1] - u, 0.12) / 0.9)
        if 0.4 + (0.05 / speed[:-2]).sum() > within:
            return None
        return np.stack([px, py, slant + walker[2]], axis=1)

    def _blocks_a_door(self, x, y, lengthways):
        long, wide = (self.long, self.wide) if lengthways else (self.wide, self.long)
        return any(k["x0"] - long - 0.08 < x < k["x1"] + long + 0.08 and k["y0"] - wide < y < k["y1"] + wide for k in self.doors)


def time_left(walker, robot, cruise=0.6):
    """Seconds until a walker and the robot are level with each other, if both keep going."""
    c, s = math.cos(walker[2]), math.sin(walker[2])
    ahead, along = (robot[0] - walker[0]) * c + (robot[1] - walker[1]) * s, math.cos(robot[2] - walker[2])
    closing = walker[3] + cruise if along < -0.3 else walker[3] - cruise if along > 0.5 else walker[3]
    return math.inf if closing < 0.1 else max(ahead, 0.0) / closing


class Waiting:
    """Remembers whom the robot stands still for, until they are a step past it.

    Somebody who stands right against the robot is out of the LiDAR's sight: it sees nothing nearer than 0.15 m. The way would
    look free just then. So they are followed in thought, at the pace they had.
    """

    def __init__(self):
        self.who, self.since = None, 0.0

    def update(self, t, blocking, walking, standing, robot):
        """blocking: walkers in sight that the robot waits for now. walking, standing: everybody in sight, x and y first.
        Returns the place of somebody out of sight who is still to be waited for, or None."""
        if blocking:
            self.who, self.since = min(blocking, key=lambda k: math.dist(k[:2], robot[:2])), t
            return None
        if self.who is None:
            return None
        x, y, way, speed = self.who
        gone = speed * (t - self.since)
        place = (x + gone * math.cos(way), y + gone * math.sin(way))
        in_sight = any(math.dist(k[:2], place) < 0.8 for k in walking) or any(math.dist(k[:2], (x, y)) < 0.8 for k in standing)
        past = (place[0] - robot[0]) * math.cos(way) + (place[1] - robot[1]) * math.sin(way) > PAST
        gone_elsewhere = t - self.since > 0.6 and math.dist(place, robot[:2]) > 1.2       # there the LiDAR would see them
        if in_sight or past or gone_elsewhere or t - self.since > 6.0:
            self.who = None
            return None
        return place


class BeforeGoal:
    """Chooses where to wait while somebody stands on the goal. In front of a room that is mostly the guest who ordered.

    There is no path to such a goal, and the robot would stop wherever it was when it first saw them. So it drives on to a place
    a few steps before them, in line with the goal and clear of doors, and stands still there.

    from_wall, robot, doors: as for Aside. near: m from the goal within which something keeps the planner from it.
    """

    def __init__(self, from_wall, robot, doors, near):
        self.from_wall, self.doors, self.near = from_wall, doors, near
        self.long, self.wide, self.room = robot["length"] / 2, robot["width"] / 2, robot["turning_radius"] + SPARE
        self.goal, self.place, self.seen_at, self.arrived = None, None, None, False

    def update(self, t, goal, things, robot, speed):
        """goal: x, y. things: the points of all that stands around. robot: x, y, yaw.
        Returns x, y, yaw of the place to be, which is where the robot stands once it is there. None when the goal is free, or
        when the robot is too close already to choose a place before it."""
        if self.goal is None or math.dist(goal, self.goal) > 0.01:
            self.goal, self.place, self.seen_at, self.arrived = goal, None, None, False
        gap = np.hypot(things[:, 0] - goal[0], things[:, 1] - goal[1])
        limit = self.near + (0 if self.seen_at is None else 0.10)       # they shift their weight, and that is not leaving
        if (gap < limit).any():
            self.seen_at = t
        elif self.seen_at is None or t - self.seen_at > 0.5:
            self.place, self.seen_at, self.arrived = None, None, False
            return None
        if math.dist(robot[:2], goal) < 0.3:                            # it is all but there
            return None
        if self.arrived and math.dist(robot[:2], self.place[:2]) < 0.5:
            return robot
        self.arrived = False
        them = things[gap < limit + 0.6]
        if len(them) and (self.place is None or not KEEP_OFF[0] < self._free(np.array([self.place[:2]]), self.place[2], them)[0] < KEEP_OFF[2]):
            self.place = self._choose(goal, them, things, robot, speed)
        if self.place is None:
            return None
        self.arrived = math.dist(robot[:2], self.place[:2]) < 0.18
        return robot if self.arrived else self.place

    def _free(self, places, yaw, points):
        """From the robot's body at each of the places to the nearest of the points."""
        c, s = math.cos(yaw), math.sin(yaw)
        off = points[None] - places[:, None]
        along, beside = np.abs(off[..., 0] * c + off[..., 1] * s), np.abs(-off[..., 0] * s + off[..., 1] * c)
        return np.hypot(np.maximum(along - self.long, 0), np.maximum(beside - self.wide, 0)).min(axis=1)

    def _doors(self, places, lengthways):
        """For each place: whether the body is on floor that a door needs, and how many doors are right beside it."""
        long, wide = (self.long, self.wide) if lengthways else (self.wide, self.long)
        on, beside = np.zeros(len(places), bool), np.zeros(len(places))
        for k in self.doors:
            dx = np.maximum(k["x0"] - places[:, 0], places[:, 0] - k["x1"]) - long
            dy = np.maximum(k["y0"] - places[:, 1], places[:, 1] - k["y1"]) - wide
            along, off = (dx, dy) if lengthways else (dy, dx)
            on |= (along < 0.05) & (off < 0.03)
            beside += (along < 0.02) & (off < 0.8)
        return on, beside

    def _choose(self, goal, them, things, robot, speed):
        best, chosen = math.inf, None
        d, e = (v.ravel() for v in np.meshgrid(np.arange(1.2, 3.2, 0.05), np.arange(-0.5, 0.51, 0.025)))
        for quarter in range(4):                                # the corridors run along the axes
            yaw = math.remainder(quarter * math.pi / 2, math.tau)
            c, s = round(math.cos(yaw)), round(math.sin(yaw))
            places = np.stack([goal[0] - d * c - e * s, goal[1] - d * s + e * c], axis=1)
            ahead = (places[:, 0] - robot[0]) * c + (places[:, 1] - robot[1]) * s
            wall, (on, beside) = self.from_wall(places), self._doors(places, c != 0)
            fits = (ahead > speed ** 2 / 0.8 + 0.2) & (wall > self.room) & ~on
            at = np.flatnonzero(fits)
            steps = np.linspace(0, 1, 40)[None, :, None]        # nothing but floor from there to the goal: not from inside a room
            line = places[at][:, None] * (1 - steps) + np.asarray(goal) * steps
            fits[at] = (self.from_wall(line.reshape(-1, 2)).reshape(len(at), 40) > 0.02).all(axis=1)
            places, wall, beside, sideways = places[fits], wall[fits], beside[fits], np.abs(e[fits])
            if not len(places):
                continue
            free = self._free(places, yaw, them)
            way = np.hypot(places[:, 0] - robot[0], places[:, 1] - robot[1])
            cost = np.abs(free - KEEP_OFF[1]) + 0.4 * beside + 2.0 * np.maximum(FAR - wall, 0) + 0.3 * sideways + 0.02 * way
            cost[(free < KEEP_OFF[0] + 0.1) | (free > KEEP_OFF[2] - 0.2) | (self._free(places, yaw, things) < 0.35)] = math.inf
            k = int(cost.argmin())
            if cost[k] < best:
                best, chosen = cost[k], (float(places[k, 0]), float(places[k, 1]), yaw)
        return chosen


def close_around(grid, corner, cell, points, radius):
    """Marks every cell of the grid whose middle is nearer than radius to one of the points. corner: x, y of the grid's first cell's corner."""
    for x, y in np.asarray(points, float).reshape(-1, 2):
        rows, cols = (slice(max(int((v - o - radius) / cell), 0), max(int((v - o + radius) / cell) + 2, 0)) for v, o in ((y, corner[1]), (x, corner[0])))
        part = grid[rows, cols]
        dy, dx = (np.arange(k.start, k.start + n) * cell + cell / 2 + o - v for k, n, v, o in ((rows, part.shape[0], y, corner[1]), (cols, part.shape[1], x, corner[0])))
        part |= dx ** 2 + dy[:, None] ** 2 < radius ** 2


def closed_floor(walker, robot, side, cruise=0.6):
    """What a walker makes impossible to drive over, as strips (x0, y0, x1, y1, True) and round places (x, y, False).

    robot: x, y, yaw. side: how far beside the walker's line the robot's middle must be when they pass.

    Closing the whole way ahead of a walker would leave no path in a corridor: beside them there are only a few centimetres
    to spare, and one narrow spot anywhere would block it. The robot must be out of the way where the two meet, and as long as
    both keep going that place does not move. So only that stretch is closed.
    """
    x, y, way, speed = walker
    c, s = math.cos(way), math.sin(way)
    ahead = (robot[0] - x) * c + (robot[1] - y) * s             # along the walk: how far the robot is before them
    beside = abs(-(robot[0] - x) * s + (robot[1] - y) * c)
    out_of_the_way = beside > side - 0.04
    along = math.cos(robot[2] - way)                            # 1: the robot goes their way, -1: towards them
    place = lambda a, b: [(x + a * c, y + a * s, x + b * c, y + b * s, True)] if b - a > 0.1 else []
    if ahead < (-0.5 if out_of_the_way else -PAST):
        return []                                               # they have passed, and are a step away
    if not out_of_the_way and abs(along) > 0.3:
        # Nowhere to go yet. Something may still come into reach; if not, stand still in good time and let them pass
        return [(x, y, False)] if time_left(walker, robot) < STOP_FOR else []
    if along < -0.3:                                            # towards each other
        meet = ahead * speed / (speed + cruise)
        last = meet + MEETING if out_of_the_way else min(meet + MEETING, ahead - LEAVE)
        return place(max(meet - MEETING, -0.3), last)
    if along > 0.5:                                             # they come from behind
        return place(ahead + LEAVE, ahead + 5.0) if speed > cruise else []
    last = max(speed * 4.0, 1.0)                                # they cross
    if not out_of_the_way and ahead < last + LEAVE:
        last = ahead - LEAVE
    return place(-0.3, last)
