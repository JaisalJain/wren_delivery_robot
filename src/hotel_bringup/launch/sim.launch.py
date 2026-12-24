"""The whole simulation: world, robot, navigation, perception and the delivery service.

    ros2 launch hotel_bringup sim.launch.py world:=plain gui:=false
    ros2 launch hotel_bringup sim.launch.py world:=hotel mode:=mapping
"""
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PythonExpression
from launch_ros.actions import Node, SetParameter


def include(package, name, condition=None, **arguments):
    path = Path(get_package_share_directory(package)) / "launch" / name
    return IncludeLaunchDescription(PythonLaunchDescriptionSource(str(path)),
                                    launch_arguments=arguments.items(), condition=condition)


def generate_launch_description():
    arg = LaunchConfiguration
    mapping = PythonExpression(["'", arg("mode"), "' == 'mapping'"])
    navigating = PythonExpression(["'", arg("mode"), "' == 'navigation'"])
    serving = PythonExpression(["'", arg("mode"), "' == 'navigation' and '", arg("delivery"), "' == 'true'"])
    view = Path(get_package_share_directory("hotel_bringup")) / "rviz" / "hotel.rviz"
    return LaunchDescription([
        DeclareLaunchArgument("world", default_value="hotel", choices=["plain", "hotel"],
                              description="the finished hotel, or the plain test world with the same dimensions"),
        DeclareLaunchArgument("world_file", default_value="", description="use this world file instead of the usual one"),
        DeclareLaunchArgument("start_pose", default_value="",
                              description="'x y yaw' in metres and degrees; empty starts the robot on its dock"),
        DeclareLaunchArgument("gui", default_value="true", choices=["true", "false"], description="open the Gazebo window"),
        DeclareLaunchArgument("people", default_value="false", choices=["true", "false"], description="guests walking about"),
        DeclareLaunchArgument("mode", default_value="navigation", choices=["mapping", "navigation"]),
        DeclareLaunchArgument("delivery", default_value="true", choices=["true", "false"],
                              description="run the delivery service and the web pages"),
        DeclareLaunchArgument("rviz", default_value="false", choices=["true", "false"]),
        SetParameter("use_sim_time", True),
        include("hotel_gazebo", "gazebo.launch.py", world=arg("world"), world_file=arg("world_file"),
                start_pose=arg("start_pose"), gui=arg("gui"), people=arg("people")),
        include("hotel_navigation", "mapping.launch.py", IfCondition(mapping), world=arg("world")),
        include("hotel_navigation", "navigation.launch.py", IfCondition(navigating), world=arg("world")),
        include("hotel_perception", "perception.launch.py", IfCondition(navigating)),
        include("hotel_delivery", "delivery.launch.py", IfCondition(serving)),
        Node(package="rviz2", executable="rviz2", arguments=["-d", str(view)], condition=IfCondition(arg("rviz")),
             output="log"),
    ])
