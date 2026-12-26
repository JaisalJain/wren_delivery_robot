"""Builds a map with SLAM Toolbox. `ros2 run hotel_navigation make_map` drives the route and saves the result."""
from hotel_navigation.bringup import SETTINGS, base, start_pose
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch_ros.actions import Node, SetParameter


def start(context):
    return base(start_pose(context), strangers=False) + [
        Node(package="slam_toolbox", executable="sync_slam_toolbox_node", name="slam_toolbox", namespace="", output="screen",
             parameters=[str(SETTINGS / "slam.yaml")]),
        Node(package="nav2_lifecycle_manager", executable="lifecycle_manager", name="lifecycle_manager_mapping", output="screen",
             parameters=[{"autostart": True, "node_names": ["slam_toolbox"], "bond_timeout": 0.0}]),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("world", default_value="plain", choices=["plain", "hotel"]),
        SetParameter("use_sim_time", True),
        OpaqueFunction(function=start),
    ])
