"""The test world with the stand-in robot, plus the real tag detector, room check and docking server.

    ros2 launch bench.launch.py world_file:=PATH
"""
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node, SetParameter

HERE = Path(__file__).resolve().parent


def generate_launch_description():
    share = lambda package, name: str(Path(get_package_share_directory(package)) / "launch" / name)
    gazebo = Path(get_package_share_directory("hotel_gazebo")) / "config"
    return LaunchDescription([
        DeclareLaunchArgument("world_file"),
        SetParameter("use_sim_time", True),
        IncludeLaunchDescription(PythonLaunchDescriptionSource(share("ros_gz_sim", "gz_sim.launch.py")), launch_arguments={
            "gz_args": ["-r -s --headless-rendering ", LaunchConfiguration("world_file")], "on_exit_shutdown": "true"}.items()),
        Node(package="hotel_gazebo", executable="bridge", name="bench_bridge", output="screen",
             parameters=[{"config_file": str(HERE / "bench_bridge.yaml")}]),
        # The real robot's camera bridge. It runs on its own, so a test can stop the pictures and nothing else.
        Node(package="hotel_gazebo", executable="bridge", name="camera_bridge", output="screen",
             parameters=[{"config_file": str(gazebo / "bridge_camera.yaml")}],
             additional_env={"FASTRTPS_DEFAULT_PROFILES_FILE": str(gazebo / "large_messages.xml"),
                             "FASTDDS_DEFAULT_PROFILES_FILE": str(gazebo / "large_messages.xml")}),
        IncludeLaunchDescription(PythonLaunchDescriptionSource(share("hotel_perception", "perception.launch.py"))),
    ])
