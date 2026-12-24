"""Where the dock is, from many readings of its tag. Plain Python, so it can be tested without a robot.

One reading from the staging position can have the tag turned by 2 degrees, which moves the docked position 3 cm sideways.
The error shrinks with the square of the distance, so every reading is weighted by its distance to the power of minus
four, and what is seen from close by soon outweighs the rest. All positions are in the odometry frame, where the dock
stands still.
"""
import math


class DockFix:
    def __init__(self, memory=1.0, jump=0.15, turn=math.radians(15), full=45, near=0.6):
        """memory: seconds without a reading after which the old ones are forgotten; jump, turn: a reading further off than
        this also starts afresh, because the robot has been moved or its wheels have slipped; full: old readings never
        weigh more than this many taken from `near` metres, so the average can still follow."""
        self.memory, self.jump, self.turn, self.near, self.most = memory, jump, turn, near, full * near ** -4
        self.weight, self.stamp = 0.0, None
        self.x = self.y = self.c = self.s = 0.0

    def add(self, stamp, x, y, facing, distance):
        """x, y: the tag; facing: the way its printed side points; distance: from the lens."""
        if self.stamp is not None and self.weight:
            off = math.remainder(facing - self.facing, math.tau)
            if not 0 <= stamp - self.stamp <= self.memory or math.dist((x, y), (self.x, self.y)) > self.jump or abs(off) > self.turn:
                self.weight = 0.0
        self.stamp = stamp
        w = max(distance, 0.1) ** -4
        old = min(self.weight, self.most)
        mix = lambda a, b: (old * a + w * b) / (old + w)
        self.x, self.y = mix(self.x, x), mix(self.y, y)
        self.c, self.s = mix(self.c, math.cos(facing)), mix(self.s, math.sin(facing))
        self.weight = old + w

    @property
    def facing(self):
        return math.atan2(self.s, self.c)
