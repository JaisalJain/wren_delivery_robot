"""RViz with the hotel's view: map, robot, LiDAR, costmap, planned path and camera.

    ros2 launch hotel_bringup rviz.launch.py        beside a simulation that is already running
"""
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    view = Path(get_package_share_directory("hotel_bringup")) / "rviz" / "hotel.rviz"
    return LaunchDescription([
        Node(package="rviz2", executable="rviz2", arguments=["-d", str(view)], output="log",
             parameters=[{"use_sim_time": True}]),
    ])
