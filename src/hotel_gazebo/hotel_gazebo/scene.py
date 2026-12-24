"""Puts obstacles and people in Wren's way, pushes it, and silences its LiDAR.

    from hotel_gazebo.scene import Scene
    scene = Scene(node)
    scene.add("left_behind", "suitcase", (0.25, 0.40, 0.55), x=12.0, y=0.3)
    radius = scene.walk("somebody", [(20.4, 0.3), (8.6, 0.3)], speed=0.8)
    scene.push_robot(0.0, 0.5, 0.0)
    scene.lidar(False)
    scene.remove("left_behind")

Every call returns once it has happened in the simulation. The true position of everything added here is on
/ground_truth/things. From a terminal: ros2 run hotel_gazebo scene --help
"""
import math
import threading
import time

from geometry_msgs.msg import PoseStamped
from gz.msgs10.boolean_pb2 import Boolean
from hotel_description import NAME
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
from tf2_msgs.msg import TFMessage

from .world import World

# Usual sizes: along x, along y, height. A caller may ask for any other.
SIZES = {
    "suitcase": (0.25, 0.40, 0.55),
    "low_box": (0.40, 0.40, 0.25),
    "trolley": (0.60, 1.20, 1.00),
    "barrier": (0.30, 2.30, 1.00),
    "box": (0.40, 0.40, 0.80),
    "card": (0.004, 0.30, 0.30),
}
COLOURS = {"suitcase": "0.20 0.26 0.30", "low_box": "0.62 0.47 0.31", "trolley": "0.58 0.46 0.26",
           "barrier": "0.55 0.16 0.12", "box": "0.62 0.47 0.31", "card": "0.93 0.91 0.86"}
LINK = "thing"         # by this name of their only link, things are told from the rest of the world
PERSON_RADIUS, PERSON_HEIGHT, PERSON_COLOUR = 0.25, 1.70, "0.25 0.30 0.36"


def _seconds(stamp):
    return stamp.sec + 1e-9 * stamp.nanosec


def _yaw(q):
    return 2 * math.atan2(q.z, q.w)


class Scene:
    def __init__(self, node):
        """node: a running rclpy node, whose executor spins in another thread."""
        self.world = World()
        self._news = threading.Condition()
        self._things, self._removed, self._robot, self._now = {}, {}, None, 0.0
        group = MutuallyExclusiveCallbackGroup()
        node.create_subscription(TFMessage, "/ground_truth/things", self._on_things, 100, callback_group=group)
        node.create_subscription(PoseStamped, "/ground_truth/pose", self._on_robot, 10, callback_group=group)

    # What the simulation says
    def _on_things(self, msg):
        with self._news:
            for t in msg.transforms:
                name, when, at = t.child_frame_id, _seconds(t.header.stamp), t.transform
                if when > self._removed.get(name, -1.0):        # not a late word from something already gone
                    self._things[name] = (at.translation.x, at.translation.y, _yaw(at.rotation))
            self._news.notify_all()

    def _on_robot(self, msg):
        with self._news:
            self._robot, self._now = msg.pose, _seconds(msg.header.stamp)
            self._news.notify_all()

    def _until(self, true, what, limit=10.0):
        with self._news:
            if not self._news.wait_for(true, limit):
                raise RuntimeError(f"{what} (waited {limit:.0f} s; is the simulation running?)")

    def _names(self):
        """What has been added, asked from Gazebo itself, so that a program that has just started knows it too."""
        return {n for n, m in self.world.models().items() if any(link.name == LINK for link in m.link)}

    def things(self):
        """Names and true positions (x, y, yaw) of everything added."""
        names = self._names()
        self._until(lambda: names <= set(self._things), "a thing does not tell its position")
        with self._news:
            return {n: self._things[n] for n in names}

    # What a caller can do
    def _add(self, name, shape, colour, height, plugin, x, y, z=0.0, yaw=0.0):
        if name in self.world.models():
            raise ValueError(f"there is already a {name}")
        self.world.add(name, f'''<sdf version="1.9"><model name="{name}"><static>true</static>
            <link name="{LINK}"><pose>0 0 {height / 2} 0 0 0</pose>
            <collision name="collision"><geometry>{shape}</geometry></collision>
            <visual name="visual"><geometry>{shape}</geometry><material><ambient>{colour} 1</ambient><diffuse>{colour} 1</diffuse>
            <specular>0.1 0.1 0.1 1</specular></material></visual></link>
            <plugin filename="hotel_thing" name="hotel_gazebo::Thing">{plugin}</plugin></model></sdf>''', x, y, z, yaw)
        self._until(lambda: name in self._things, f"{name} did not appear")

    def add(self, name, kind, size, x, y, z=0.0, yaw=0.0):
        """Stands a thing in the world. size: along x, along y, height, before turning. x, y: its middle. z: its underside."""
        if kind not in COLOURS:
            raise ValueError(f"{kind} is not one of {', '.join(COLOURS)}")
        size = [float(v) for v in size or SIZES[kind]]
        self._add(name, "<box><size>{} {} {}</size></box>".format(*size), COLOURS[kind], size[2], "", x, y, z, yaw)

    def walk(self, name, path, speed=0.8):
        """Sends a plain upright cylinder along the path [(x, y), ...]. It starts at once and stays at the last point.
        Returns the radius of the circle that holds the body."""
        path = [(float(x), float(y)) for x, y in path]
        if len(path) < 2 or speed <= 0:
            raise ValueError("a walk needs two points or more, and a speed above zero")
        corners = "  ".join(f"{x} {y}" for x, y in path)
        yaw = math.atan2(path[1][1] - path[0][1], path[1][0] - path[0][0])
        self._add(name, f"<cylinder><radius>{PERSON_RADIUS}</radius><length>{PERSON_HEIGHT}</length></cylinder>", PERSON_COLOUR,
                  PERSON_HEIGHT, f"<path>{corners}</path><speed>{float(speed)}</speed>", *path[0], yaw=yaw)
        return PERSON_RADIUS

    def remove(self, name):
        if name not in self._names():
            raise ValueError(f"there is no {name}")
        self.world.remove(name)
        end = time.monotonic() + 10
        while name in self.world.models():
            if time.monotonic() > end:
                raise RuntimeError(f"{name} did not go")
            time.sleep(0.002)
        with self._news:
            self._removed[name] = self._now + 0.02      # the robot's position, our clock here, comes every 0.02 s
            self._things.pop(name, None)

    def push_robot(self, forward, left, turn):
        """Moves Wren at once, in its own frame, as if somebody had shoved it. Its wheels notice nothing."""
        with self._news:
            seen = self._robot
        self._until(lambda: self._robot is not None and self._robot is not seen, "the robot is silent")
        with self._news:
            p = self._robot
        yaw = _yaw(p.orientation)
        x = p.position.x + forward * math.cos(yaw) - left * math.sin(yaw)
        y = p.position.y + forward * math.sin(yaw) + left * math.cos(yaw)
        self.world.move(NAME, x, y, yaw + turn, p.position.z)
        self._until(lambda: math.hypot(self._robot.position.x - x, self._robot.position.y - y) < 0.1, "the robot did not move")

    def lidar(self, on):
        """False: nothing more arrives on /scan. True: it comes back. Stays that way when this program ends."""
        done, answer = self.world.node.request("/scan/enable", Boolean(data=bool(on)), Boolean, Boolean, 10000)
        if not (done and answer.data):
            raise RuntimeError("the LiDAR did not answer")

