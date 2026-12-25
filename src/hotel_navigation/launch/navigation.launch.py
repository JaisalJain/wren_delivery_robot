"""Localisation on the saved map, and Nav2."""
import json
import tempfile

import yaml
from hotel_layout import layout
from hotel_navigation.bringup import SETTINGS, SHARE, base, start_pose
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch_ros.actions import Node, SetParameter

# The circle the body needs to turn on the spot is free everywhere on a planned path. Nothing beyond it: beside a walking
# person every centimetre counts, and elsewhere the inflation layer keeps the path well away.
CLEARANCE = 0.0


def written(settings, name):
    """A temporary file. ROS reads no YAML aliases, so they are written out."""
    plain = yaml.SafeDumper
    plain.ignore_aliases = lambda *_: True
    with tempfile.NamedTemporaryFile("w", prefix=f"wren_{name}_", suffix=".yaml", delete=False) as f:
        yaml.dump(settings, f, Dumper=plain)
    return f.name


def map_for_amcl(path):
    """The same map, half a cell further on. AMCL takes a map's corner for the middle of its first cell, and would believe
    the robot to be that much too far south and west."""
    about = yaml.safe_load(path.read_text())
    half = about["resolution"] / 2
    about["origin"] = [about["origin"][0] + half, about["origin"][1] + half, 0.0]
    about["image"] = str((path.parent / about["image"]).resolve())
    return written(about, "amcl_map")


def nav2_settings():
    """config/navigation.yaml with the robot's outline from the floor plan."""
    settings = yaml.safe_load((SETTINGS / "navigation.yaml").read_text())
    robot = layout()["robot"]
    a, b = robot["length"] / 2, robot["width"] / 2
    settings["local_costmap"]["local_costmap"]["ros__parameters"]["footprint"] = json.dumps([[a, b], [a, -b], [-a, -b], [-a, b]])
    settings["global_costmap"]["global_costmap"]["ros__parameters"]["robot_radius"] = round(robot["turning_radius"] + CLEARANCE, 3)
    return written(settings, "nav2")


def start(context):
    get = context.launch_configurations.get
    x, y, yaw = start_pose(context)
    settings = nav2_settings()
    floor = SHARE / "maps" / f"{get('world')}.yaml"

    def nav(package, name, *more, **options):
        return Node(package=package, executable=name, name=name, output="screen", parameters=[settings, *more], **options)

    return base((x, y, yaw)) + [
        Node(package="nav2_map_server", executable="map_server", name="map_server", output="screen",
             parameters=[{"yaml_filename": str(floor)}]),
        Node(package="nav2_map_server", executable="map_server", name="map_server_amcl", output="screen",
             parameters=[{"yaml_filename": map_for_amcl(floor), "topic_name": "/amcl/map"}]),
        Node(package="nav2_amcl", executable="amcl", name="amcl", output="screen",
             parameters=[str(SETTINGS / "amcl.yaml"), {"initial_pose": {"x": x, "y": y, "z": 0.0, "yaw": yaw}, "map_topic": "/amcl/map"}]),
        Node(package="hotel_navigation", executable="localisation_watch", name="localisation_watch", output="screen"),
        Node(package="hotel_navigation", executable="people_ahead", name="people_ahead", output="screen"),
        nav("nav2_controller", "controller_server", remappings=[("cmd_vel", "/cmd_vel_nav")]),
        nav("nav2_planner", "planner_server"),
        nav("nav2_smoother", "smoother_server"),
        nav("nav2_behaviors", "behavior_server", remappings=[("cmd_vel", "/cmd_vel_nav")]),
        nav("nav2_bt_navigator", "bt_navigator", {"default_nav_to_pose_bt_xml": str(SHARE / "behavior_trees" / "navigate_to_pose.xml")}),
        Node(package="nav2_lifecycle_manager", executable="lifecycle_manager", name="lifecycle_manager_navigation", output="screen",
             parameters=[{"autostart": True, "bond_timeout": 10.0, "node_names": [
                 "map_server", "map_server_amcl", "amcl", "controller_server", "planner_server", "smoother_server", "behavior_server", "bt_navigator"]}]),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("world", default_value="plain", choices=["plain", "hotel"], description="which map to use"),
        SetParameter("use_sim_time", True),
        OpaqueFunction(function=start),
    ])
