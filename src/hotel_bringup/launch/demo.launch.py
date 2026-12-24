"""The demonstration: the finished hotel with everything on.

    ros2 launch hotel_bringup demo.launch.py
    ros2 launch hotel_bringup demo.launch.py rviz:=true
"""
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def generate_launch_description():
    sim = Path(get_package_share_directory("hotel_bringup")) / "launch" / "sim.launch.py"
    passed = {name: LaunchConfiguration(name) for name in ("gui", "people", "rviz")}
    return LaunchDescription([
        DeclareLaunchArgument("gui", default_value="true", description="open the Gazebo window"),
        DeclareLaunchArgument("people", default_value="false", description="guests walking about"),
        DeclareLaunchArgument("rviz", default_value="false", description="also open RViz"),
        IncludeLaunchDescription(PythonLaunchDescriptionSource(str(sim)),
                                 launch_arguments={"world": "hotel", "mode": "navigation", **passed}.items()),
    ])
