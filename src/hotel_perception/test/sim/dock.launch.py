"""The real robot in the plain world with its own odometry, speed smoother, collision monitor and docking server.
Only the position on the map and the drive to the staging position are stand-ins.

    ros2 launch dock.launch.py world_file:=PATH [start_pose:="x y yaw_degrees"]
"""
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from hotel_navigation.bringup import base, start_pose
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import SetParameter

HERE = Path(__file__).resolve().parent


def generate_launch_description():
    share = lambda package, name: PythonLaunchDescriptionSource(str(Path(get_package_share_directory(package)) / "launch" / name))
    stand_in = lambda name: ExecuteProcess(cmd=["python3", str(HERE / name), "--ros-args", "-p", "use_sim_time:=true"], output="screen")
    return LaunchDescription([
        DeclareLaunchArgument("world_file"),
        DeclareLaunchArgument("start_pose", default_value=""),
        SetParameter("use_sim_time", True),
        IncludeLaunchDescription(share("hotel_gazebo", "gazebo.launch.py"), launch_arguments={
            "world": "plain", "world_file": LaunchConfiguration("world_file"), "gui": "false",
            "start_pose": LaunchConfiguration("start_pose")}.items()),
        OpaqueFunction(function=lambda context: base(start_pose(context))),
        IncludeLaunchDescription(share("hotel_perception", "perception.launch.py")),
        stand_in("stand_in_position.py"),
        stand_in("stand_in_navigation.py"),
    ])
