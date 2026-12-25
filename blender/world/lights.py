"""Lamps of the hotel. All are given in lumens, so their balance can be compared with real fittings."""
import math

import bpy
from mathutils import Matrix, Vector

from design import PLAN
from finishes import warm

PER_LUMEN = 1 / 177.0       # watts of Blender light that look like one lumen of white
LUMENS = {"beam": 640, "picture_spot": 210, "door": 190, "sconce": 290, "tag": 55, "table_lamp": 300, "niche": 110, "window": 90, "bedroom": 1000}
COVE_LM_PER_M = 48
# Spots over pictures: brightest on the picture, not on the plaster above it (measured). over: how far the light reaches above the frame
PICTURE = {"from_wall": .50, "over": .10, "narrow": {"angle": 36, "share": 1}, "wide": {"angle": 46, "share": 1.5}}
CAMERA_WHITE, CAMERA_TINT = 2680, -20        # the camera is set so that ivory plaster in this light looks ivory (measured); kelvin


def _add(coll, name, kind, matrix, kelvin=2700):
    d = bpy.data.lights.new(name, kind)
    d.color = warm(kelvin)
    ob = bpy.data.objects.new(name, d)
    ob.matrix_world = matrix
    coll.objects.link(ob)
    return ob, d


def bulb(coll, name, at, lumens, radius=.022, kelvin=2700):
    ob, d = _add(coll, name, "POINT", Matrix.Translation(at), kelvin)
    d.energy, d.shadow_soft_size = lumens * PER_LUMEN, radius
    return ob


def spot(coll, name, at, target, lumens, angle, soft=.7, radius=.024, kelvin=2700):
    """angle: full width of the beam in degrees. The lumens are what leaves the lamp inside that beam."""
    at = Vector(at)
    turn = (Vector(target) - at).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    ob, d = _add(coll, name, "SPOT", Matrix.Translation(at) @ turn, kelvin)
    half = math.radians(angle) / 2
    solid = 2 * math.pi * (1 - math.cos(half))
    d.energy = lumens * PER_LUMEN * 4 * math.pi / solid / (1 - .45 * soft)
    d.spot_size, d.spot_blend, d.shadow_soft_size = 2 * half, soft, radius
    return ob


def strip(coll, name, matrix, width, depth, lumens, kelvin=2700, spread=150):
    """A small glowing bar, facing its own -Z."""
    ob, d = _add(coll, name, "AREA", matrix, kelvin)
    d.shape, d.size, d.size_y, d.energy = "RECTANGLE", width, depth, lumens * PER_LUMEN
    d.spread = math.radians(spread)
    return ob


def window(coll, name, matrix, width, height):
    """What is left of the daylight outside one window. Shines along its own -Z; the camera does not see it."""
    ob, d = _add(coll, name, "AREA", matrix, 9000)
    d.shape, d.size, d.size_y, d.energy = "RECTANGLE", width, height, LUMENS["window"] * PER_LUMEN
    ob.visible_camera = ob.visible_glossy = False
    return ob


def bedroom(coll, name, x, y, z):
    """The lamps of a bedroom that nobody can see from its door. Without them the open doors show black rooms."""
    ob = strip(coll, name, Matrix.Translation((x, y, z)), 1.4, 1.4, LUMENS["bedroom"])
    ob.visible_camera = ob.visible_glossy = False
    return ob


def cove_strength(width):
    """Emission strength of the hidden LED strip."""
    return COVE_LM_PER_M / width / math.pi * PER_LUMEN
