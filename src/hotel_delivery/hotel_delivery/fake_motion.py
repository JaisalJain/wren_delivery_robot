"""How the pretend robot moves: along the middle of the corridor, with rounded corners and gentle speed changes."""
import math

from .rules import Pose

ACCELERATION = 0.4      # m/s2
TURN_RATE = 1.0         # rad/s
CORNER = 0.6            # m: radius of rounded corners
STEP = 0.05             # m between points on a curve


def turn_between(a, b):
    return math.atan2(math.sin(b - a), math.cos(b - a))


def _middle(span):
    return (span[0] + span[1]) / 2


def route(start, goal, building):
    """Points from start to goal through the corridor and the wing."""
    centre, wing, wall = _middle(building["corridor"]["y"]), _middle(building["wing"]["x"]), building["corridor"]["y"][1]
    in_wing = lambda p: p.x > building["wing"]["x"][0] and p.y > wall
    points = [(start.x, start.y)]
    if in_wing(start) != in_wing(goal):
        corner = (wing, centre)
        if in_wing(goal):
            points += [(start.x + 1.5, centre), corner, (wing, goal.y - 0.8)]
        else:
            points += [(wing, start.y - 0.8), corner, (goal.x + 1.5, centre)]
    elif not in_wing(goal) and abs(goal.x - start.x) > 3.5:
        ahead = math.copysign(1.5, goal.x - start.x)
        points += [(start.x + ahead, centre), (goal.x - ahead / 2, centre)]
    points.append((goal.x, goal.y))
    kept = points[:1]
    for p in points[1:]:
        if math.dist(p, kept[-1]) > 0.03:
            kept.append(p)
    return _rounded(kept)


def _rounded(points):
    out = points[:1]
    for before, corner, after in zip(points, points[1:], points[2:]):
        a, b = math.dist(before, corner), math.dist(corner, after)
        cut = min(CORNER, a / 2, b / 2)
        p = [corner[i] + (before[i] - corner[i]) * cut / a for i in (0, 1)]
        q = [corner[i] + (after[i] - corner[i]) * cut / b for i in (0, 1)]
        steps = max(2, int(2 * cut / STEP))
        for k in range(steps + 1):
            t = k / steps
            out.append(tuple((1 - t) ** 2 * p[i] + 2 * t * (1 - t) * corner[i] + t * t * q[i] for i in (0, 1)))
    return out + points[-1:]


class Drive:
    """Moves along points and ends facing `yaw`. `limit`: stop after this many metres. `back`: drive in reverse."""

    def __init__(self, pose, points, yaw, speed, limit=math.inf, back=False):
        self.pose, self.points, self.yaw, self.top, self.back = pose, points, yaw, speed, back
        self.marks = [0.0]
        for a, b in zip(points, points[1:]):
            self.marks.append(self.marks[-1] + math.dist(a, b))
        self.length = min(self.marks[-1], limit)
        self.cut_short = limit < self.marks[-1]
        self.at, self.speed, self.stopping, self.done = 0.0, 0.0, False, False

    def left(self):
        return max(0.0, self.marks[-1] - self.at)

    def _place(self, at):
        for k in range(1, len(self.marks)):
            if at <= self.marks[k] or k == len(self.marks) - 1:
                a, b, size = self.points[k - 1], self.points[k], self.marks[k] - self.marks[k - 1]
                t = min(1.0, (at - self.marks[k - 1]) / size) if size else 1.0
                heading = math.atan2(b[1] - a[1], b[0] - a[0]) + (math.pi if self.back else 0.0)
                return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, heading
        return self.points[0][0], self.points[0][1], self.yaw

    def step(self, dt):
        """Moves for dt seconds and returns the new pose."""
        x, y, heading = self._place(self.at)
        going = self.at < self.length - 1e-6 and not (self.stopping and self.speed <= 0.0)
        aim = heading if going else self.pose.yaw if self.cut_short or self.stopping else self.yaw
        off = turn_between(self.pose.yaw, aim)
        yaw = self.pose.yaw + max(-TURN_RATE * dt, min(TURN_RATE * dt, off))
        if going:
            if self.speed == 0.0 and abs(off) > 0.05 and not self.stopping:
                pass                    # turn on the spot first
            else:
                brake = math.sqrt(2 * ACCELERATION * (self.length - self.at))
                wanted = 0.0 if self.stopping else min(self.top, brake)
                change = max(-1.0 * dt, min(ACCELERATION * dt, wanted - self.speed))
                self.speed = max(0.0, self.speed + change)
                if not self.stopping:
                    self.speed = max(self.speed, 0.01)
                self.at = min(self.length, self.at + self.speed * dt)
                x, y, _ = self._place(self.at)
        else:
            self.speed = 0.0
            self.done = abs(turn_between(yaw, aim)) < 0.005
        self.pose = Pose(x, y, math.atan2(math.sin(yaw), math.cos(yaw)))
        return self.pose


class Spin:
    """One full turn on the spot."""

    def __init__(self, pose):
        self.pose, self.start, self.turned, self.done, self.stopping, self.speed = pose, pose.yaw, 0.0, False, False, 0.0
        self.cut_short = False

    def step(self, dt):
        self.turned = min(2 * math.pi, self.turned + TURN_RATE * dt)
        self.done = self.stopping or self.turned >= 2 * math.pi
        yaw = self.start + self.turned
        self.pose = Pose(self.pose.x, self.pose.y, math.atan2(math.sin(yaw), math.cos(yaw)))
        return self.pose

    def left(self):
        return 0.0
