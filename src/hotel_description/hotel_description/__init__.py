"""Wren's model, ready to use.

    from hotel_description import urdf, sdf
    urdf()     # frames and simple shapes, for robot_state_publisher and RViz
    sdf()      # physics, sensors and the finished exterior, for Gazebo
"""
from pathlib import Path
from xml.dom.minidom import parseString

import xacro
from ament_index_python.packages import get_package_share_directory
from hotel_layout import ROOT

from .looks import plain_exterior

NAME = "wren"


def _expand(name, **options):
    path = Path(get_package_share_directory("hotel_description")) / "urdf" / name
    mappings = {"layout": str(ROOT / "config" / "hotel_layout.yaml"), **options}
    return xacro.process_file(str(path), mappings=mappings)


def urdf():
    return _expand("wren.urdf.xacro").toxml()


def sdf(exterior=None):
    """exterior: the visuals of each link, from looks.py. The usual one if left out; {} gives a robot that cannot be seen."""
    model = _expand("wren.sdf.xacro")
    looks = plain_exterior() if exterior is None else exterior
    for link in model.getElementsByTagName("link"):
        on_floor = link.getAttribute("name") == "base_link"         # its parts are drawn from the floor, not from the axle
        for text in looks.get(link.getAttribute("name"), []):
            visual = parseString(text).documentElement
            if on_floor:
                visual.getElementsByTagName("pose")[0].setAttribute("relative_to", "__model__")
            link.appendChild(model.importNode(visual, True))
    return model.toxml()
