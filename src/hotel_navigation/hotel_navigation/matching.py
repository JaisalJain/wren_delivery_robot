"""Finds the robot on the map by laying a LiDAR scan over it."""
import math

import numpy as np
from scipy.ndimage import distance_transform_edt

FAR = 1.0           # m: further from a wall than this makes no difference


class Matcher:
    def __init__(self, grid, cell, origin):
        """grid: rows from south to north, 100 where there is something."""
        self.cell, self.origin = cell, origin
        self.floor = np.asarray(grid) == 0
        self.away = np.minimum(distance_transform_edt(np.asarray(grid) < 65) * cell, FAR).astype(np.float32)

    def _distance(self, x, y):
        col = ((x - self.origin[0]) / self.cell).astype(np.int32)
        row = ((y - self.origin[1]) / self.cell).astype(np.int32)
        inside = (col >= 0) & (row >= 0) & (col < self.away.shape[1]) & (row < self.away.shape[0])
        return np.where(inside, self.away[np.where(inside, row, 0), np.where(inside, col, 0)], FAR)

    @staticmethod
    def _points(points, turn):
        c, s = np.cos(turn), np.sin(turn)
        return points[:, 0] * c - points[:, 1] * s, points[:, 0] * s + points[:, 1] * c

    def fit(self, points, pose, near=0.10):
        """Share of the scan that lies on something in the map, 0 to 1, if the robot stood at this pose."""
        x, y = self._points(points, pose[2])
        return float((self._distance(x + pose[0], y + pose[1]) < near).mean())

    def on_open_floor(self, points, from_wall=0.18):
        """Which points lie on floor that is free in the map, and not just beside a wall."""
        col = ((points[:, 0] - self.origin[0]) / self.cell).astype(np.int32)
        row = ((points[:, 1] - self.origin[1]) / self.cell).astype(np.int32)
        inside = (col >= 0) & (row >= 0) & (col < self.away.shape[1]) & (row < self.away.shape[0])
        col, row = np.where(inside, col, 0), np.where(inside, row, 0)
        return inside & self.floor[row, col] & (self.away[row, col] > from_wall)

    def from_wall(self, points):
        """Distance to the nearest wall or piece of furniture, up to 1 m. 0 where the map shows no free floor."""
        return np.where(self.on_open_floor(points, 0.0), self._distance(points[:, 0], points[:, 1]), 0.0)

    def _best(self, points, pose, reach, step, turn, turn_step, blur, prefer_near):
        shift = np.arange(-reach, reach + 1e-9, step)
        dx, dy = (v.ravel() for v in np.meshgrid(shift, shift))
        best = (-1.0, pose)
        for a in np.arange(-turn, turn + 1e-9, turn_step):
            x, y = self._points(points, pose[2] + a)
            d = self._distance(x[None] + (pose[0] + dx)[:, None], y[None] + (pose[1] + dy)[:, None])
            score = np.exp(-(d / blur) ** 2 / 2).mean(axis=1) - prefer_near * (np.hypot(dx, dy) + abs(a) / 3)
            k = int(score.argmax())
            if score[k] > best[0]:
                best = (float(score[k]), (pose[0] + dx[k], pose[1] + dy[k], pose[2] + a))
        return best[1]

    def find(self, points, pose, reach=1.0, turn=math.radians(15)):
        """The best pose within reach of a guess. Between two that fit equally well, the nearer one wins."""
        some = points[:: max(1, len(points) // 90)]
        pose = self._best(some, pose, reach, 0.08, turn, math.radians(3), 0.10, 0.02)
        pose = self._best(some, pose, 0.12, 0.03, math.radians(3), math.radians(0.75), 0.05, 0.0)
        pose = self._best(points, pose, 0.04, 0.01, math.radians(0.9), math.radians(0.15), 0.03, 0.0)
        return pose[0], pose[1], math.remainder(pose[2], math.tau)

    def find_anywhere(self, points):
        """The best pose on the whole floor, for a robot that has no idea where it is."""
        some = points[:: max(1, len(points) // 60)]
        every = max(1, round(0.12 / self.cell))
        rows, cols = np.nonzero(self.floor[::every, ::every] & (self.away[::every, ::every] > 0.3))
        px, py = self.origin[0] + (cols * every + 0.5) * self.cell, self.origin[1] + (rows * every + 0.5) * self.cell
        tries = []
        for turn in np.arange(-math.pi, math.pi, math.radians(3)):
            x, y = self._points(some, turn)
            score = np.exp(-(self._distance(x[None] + px[:, None], y[None] + py[:, None]) / 0.12) ** 2 / 2).mean(axis=1)
            k = int(score.argmax())
            tries.append((float(score[k]), (px[k], py[k], turn)))
        tries.sort(reverse=True)
        found = [self.find(points, pose, 0.2, math.radians(4)) for _, pose in tries[:4]]
        return max(found, key=lambda pose: self.fit(points, pose, 0.05))
