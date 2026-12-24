"""What one tag in one camera picture says: how far, where, at what angle, and how clearly it was read."""
import math
from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Camera:
    """The lens, as in a CameraInfo message. The picture has no distortion."""
    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int

    @classmethod
    def from_info(cls, info):
        if not (info.width and info.height and info.p[0] and info.p[5]):
            return None
        return cls(info.p[0], info.p[5], info.p[2], info.p[6], info.width, info.height)

    @property
    def matrix(self):
        return np.array([[self.fx, 0, self.cx], [0, self.fy, self.cy], [0, 0, 1]], float)


@dataclass(frozen=True)
class Reading:
    """One tag in one picture. Positions are in the camera's optical frame: x right, y down, z forward."""
    tag_id: int
    hamming: int            # damaged squares the detector had to guess
    margin: float           # contrast between the black and white squares, 0 to 255
    size_px: float          # shortest side in the picture
    border_px: float        # distance from the nearest corner to the edge of the picture
    fit_px: float           # how far the corners are from those of a real square
    position: tuple         # centre of the tag, metres
    rotation: tuple         # 3 x 3, tag to camera. Tag axes: x to its right, y up, z out of the wall

    @property
    def distance(self):
        """From the lens to the centre of the tag, metres."""
        return math.sqrt(sum(v * v for v in self.position))

    @property
    def view_angle(self):
        """How far the lens is from straight in front of the tag, radians."""
        normal = np.array(self.rotation)[:, 2]
        towards_lens = -np.array(self.position) / self.distance
        return math.acos(max(-1.0, min(1.0, float(normal @ towards_lens))))

    @property
    def quaternion(self):
        """The rotation as x, y, z, w."""
        r = np.array(self.rotation)
        w = math.sqrt(max(0.0, 1 + r[0, 0] + r[1, 1] + r[2, 2])) / 2
        x = math.sqrt(max(0.0, 1 + r[0, 0] - r[1, 1] - r[2, 2])) / 2
        y = math.sqrt(max(0.0, 1 - r[0, 0] + r[1, 1] - r[2, 2])) / 2
        z = math.sqrt(max(0.0, 1 - r[0, 0] - r[1, 1] + r[2, 2])) / 2
        return (math.copysign(x, r[2, 1] - r[1, 2]), math.copysign(y, r[0, 2] - r[2, 0]),
                math.copysign(z, r[1, 0] - r[0, 1]), w)


def read(detection, camera, size):
    """Turns a detection message into a Reading, or None if its corners do not make a square in front of the lens."""
    # The detector lists corners from the bottom left, anticlockwise; the solver wants them clockwise from the top left.
    corners = np.array([[c.x, c.y] for c in detection.corners], float)[::-1]
    h = size / 2
    square = np.array([[-h, h, 0], [h, h, 0], [h, -h, 0], [-h, -h, 0]], float)
    try:
        found, turns, places, errors = cv2.solvePnPGeneric(square, corners, camera.matrix, None, flags=cv2.SOLVEPNP_IPPE_SQUARE)
    except cv2.error:
        return None
    if not found or not np.all(np.isfinite(places[0])) or places[0][2, 0] <= 0:
        return None
    rotation, _ = cv2.Rodrigues(turns[0])
    x, y = corners[:, 0], corners[:, 1]
    return Reading(
        tag_id=int(detection.id), hamming=int(detection.hamming), margin=float(detection.decision_margin),
        size_px=float(min(np.linalg.norm(corners - np.roll(corners, 1, axis=0), axis=1))),
        border_px=float(min(x.min(), y.min(), camera.width - 1 - x.max(), camera.height - 1 - y.max())),
        fit_px=float(np.ravel(errors)[0]), position=tuple(float(v) for v in places[0].ravel()),
        rotation=tuple(map(tuple, rotation.tolist())))
