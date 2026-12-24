"""Builds a map with SLAM Toolbox."""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument

def generate_launch_description():
    return LaunchDescription([DeclareLaunchArgument("world", default_value="plain")])
