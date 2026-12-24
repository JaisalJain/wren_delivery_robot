"""The delivery service with a pretend robot, for working on the web pages and for tests.

    ros2 launch hotel_delivery fake_robot.launch.py
    ros2 launch hotel_delivery fake_robot.launch.py speed:=10 way_out:=blocked docking:=fail:2

Every switch except speed and start can also be changed while it runs: ros2 param set /fake_robot tag wrong:3
"""
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

ONLY_N = "; add :N for only the next N times"
SWITCHES = {
    "tag": "normal, wrong, none, lie, reject or hang" + ONLY_N,
    "way_out": "normal, blocked, lie, reject or hang" + ONLY_N,
    "way_home": "normal, blocked, lie, reject or hang" + ONLY_N,
    "docking": "normal, fail, lie, reject or hang" + ONLY_N,
    "undocking": "normal, fail, lie, reject or hang" + ONLY_N,
    "relocalising": "normal, fail or hang" + ONLY_N,
    "start": "dock, or a room number to start in front of that door"}


def generate_launch_description():
    delivery = Path(get_package_share_directory("hotel_delivery")) / "launch" / "delivery.launch.py"
    parameters = {name: ParameterValue(LaunchConfiguration(name), value_type=str) for name in SWITCHES}
    parameters["speed"] = ParameterValue(LaunchConfiguration("speed"), value_type=float)
    return LaunchDescription([
        DeclareLaunchArgument("speed", default_value="1.0", description="times faster than real time"),
        *[DeclareLaunchArgument(name, default_value="dock" if name == "start" else "normal", description=text)
          for name, text in SWITCHES.items()],
        Node(package="hotel_delivery", executable="fake_robot", output="screen",
             parameters=[{**parameters, "use_sim_time": False}]),
        IncludeLaunchDescription(PythonLaunchDescriptionSource(str(delivery))),
    ])
