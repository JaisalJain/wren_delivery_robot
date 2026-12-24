"""The simulated world and the robot in it."""
import os
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from hotel_layout import ROOT
from launch import LaunchDescription
from launch.actions import AppendEnvironmentVariable, DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def start(context):
    get = lambda name: LaunchConfiguration(name).perform(context)
    world = get("world_file") or str(ROOT / "generated" / f"{get('world')}_world.sdf")
    if not Path(world).exists():
        raise RuntimeError(f"{world} does not exist. For the plain world run: python3 tools/plain_world.py")
    window = "" if get("gui") == "true" else "-s --headless-rendering "
    gz = os.path.join(get_package_share_directory("ros_gz_sim"), "launch", "gz_sim.launch.py")
    return [
        IncludeLaunchDescription(PythonLaunchDescriptionSource(gz),
                                 launch_arguments={"gz_args": f"-r {window}{world}", "on_exit_shutdown": "true"}.items()),
        Node(package="ros_gz_bridge", executable="parameter_bridge", output="screen",
             arguments=["/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock"]),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("world", default_value="plain"),
        DeclareLaunchArgument("world_file", default_value=""),
        DeclareLaunchArgument("gui", default_value="false"),
        DeclareLaunchArgument("people", default_value="false"),
        AppendEnvironmentVariable("GZ_SIM_RESOURCE_PATH", str(ROOT / "assets")),
        OpaqueFunction(function=start),
    ])
