"""The plain world's saved map as a place to drive about in, with people, and without Gazebo.

It casts the LiDAR's rays over the map, moves the robot as /cmd_vel says, and remembers how near its body came to anybody. The nodes
that decide whether it moves are the real ones, in the real order: smoother, collision monitor, people_ahead, localisation_watch.
"""
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["ROS_DOMAIN_ID"] = str(80 + os.getpid() % 20)
os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] = "LOCALHOST"

import numpy as np  # noqa: E402
import rclpy  # noqa: E402
import yaml  # noqa: E402
from ament_index_python.packages import get_package_prefix  # noqa: E402
from geometry_msgs.msg import PoseStamped, TransformStamped, Twist  # noqa: E402
from hotel_layout import layout  # noqa: E402
from hotel_navigation.bringup import SETTINGS, SHARE, zones  # noqa: E402
from hotel_navigation.clouds import cloud  # noqa: E402
from hotel_navigation.matching import Matcher  # noqa: E402
from nav_msgs.msg import OccupancyGrid  # noqa: E402
from PIL import Image  # noqa: E402
from rclpy.executors import SingleThreadedExecutor  # noqa: E402
from rclpy.node import Node  # noqa: E402
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data  # noqa: E402
from sensor_msgs.msg import LaserScan, PointCloud2  # noqa: E402
from std_msgs.msg import Empty  # noqa: E402
from tf2_msgs.msg import TFMessage  # noqa: E402

ROBOT = layout()["robot"]
RAYS = 720


def saved_map(name="plain"):
    about = yaml.safe_load((SHARE / "maps" / f"{name}.yaml").read_text())
    dark = 1 - np.flipud(np.asarray(Image.open(SHARE / "maps" / about["image"]), float)) / 255
    grid = np.full(dark.shape, -1, np.int8)
    grid[dark > about["occupied_thresh"]], grid[dark < about["free_thresh"]] = 100, 0
    return grid, about["resolution"], about["origin"][:2]


class Person:
    """A circle, or with a size a box along the axes. It walks to `to` and stays there."""

    def __init__(self, x, y, radius=0.25, size=None, to=None, speed=0.8):
        self.x, self.y, self.radius, self.size, self.to, self.speed = x, y, radius, size, to, speed

    def step(self, dt):
        if self.to:
            way = math.dist((self.x, self.y), self.to)
            go = min(self.speed * dt, way)
            if way > 1e-6:
                self.x, self.y = self.x + (self.to[0] - self.x) * go / way, self.y + (self.to[1] - self.y) * go / way

    def outside(self, x, y):
        """Distance from points to its surface."""
        if self.size:
            return np.hypot(np.maximum(abs(x - self.x) - self.size[0] / 2, 0), np.maximum(abs(y - self.y) - self.size[1] / 2, 0))
        return np.maximum(np.hypot(x - self.x, y - self.y) - self.radius, 0)


class Hotel(Node):
    def __init__(self):
        super().__init__("pretend_hotel")
        self.grid, self.cell, self.origin = saved_map()
        self.walls = Matcher(self.grid, self.cell, self.origin)
        self.pose, self.speed, self.people, self.lidar = [15.0, 0.0, 0.0], (0.0, 0.0), [], True
        self.asked, self.nearest, self.turned, self.cannot, self.log = None, math.inf, 0.0, 0, []
        self.noise = np.random.default_rng(5)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.maps = self.create_publisher(OccupancyGrid, "/map", latched)
        self.goals = self.create_publisher(PoseStamped, "/drive_goal", latched)
        self.tf = self.create_publisher(TFMessage, "/tf", 50)
        self.scan = self.create_publisher(LaserScan, "/scan", qos_profile_sensor_data)
        self.camera = self.create_publisher(PointCloud2, "/camera/points", qos_profile_sensor_data)
        self.wanted = self.create_publisher(Twist, "/cmd_vel_nav", 1)
        self.create_subscription(Twist, "/cmd_vel", self.on_speed, 10)
        self.create_subscription(Empty, "/cannot_turn", self.on_cannot, 10)
        m = OccupancyGrid()
        m.header.frame_id, m.info.resolution = "map", self.cell
        m.info.height, m.info.width = self.grid.shape
        m.info.origin.position.x, m.info.origin.position.y, m.info.origin.orientation.w = *map(float, self.origin), 1.0
        m.data = self.grid.ravel().tolist()
        self.maps.publish(m)
        self.last, self.ticks = time.monotonic(), 0
        self.create_timer(0.02, self.tick)

    def on_speed(self, m):
        self.speed = (m.linear.x, m.angular.z)

    def on_cannot(self, _):
        self.cannot += 1

    def gap(self):
        """From the robot's body to the nearest person or thing."""
        c, s = math.cos(self.pose[2]), math.sin(self.pose[2])
        a, b = np.meshgrid(np.linspace(-0.5, 0.5, 28) * ROBOT["length"], np.linspace(-0.5, 0.5, 22) * ROBOT["width"])
        x, y = self.pose[0] + a * c - b * s, self.pose[1] + a * s + b * c
        return min((float(p.outside(x, y).min()) for p in self.people), default=math.inf)

    def tick(self):
        now = time.monotonic()
        dt, self.last, self.ticks = now - self.last, now, self.ticks + 1
        for p in self.people:
            p.step(dt)
        v, w = self.speed
        self.pose = [self.pose[0] + v * dt * math.cos(self.pose[2]), self.pose[1] + v * dt * math.sin(self.pose[2]), self.pose[2] + w * dt]
        self.turned += abs(w) * dt
        gap = self.gap()
        if abs(v) > 0.02 or abs(w) > 0.1:                               # what the tests in Gazebo call moving
            self.nearest = min(self.nearest, gap)
        self.log.append((now, *self.pose, v, w, gap))
        stamp = self.get_clock().now().to_msg()
        out = []
        for parent, child, x, y, yaw in (("map", "odom", 0, 0, 0), ("odom", "base_footprint", *self.pose), ("base_footprint", "lidar_link", 0, 0, 0)):
            t = TransformStamped()
            t.header.stamp, t.header.frame_id, t.child_frame_id = stamp, parent, child
            t.transform.translation.x, t.transform.translation.y = float(x), float(y)
            t.transform.rotation.z, t.transform.rotation.w = math.sin(yaw / 2), math.cos(yaw / 2)
            out.append(t)
        self.tf.publish(TFMessage(transforms=out))
        if self.asked is not None:
            order = Twist()
            order.linear.x, order.angular.z = map(float, self.asked)
            self.wanted.publish(order)
        if self.ticks % 5 == 0:
            self.camera.publish(cloud([(5.0, 0.0, 0.0)], "base_footprint", stamp))
            if self.lidar:
                self.look(stamp)

    def look(self, stamp):
        way = self.pose[2] + np.arange(RAYS) * math.tau / RAYS - math.pi
        c, s, r = np.cos(way), np.sin(way), np.full(RAYS, 0.16)
        for _ in range(60):
            x, y = self.pose[0] + r * c, self.pose[1] + r * s
            free = self.walls._distance(x, y)
            for p in self.people:
                free = np.minimum(free, p.outside(x, y))
            r = np.minimum(r + np.where(free > 0.008, np.maximum(free * 0.98, 0.006), 0), 12.5)
        m = LaserScan(angle_min=-math.pi, angle_max=math.pi - math.tau / RAYS, angle_increment=math.tau / RAYS, scan_time=0.1, range_min=0.15, range_max=12.0)
        m.header.stamp, m.header.frame_id = stamp, "lidar_link"
        m.ranges = np.where(r < 12, r + self.noise.normal(0, 0.008, RAYS), np.inf).astype(np.float32).tolist()
        self.scan.publish(m)

    # ---- for the tests
    def place(self, x, y, yaw, *people, goal=None):
        """Stands the robot somewhere among these people, at rest and with a clean record. goal: where it is driving to."""
        self.asked = None
        self.wanted.publish(Twist())
        time.sleep(0.8)
        self.pose, self.people = [x, y, yaw], list(people)
        g = PoseStamped()
        g.pose.position.x, g.pose.position.y = map(float, goal or (1.6, -1.2))
        self.goals.publish(g)
        time.sleep(1.2)                                                 # everybody has seen it by then
        self.nearest, self.turned, self.cannot, self.log = math.inf, 0.0, 0, []

    def until(self, true, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if true():
                return True
            time.sleep(0.02)
        return False


class Running:
    """The pretend hotel and the real nodes. `with Running("people_ahead", ...) as hotel:`"""

    def __init__(self, *scripts):
        lib = Path(get_package_prefix("hotel_navigation")) / "lib" / "hotel_navigation"
        self.folder = tempfile.TemporaryDirectory()
        file = Path(self.folder.name) / "monitor.yaml"
        file.write_text(json.dumps({"collision_monitor": {"ros__parameters": zones(ROBOT)}}))           # YAML, without aliases
        nav2 = lambda package, name: str(Path(get_package_prefix(package)) / "lib" / package / name)
        self.commands = [[str(lib / "velocity_smoother")], *([sys.executable, str(lib / s)] for s in scripts),
                         [nav2("nav2_collision_monitor", "collision_monitor"), "--ros-args", "--params-file",
                          str(SETTINGS / "collision_monitor.yaml"), "--params-file", str(file)],
                         [nav2("nav2_lifecycle_manager", "lifecycle_manager"), "--ros-args", "-p", "autostart:=true", "-p", "node_names:=[collision_monitor]"]]

    def __enter__(self):
        rclpy.init()
        self.hotel, self.executor = Hotel(), SingleThreadedExecutor()
        self.executor.add_node(self.hotel)
        self.thread = threading.Thread(target=self.executor.spin, daemon=True)
        self.thread.start()
        self.hotel.running = self.running = []
        self.words = open(Path(self.folder.name) / "nodes.txt", "w+")
        self.running += [subprocess.Popen(c, stdout=self.words, stderr=subprocess.STDOUT) for c in self.commands]
        self.hotel.asked = (0.0, 0.3)
        if not self.hotel.until(lambda: self.hotel.turned > 0.3, 40):
            self.words.seek(0)
            said = self.words.read()[-4000:]
            self.__exit__()
            raise RuntimeError(f"the nodes do not pass any speed on. They said:\n{said}")
        return self.hotel

    def __exit__(self, *_):
        for p in self.running:
            p.send_signal(signal.SIGINT)
        for p in self.running:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
        self.executor.shutdown()
        self.thread.join(3)
        rclpy.shutdown()
        self.folder.cleanup()
