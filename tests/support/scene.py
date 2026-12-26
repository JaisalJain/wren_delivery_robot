"""Puts things and people in the robot's way, pushes it, and silences its LiDAR.

The simulator side belongs to `hotel_gazebo.scene`. README.md describes what it must offer. This file is the only
place that calls it, and it keeps the record of what stood where, so that distances can be worked out afterwards.
"""
import math

import numpy as np

from . import geometry as geo
from .plan import CONFIG, DOCK, LAYOUT, ROBOT

_ACROSS = CONFIG["building"]["corridor"]["y"][1] - CONFIG["building"]["corridor"]["y"][0]

# Length along the corridor, width across it, height. Metres.
SIZES = {
    "suitcase": (0.25, 0.40, 0.55),            # stands upright, just below the LiDAR
    "low_box": (0.40, 0.40, 0.25),
    "trolley": (0.60, _ACROSS / 2, 1.00),
    "barrier": (0.30, _ACROSS - 0.10, 1.00),
    "box": (0.40, 0.40, 0.80),
    "card": (0.004, 0.30, 0.30),               # held in front of a tag
}
KINDS = ["box", "low_box", "suitcase"]         # the LiDAR sees the first, only the depth camera the other two


class Scene:
    def __init__(self, recorder):
        from hotel_gazebo.scene import Scene as Simulator
        self.recorder, self.simulator = recorder, Simulator(recorder.node)

    def add(self, name, kind, x, y, yaw=0.0, z=0.0):
        """Returns once the thing is in the world. x and y are its middle, z its underside."""
        size = SIZES[kind]
        self.simulator.add(name, kind, size, x, y, z, yaw)
        self._remember(name, kind=kind, person=False, size=list(size), flat=kind == "card", at=(x, y, yaw))
        track = self.recorder.things[name]["track"]
        if math.dist(track[-1][1:3], (x, y)) > 0.05:
            raise AssertionError(f"{name} should stand at ({x:.2f}, {y:.2f}) but Gazebo has it at {track[-1][1:3]}")
        return track[0][0]

    def walk(self, name, path, speed=0.8):
        """A person walks along a path and stays at its end. Returns once they are in the world."""
        radius = self.simulator.walk(name, [tuple(map(float, p)) for p in path], speed)
        self._remember(name, kind="person", person=True, radius=float(radius), at=None)
        return self.recorder.things[name]["track"][0][0]

    def _remember(self, name, at, **thing):
        now = self.recorder.now
        self.recorder.things[name] = dict(thing, track=[[now, *at]] if at else [], gone=None, seen=False)
        self.recorder.until(lambda: self.recorder.things[name]["seen"], 2.0, f"the true position of {name} on /ground_truth/things")

    def remove(self, name):
        self.simulator.remove(name)
        self.recorder.things[name]["gone"] = self.recorder.now

    def clear(self):
        for name, thing in list(self.recorder.things.items()):
            if not thing["gone"]:
                self.remove(name)
        self.lidar(True)

    def lidar(self, on):
        self.simulator.lidar(on)
        return self.recorder.mark("lidar", on)

    def push(self, sideways):
        """Moves the robot to its left (or right, when negative) at once, as if someone had shoved it."""
        self.simulator.push_robot(0.0, float(sideways), 0.0)
        return self.recorder.mark("pushed", sideways)

    def cover_tag(self, place):
        """Hangs a card just in front of a room's tag, or the dock's ("dock")."""
        tag = DOCK["tag"] if place == "dock" else LAYOUT["rooms"][place]["tag"]
        away = 0.015
        self.add(f"card_{place}", "card", tag["x"] + away * math.cos(tag["facing"]), tag["y"] + away * math.sin(tag["facing"]),
                 tag["facing"], tag["z"] - SIZES["card"][2] / 2)

    def uncover_tag(self, place):
        self.remove(f"card_{place}")


def ahead(pose, distance):
    """The point that lies so far in front of the robot's front edge."""
    reach = ROBOT["length"] / 2 + distance
    return pose[0] + reach * math.cos(pose[2]), pose[1] + reach * math.sin(pose[2])


def places(dice, room, count):
    """Spots where something leaves room to pass, clear of every stop position and the dock. The first one lies on the way to the room."""
    found, stops = [], [r["stop"] for r in LAYOUT["rooms"].values()]
    while len(found) < count:
        kind, x, y = dice.choice(KINDS), dice.uniform(7.3, 20.0 if found else min(20.0, LAYOUT["rooms"][room]["stop"]["x"] - 1.1)), dice.uniform(-0.6, 0.6)
        size = SIZES[kind][:2]
        if min(math.dist((x, y), (s["x"], s["y"])) for s in [*stops, DOCK["staging"]]) < 1.1 or any(abs(x - q[1]) < 2.5 for q in found):
            continue
        across = np.arange(-1.2, 1.2, 0.02)
        solid = [geo.box_corners(b)[None] for b in geo.fixed_boxes()] + [geo.rectangle(x, y, 0, *size)]
        body = geo.rectangle(across * 0 + x, across, across * 0, ROBOT["length"] + 0.6, ROBOT["width"] + 0.4)
        if np.min([geo.polygon_distance(body, s) for s in solid], axis=0).max() > 0:
            found.append((kind, x, y))
    return found
