"""Localisation on the saved map, and Nav2."""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument

def generate_launch_description():
    return LaunchDescription([DeclareLaunchArgument("world", default_value="plain")])
