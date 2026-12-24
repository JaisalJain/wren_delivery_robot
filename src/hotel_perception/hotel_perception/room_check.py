"""Decides whether the robot is standing at the tag it expects. Plain Python, so it can be tested without a robot.

The room is confirmed only after the expected tag has been read clearly in several pictures in a row, all of them
taken after the check began, all close enough, and with the tag in the same place each time. Anything doubtful starts
the count again: a picture without the tag, a missed picture, a second tag nearby, or a robot that is still moving.
"""
import math
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class Rules:
    frames_needed: int = 5
    max_distance: float = 1.5           # metres from the lens; the tag must be nearer than this
    max_view_angle: float = math.radians(45)    # from straight in front of the tag
    min_margin: float = 12.0            # contrast of the squares, 0 to 255
    min_size_px: float = 40.0
    min_border_px: float = 4.0
    max_fit_px: float = 2.0
    max_age: float = 0.5                # seconds between taking a picture and using it
    max_gap: float = 0.25               # seconds between two pictures in a row
    max_shift: float = 0.02             # metres the tag may move while it is being confirmed


class RoomCheck:
    def __init__(self, expected_id, started, rules=Rules()):
        self.expected_id, self.started, self.rules = expected_id, started, rules
        self.attempt = 1                # goes up each time a count is broken off
        self.frames_agreed = 0          # the longest count so far
        self.last_fresh = None          # stamp of the last usable picture
        self._run, self._run_id, self._run_place = 0, None, None
        self._near, self._any = Counter(), Counter()

    @property
    def verified(self):
        return self._run_id == self.expected_id and self._run >= self.rules.frames_needed

    @property
    def refused(self):
        """True once a different tag has been read as surely as the right one would have to be."""
        return self._run_id not in (None, self.expected_id) and self._run >= self.rules.frames_needed

    @property
    def seen_tag_id(self):
        """The tag that was read: the nearby one read most often, or else any other. -1 if there was none."""
        if self.verified:
            return self.expected_id
        for seen in (self._near, self._any):
            if seen:
                return seen.most_common(1)[0][0]
        return -1

    def clear(self, r):
        """Is this reading good enough to count?"""
        q = self.rules
        return (r.hamming == 0 and r.margin >= q.min_margin and r.size_px >= q.min_size_px and r.border_px >= q.min_border_px
                and r.fit_px <= q.max_fit_px and self.near(r) and r.view_angle <= q.max_view_angle)

    def near(self, r):
        return r.distance < self.rules.max_distance

    def frame(self, stamp, now, readings, missed=False):
        """Takes in one picture. stamp: when it was taken; missed: a picture before it was never looked at."""
        if self.verified or self.refused:
            return
        if stamp <= self.started:
            return                      # taken before the check began, perhaps somewhere else
        if self.last_fresh is not None and stamp <= self.last_fresh:
            self._break()               # out of order, or the same picture again
            return
        if not -0.05 <= now - stamp <= self.rules.max_age:
            self._break()
            return
        gap = missed or (self.last_fresh is not None and stamp - self.last_fresh > self.rules.max_gap)
        self.last_fresh = stamp
        self._any.update({r.tag_id for r in readings})
        near = [r for r in readings if self.near(r)]
        self._near.update({r.tag_id for r in near})
        # Exactly one tag may be nearby. A second one, however faint, means the answer is not certain.
        if len(near) != 1 or not self.clear(near[0]):
            self._break()
            return
        tag = near[0]
        steady = self._run_place is not None and math.dist(tag.position, self._run_place) <= self.rules.max_shift
        if gap or tag.tag_id != self._run_id or not steady:
            self._break()
            self._run_id, self._run_place = tag.tag_id, tag.position
        self._run += 1
        if tag.tag_id == self.expected_id:
            self.frames_agreed = max(self.frames_agreed, self._run)

    def _break(self):
        if self._run:
            self.attempt += 1
        self._run, self._run_id, self._run_place = 0, None, None
