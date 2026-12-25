"""The simulated world and the robot in it, with everything the robot's hardware would provide.

    ros2 launch hotel_gazebo gazebo.launch.py world:=plain
    ros2 launch hotel_gazebo gazebo.launch.py world:=plain start_pose:="1.7 0 0"    # x, y, yaw in degrees
"""
import math
import os
from pathlib import Path

from ament_index_python.packages import get_package_prefix, get_package_share_directory
from hotel_description import NAME, sdf, urdf
from hotel_description.looks import exterior_for
from hotel_layout import ROOT, layout
from launch import LaunchDescription
from launch.actions import AppendEnvironmentVariable, DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node, SetParameter


def start(context):
    get = lambda name: LaunchConfiguration(name).perform(context)
    here = Path(get_package_share_directory("hotel_gazebo"))
    world = get("world_file") or str(ROOT / "generated" / f"{get('world')}_world.sdf")
    if not Path(world).exists():
        make = {"plain": "python3 tools/plain_world.py", "hotel": f"ros2 run hotel_gazebo hotel_world {world}"}
        raise RuntimeError(f"{world} does not exist. " + ("Check world_file." if get("world_file") else f"Make it with: {make[get('world')]}"))
    if get("start_pose"):
        x, y, yaw = (float(v) for v in get("start_pose").split())
        yaw = math.radians(yaw)
    else:
        dock = layout()["dock"]["docked"]
        x, y, yaw = dock["x"], dock["y"], dock["yaw"]
    window = "" if get("gui") == "true" else "-s --headless-rendering "
    gz = os.path.join(get_package_share_directory("ros_gz_sim"), "launch", "gz_sim.launch.py")
    bridge = lambda name, config, **more: Node(
        package="hotel_gazebo", executable="bridge", name=name, output="screen",
        parameters=[{"config_file": str(here / "config" / config)}], **more)
    return [
        IncludeLaunchDescription(PythonLaunchDescriptionSource(gz),
                                 launch_arguments={"gz_args": f"-r {window}{world}", "on_exit_shutdown": "true"}.items()),
        Node(package="robot_state_publisher", executable="robot_state_publisher", output="screen",
             parameters=[{"robot_description": urdf()}]),
        Node(package="ros_gz_sim", executable="create", output="screen",
             arguments=["-name", NAME, "-string", sdf(exterior_for(world)), "-x", str(x), "-y", str(y), "-z", "0", "-Y", str(yaw)]),
        Node(package="hotel_gazebo", executable="base_driver", output="screen", parameters=[{"model": NAME}]),
        Node(package="hotel_gazebo", executable="battery", output="screen"),
        Node(package="hotel_gazebo", executable="display", output="screen"),
        bridge("bridge", "bridge.yaml"),
        bridge("bridge_camera", "bridge_camera.yaml",
               additional_env={"FASTRTPS_DEFAULT_PROFILES_FILE": str(here / "config" / "large_messages.xml"),
                               "FASTDDS_DEFAULT_PROFILES_FILE": str(here / "config" / "large_messages.xml")}),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("world", default_value="plain", choices=["plain", "hotel"]),
        DeclareLaunchArgument("world_file", default_value=""),
        DeclareLaunchArgument("gui", default_value="false"),
        DeclareLaunchArgument("people", default_value="false"),
        DeclareLaunchArgument("start_pose", default_value="",
                              description="'x y yaw' in metres and degrees, instead of the dock"),
        AppendEnvironmentVariable("GZ_SIM_RESOURCE_PATH", str(ROOT / "assets")),
        AppendEnvironmentVariable("GZ_SIM_SYSTEM_PLUGIN_PATH",
                                  str(Path(get_package_prefix("hotel_gazebo")) / "lib" / "hotel_gazebo" / "plugins")),
        SetParameter("use_sim_time", True),
        OpaqueFunction(function=start),
    ])
