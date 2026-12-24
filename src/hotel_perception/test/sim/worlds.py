#!/usr/bin/env python3
"""Builds the plain test world with extras for testing the camera work: a stand-in robot, other lighting, things that
hide a tag, and tags on the wrong doors.

    python3 worlds.py OUTPUT.sdf [--light normal|dim|dark|glare] [--swap-all] [--swap 103 105] [--no-robot]

The stand-in robot is only the real robot's camera, and glides exactly as /cmd_vel says. It lets the tags and the dock be tested
without the real robot model.
"""
import argparse
import copy
import math
import sys
from pathlib import Path
from xml.etree import ElementTree

from hotel_description import NAME, sdf
from hotel_layout import ROOT, config, layout

sys.path.insert(0, str(ROOT / "tools"))
import plain_world  # noqa: E402

PARKED = (-20.0, 0.0, 0.5)       # where covers wait, far outside the hotel

# Things put in front of a tag. Sizes are fractions of the black square. Each part: sideways and upward position,
# width, height, colour, alpha, glow.
COVERS = {
    "card":     [(0, 0, 2.4, 2.4, "0.5 0.4 0.3", 1, 0)],                # hides the whole panel
    "half":     [(0.6, 0, 1.2, 2.4, "0.5 0.4 0.3", 1, 0)],              # hides one half
    "corner":   [(-0.42, 0.42, 0.35, 0.35, "0.5 0.4 0.3", 1, 0)],       # hides one corner
    "ribbon":   [(0.05, 0, 0.16, 2.4, "0.3 0.05 0.05", 1, 0)],          # a narrow band down the middle
    "margin":   [(0.62, 0, 0.22, 2.4, "0.02 0.02 0.02", 1, 0)],         # black, touching the black square's edge
    "veil_60":  [(0, 0, 2.4, 2.4, "1 1 1", 0.60, 0)],                   # a haze that washes out the contrast
    "veil_85":  [(0, 0, 2.4, 2.4, "1 1 1", 0.85, 0)],
    "hot_spot": [(0.15, 0.1, 0.45, 0.45, "1 1 1", 1, 1)],               # a patch burnt out to white
    "streak":   [(0.0, 0.12, 2.4, 0.10, "1 1 1", 1, 1)],                # a thin bright line across
}


def cover(name):
    size = layout()["tag_size"]
    parts = []
    for i, (y, z, w, h, rgb, alpha, glow) in enumerate(COVERS[name]):
        light = f"<emissive>{rgb} 1</emissive>" if glow else ""
        parts.append(f'<visual name="v{i}"><pose>0 {y * size:.4f} {z * size:.4f} 0 0 0</pose><transparency>{1 - alpha:.2f}</transparency>'
                     f'<geometry><box><size>0.001 {w * size:.4f} {h * size:.4f}</size></box></geometry>'
                     f'<material><ambient>{rgb} {alpha}</ambient><diffuse>{rgb} {alpha}</diffuse><specular>0 0 0 1</specular>{light}</material></visual>')
    x, y, z = PARKED
    return f'<model name="cover_{name}"><static>true</static><pose>{x} {y} {z} 0 0 0</pose><link name="l">{"".join(parts)}</link></model>'


def camera():
    """The real robot's camera, taken from its model, so its rate, lens and noise are always the same."""
    sensor = next(e for e in ElementTree.fromstring(sdf()).iter("sensor") if e.get("name") == "camera")
    sensor.find("pose").attrib.pop("relative_to", None)
    return ElementTree.tostring(sensor, encoding="unicode")


def robot(pose):
    return f'''<model name="{NAME}"><pose>{pose["x"]} {pose["y"]} 0 0 0 {pose["yaw"]}</pose><link name="base_footprint"><gravity>false</gravity>
<inertial><mass>20</mass><inertia><ixx>1</ixx><iyy>1</iyy><izz>1</izz></inertia></inertial>{camera()}</link>
<plugin filename="gz-sim-velocity-control-system" name="gz::sim::systems::VelocityControl"><topic>/cmd_vel</topic></plugin>
<plugin filename="gz-sim-pose-publisher-system" name="gz::sim::systems::PosePublisher"><publish_link_pose>false</publish_link_pose>
<publish_model_pose>true</publish_model_pose><use_pose_vector_msg>false</use_pose_vector_msg><update_frequency>50</update_frequency></plugin></model>'''


def lamps():
    """A lamp right beside every tag, far too bright, so the light falls off steeply across it."""
    plan, out = layout(), []
    for name, tag in [*((n, r["tag"]) for n, r in plan["rooms"].items()), ("dock", plan["dock"]["tag"])]:
        c, s = math.cos(tag["facing"]), math.sin(tag["facing"])
        x, y = tag["x"] + 0.18 * c - 0.22 * s, tag["y"] + 0.18 * s + 0.22 * c
        out.append(f'<light type="point" name="lamp_{name}"><pose>{x:.3f} {y:.3f} {tag["z"] + 0.15:.3f} 0 0 0</pose><diffuse>1 0.95 0.85 1</diffuse>'
                   '<specular>1 1 1 1</specular><intensity>3</intensity><attenuation><range>2</range><constant>0.2</constant><linear>0.5</linear>'
                   '<quadratic>4</quadratic></attenuation><cast_shadows>false</cast_shadows></light>')
    return "".join(out)


LIGHTS = {"normal": ("0.7 0.7 0.7", "0.6 0.6 0.6"), "dim": ("0.10 0.09 0.08", "0.05 0.05 0.05"),
          "dark": ("0.03 0.03 0.03", "0.01 0.01 0.01"), "glare": ("0.8 0.8 0.8", "0.8 0.8 0.8")}


def swapped_everywhere(cfg):
    """Every door gets the next room's tag."""
    cfg = copy.deepcopy(cfg)
    ids = [r["tag_id"] for r in cfg["rooms"]]
    for r, tag_id in zip(cfg["rooms"], ids[1:] + ids[:1]):
        r["tag_id"] = tag_id
    return cfg


def build(light="normal", swap=None, swap_all=False, with_robot=True):
    cfg = swapped_everywhere(config()) if swap_all else config()
    world = plain_world.build(cfg, swap)
    for old, new in zip(LIGHTS["normal"], LIGHTS[light]):
        changed = world.replace(f"<ambient>{old} 1</ambient><background>", f"<ambient>{new} 1</ambient><background>")
        changed = changed.replace(f"</pose><diffuse>{old} 1</diffuse><specular>0.1", f"</pose><diffuse>{new} 1</diffuse><specular>0.1")
        if light != "normal" and changed == world:
            raise RuntimeError("tools/plain_world.py has changed: its lighting was not found")
        world = changed
    extras = "".join(cover(name) for name in COVERS)
    extras += robot(layout()["dock"]["docked"]) if with_robot else ""
    extras += lamps() if light == "glare" else ""
    return world.replace("</world></sdf>", extras + "\n</world></sdf>")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("output")
    ap.add_argument("--light", default="normal", choices=list(LIGHTS))
    ap.add_argument("--swap", nargs=2, type=int, metavar=("ROOM", "ROOM"))
    ap.add_argument("--swap-all", action="store_true")
    ap.add_argument("--no-robot", action="store_true")
    a = ap.parse_args()
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(a.light, a.swap, a.swap_all, not a.no_robot))
    print("wrote", out)
