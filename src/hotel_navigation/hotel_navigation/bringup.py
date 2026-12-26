"""What mapping and navigation have in common: where the robot starts, odometry, and the chain that every speed command
passes through."""
import json
import math
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from hotel_layout import layout
from launch_ros.actions import Node

from .turning import circle

SHARE = Path(get_package_share_directory("hotel_navigation"))
SETTINGS = SHARE / "config"

# Distances of docs/SAFETY.md, in metres from the body in the direction of travel. The zones reach a little further,
# because the newest LiDAR turn is up to 0.1 s old and braking takes a moment.
SLOW, SLOW_SPEED = 1.2, 0.3
STOP = 0.35
REVERSE_SPEED = 0.15
TURN_SPEED = 0.6            # everywhere, so it also holds in front of a tag panel
SIDE = 0.03                 # beside the body


def start_pose(context):
    """x, y, yaw where the robot stands when the program starts: the dock, unless start_pose says otherwise."""
    text = context.launch_configurations.get("start_pose", "")
    if text:
        x, y, yaw = (float(v) for v in text.split())
        return x, y, math.radians(yaw)
    dock = layout()["dock"]["docked"]
    return dock["x"], dock["y"], dock["yaw"]


def zones(robot, strangers=True):
    """The collision monitor's zones around the body, from the robot's size. strangers: whether anybody tells what is not on the map; while
    there is no map yet, nobody can."""
    front, side, turning = robot["length"] / 2, robot["width"] / 2 + SIDE, robot["turning_radius"] + SIDE
    box = lambda x0, x1, y: json.dumps([[x1, y], [x1, -y], [x0, -y], [x0, y]])
    round_zone = lambda radius, corners: json.dumps([[round(radius * math.cos(a), 3), round(radius * math.sin(a), 3)]
                                                     for a in (math.tau * (k + 0.5) / corners for k in range(corners))])
    disc = round_zone(turning, 12)
    still = 1e-5                                    # any slower is turning on the spot; the smoother's first step is 8e-4
    ways = lambda ahead, rest: {
        "velocity_polygons": ["forward", "backward", "rest"], "holonomic": False,
        "forward": {"points": box(0.0, front + ahead, side), "linear_min": still, "linear_max": 5.0, "theta_min": -9.0, "theta_max": 9.0},
        "backward": {"points": box(-front - min(ahead, STOP + 0.03), 0.0, side), "linear_min": -5.0, "linear_max": -still, "theta_min": -9.0, "theta_max": 9.0},
        "rest": {"points": rest, "linear_min": -still, "linear_max": still, "theta_min": -9.0, "theta_max": 9.0}}
    common = {"type": "velocity_polygon", "min_points": 3, "visualize": True, "enabled": True}
    everything = lambda: ["scan", "points", "furniture"]            # a list of its own each time: ROS reads no YAML aliases
    # Every turn on the spot passes here, whoever asked for it. Its corners need a person's distance around the whole circle, but only from
    # what is not on the map. The first way is standing or turning; the next two a turn with hardly any drive in it; the last everything else.
    wide = round_zone(circle(robot) / math.cos(math.pi / 24), 24)
    turn = lambda points, v, w0, w1: {"points": points, "linear_min": -v, "linear_max": v, "theta_min": w0, "theta_max": w1}
    turning_zone = {"velocity_polygons": ["on_the_spot", "to_the_left", "to_the_right", "driving"], "holonomic": False,
                    "on_the_spot": turn(wide, still, -9.0, 9.0), "to_the_left": turn(wide, 0.02, 0.1, 9.0), "to_the_right": turn(wide, 0.02, -9.0, -0.1),
                    "driving": turn(round_zone(0.001, 4), 5.0, -9.0, 9.0)}
    return {"polygons": ["stop", "slow"] + ["turning"] * strangers,
            "observation_sources": everything() + ["strangers"] * strangers,
            "turning": {**common, "sources_names": ["strangers"], "action_type": "stop", "polygon_pub_topic": "zone_turning", **turning_zone},
            "stop": {**common, "sources_names": everything(), "action_type": "stop", "polygon_pub_topic": "zone_stop", **ways(STOP + 0.03, disc)},
            "slow": {**common, "sources_names": everything(), "action_type": "limit", "polygon_pub_topic": "zone_slow", "linear_limit": SLOW_SPEED,
                     "angular_limit": TURN_SPEED, **ways(SLOW + 0.25, disc)}}


def base(start, strangers=True):
    """Odometry, smoother and collision monitor. Nothing reaches the wheels except through these. strangers: as in zones()."""
    robot = layout()["robot"]
    x, y, yaw = start
    return [
        Node(package="hotel_navigation", executable="keepouts", name="keepouts", output="screen"),
        Node(package="hotel_navigation", executable="gyro_bias", name="gyro_bias", output="screen"),
        # The odometry frame starts on the floor plan's own axes, so a map made from here lies on the floor plan.
        Node(package="robot_localization", executable="ekf_node", name="ekf", output="screen",
             parameters=[str(SETTINGS / "ekf.yaml"), {"initial_state": [x, y, 0.0, 0.0, 0.0, yaw] + [0.0] * 9}],
             remappings=[("odometry/filtered", "/odom")]),
        Node(package="hotel_navigation", executable="velocity_smoother", name="velocity_smoother", output="screen",
             parameters=[{"max_forward": robot["max_speed"], "max_reverse": REVERSE_SPEED, "max_turn": TURN_SPEED}]),
        Node(package="nav2_collision_monitor", executable="collision_monitor", name="collision_monitor", output="screen",
             parameters=[str(SETTINGS / "collision_monitor.yaml"), zones(robot, strangers)]),
        Node(package="nav2_lifecycle_manager", executable="lifecycle_manager", name="lifecycle_manager_safety", output="screen",
             parameters=[{"autostart": True, "node_names": ["collision_monitor"]}]),
    ]
