"""Turns finished meshes into visuals for a Gazebo model.

A part is a dictionary, as in assets/world/world.json, whose README explains every key: mesh, colour, colour_map, normal_map,
roughness_map, roughness, metal, light_map, reflection, glow, glow_map, transparency. Paths start at the top of the repository. A part without any of
the colour keys keeps the materials inside its mesh file.
"""
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

from hotel_layout import ROOT

MAPS = (("colour_map", "albedo_map"), ("normal_map", "normal_map"), ("roughness_map", "roughness_map"), ("glow_map", "emissive_map"),
        ("reflection", "environment_map"))
MARK = "Meshes: "                # in a hotel's world file, followed by the manifest it was built from
LIGHT_BAND = "light_band"       # the visual that shows Wren's state


def address(path):
    """A file as Gazebo wants to have it. Spaces stay spaces: it does not read %20, and refuses the whole world."""
    return "file://" + escape(str(path))


def _uri(path):
    path = ROOT / path
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing")
    return address(path)


def _rgb(colour):
    return " ".join(f"{v:.4f}" for v in colour) + " 1"


def _material(part):
    if not any(k in part for k in ("colour", "colour_map", "glow", "glow_map", "light_map")):
        return ""
    colour = _rgb(part.get("colour", (1, 1, 1)))
    pbr = "".join(f"<{tag}>{_uri(part[key])}</{tag}>" for key, tag in MAPS if part.get(key))
    pbr += f"<roughness>{part.get('roughness', 0.6)}</roughness><metalness>{part.get('metal', 0)}</metalness>"
    if part.get("light_map"):
        pbr += f'<light_map uv_set="1">{_uri(part["light_map"])}</light_map>'
    glow = f"<emissive>{_rgb(part['glow'])}</emissive>" if part.get("glow") else ""
    return (f"<material><ambient>{colour}</ambient><diffuse>{colour}</diffuse><specular>0.3 0.3 0.3 1</specular>{glow}"
            f"<pbr><metal>{pbr}</metal></pbr></material>")


def plain_material(colour):
    """For simple things added to a running world. The finished hotel's light is baked into its walls and does not fall on them, so
    they glow faintly in their own colour."""
    glow = _rgb([0.3 * v for v in colour])
    return (f"<material><ambient>{_rgb(colour)}</ambient><diffuse>{_rgb(colour)}</diffuse><specular>0.15 0.15 0.15 1</specular>"
            f"<emissive>{glow}</emissive></material>")


def visual(name, part, at=(0, 0, 0), turn="0 0 0"):
    clear = f"<transparency>{part['transparency']}</transparency>" if part.get("transparency") else ""
    return (f'<visual name="{name}"><pose>{at[0]:.4f} {at[1]:.4f} {at[2]:.4f} {turn}</pose><cast_shadows>false</cast_shadows>{clear}'
            f'<geometry><mesh><uri>{_uri(part["mesh"])}</uri></mesh></geometry>{_material(part)}</visual>')


# Wren from assets/robot, for the plain world. There is nothing to reflect there, so brass is only partly metal.
BRASS = {"colour": (0.66, 0.52, 0.32), "metal": 0.6, "roughness": 0.4}
LIT = {"colour": (0.42, 0.36, 0.28), "glow": (0.42, 0.36, 0.28), "roughness": 0.6}


def plain_exterior(folder="assets/robot"):
    """Visuals of each link, each placed in the frame of its link's own origin on the drawing: Wren's middle on the floor for
    base_link, the axle for a wheel."""
    looks = {}
    for part in json.loads((ROOT / folder / "wren.json").read_text())["visuals"]:
        look = {"mesh": f"{folder}/{part['file']}", **(BRASS if "metal" in part["name"] else LIT if part["name"] == LIGHT_BAND else {})}
        wheel = part["name"].endswith("wheel")
        for i, at in enumerate(part["at"]):
            link = ("left_wheel" if at[1] > 0 else "right_wheel") if wheel else "base_link"
            name = LIGHT_BAND if part["name"] == LIGHT_BAND else Path(part["file"]).stem
            name += f"_{i + 1}" if len(part["at"]) > 1 and not wheel else ""
            looks.setdefault(link, []).append(visual(name, look, (0, 0, 0) if wheel else at))
    return looks


def exterior_for(world):
    """The exterior that belongs in this world file."""
    with open(world) as file:
        found = re.search(MARK + r"(.+?) -->", file.read(1000))         # its folders may have spaces in their names
    return hotel_exterior(found[1]) if found else plain_exterior()


def hotel_exterior(manifest):
    """The same from a hotel's world.json, where Wren carries the hotel's light. Without such parts, the plain one."""
    looks = {}
    for part in json.loads(Path(manifest).read_text())["visuals"]:
        if part["zone"] == "wren":
            name = LIGHT_BAND if part["name"].endswith(LIGHT_BAND) else part["name"]
            looks.setdefault(part.get("link", "base_link"), []).append(visual(name, part))
    return looks or plain_exterior()

