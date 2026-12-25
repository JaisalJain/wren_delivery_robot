"""Finishes of the sconce. Brass and linen are the hotel's shared materials, linked; only what glows is defined here."""
import sys

import bpy
import numpy as np

from shapes import ROOT

sys.path.insert(0, str(ROOT / "blender/props/materials_hard"))
sys.path.append(str(ROOT / "blender/world"))
import hotel_materials as hm  # noqa: E402
import lights  # noqa: E402       the hotel's own table of lamps
from finishes import warm  # noqa: E402       and the colour its camera gives to 2700 K

FABRICS = ROOT / "assets/props/materials_fabric/materials_fabric.blend"
TEX = ROOT / "assets/props/sconce/textures"
KELVIN, WATTS, LAMP_RADIUS = 2700, lights.LUMENS["sconce"] * lights.PER_LUMEN, 0.015
PAPER = (.46, .36, .22)   # the lining from inside: matt antique gold, so that a look up into the shade is warm, not white
LINING_THROUGH = 0.13     # the part of the light that the paper lets through; the rest leaves by the top and bottom
BULB_PER_WATT = 36.0      # brightness of a frosted candle bulb of this size for each watt it gives off


def brass(live):
    """The real-time shape has its bevels in a second slot, the brighter worn edge; the fine one finds its own worn edges."""
    return [hm.load(n)[n] for n in (("brass_aged", "brass_edge") if live else ("brass_aged",))]


def linen():
    name = "fabric_lampshade_linen"
    if name not in bpy.data.materials:
        with bpy.data.libraries.load(str(FABRICS), link=True, relative=bool(bpy.data.filepath)) as (_, dst):
            dst.materials = [name]
    return bpy.data.materials[name]


def quiet_cut(width, height):
    """Where to cut the cloth: a shade maker avoids the piece with the longest thick threads running up it. In pictures."""
    im = bpy.data.images.load(str(FABRICS.parent / "textures/shade_through.jpg"))
    w, h = im.size
    a = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(a)
    bpy.data.images.remove(im)
    a = a.reshape(h, w, 4)[::4, :, 0]
    a = np.concatenate([a, a[:, :]], 1)
    a = np.concatenate([a, a], 0)
    side = sum(np.roll(a, k, 1) for k in (-12, -9, 9, 12)) / 4
    c = np.cumsum(np.clip(side - a, 0, None), 0)
    rows, cols = int(height * h / 4), int(width * w)
    best = (1e9, 0, 0)
    for v in range(0, h // 4, 8):
        line = (c[v + rows] - c[v]) / rows                         # how dark each upright line is over the shade's height
        bad = np.concatenate([[0], np.cumsum(line ** 3)])
        for q in range(0, w, 16):
            best = min(best, (float(bad[q + cols] - bad[q]), q / w, v * 4 / h))
    return best[1:]


def _new(name):
    m = bpy.data.materials.get(name)
    if m:
        bpy.data.materials.remove(m)
    m = bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    m.node_tree.nodes.clear()
    return m, m.node_tree, m.node_tree.nodes.new("ShaderNodeOutputMaterial")


def _sheet(name, colour, through, tint):
    """A thin sheet: part of the light bounces off, `through` of it passes and spreads out."""
    m, t, out = _new(name)
    d, tr, mix = (t.nodes.new("ShaderNode" + k) for k in ("BsdfDiffuse", "BsdfTranslucent", "MixShader"))
    d.inputs[0].default_value, tr.inputs[0].default_value = (*colour, 1), (*tint, 1)
    mix.inputs[0].default_value = through
    for a, b in ((d.outputs[0], mix.inputs[1]), (tr.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
        t.links.new(a, b)
    return m


def lining():
    """Parchment paper behind the linen. It hides the bulb, keeps the shade stiff and turns the light golden."""
    return _sheet("shade_lining", PAPER, LINING_THROUGH, (.90, .92, .80))


def bulb_fine():
    """Seen directly or in the brass it is a glowing opal bulb. For all other rays it is not there: the lamp object
    inside it gives the light, which keeps renders clean and counts the light once."""
    m, t, out = _new("glow_bulb_opal")
    em, clear, mix, path = (t.nodes.new("ShaderNode" + k) for k in ("Emission", "BsdfTransparent", "MixShader", "LightPath"))
    em.inputs["Color"].default_value = (*warm(KELVIN), 1)
    em.inputs["Strength"].default_value = WATTS * BULB_PER_WATT
    either = t.nodes.new("ShaderNodeMath")
    either.operation = "MAXIMUM"
    for a, b in ((path.outputs["Is Camera Ray"], either.inputs[0]), (path.outputs["Is Glossy Ray"], either.inputs[1]),
                 (either.outputs[0], mix.inputs[0]), (clear.outputs[0], mix.inputs[1]), (em.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
        t.links.new(a, b)
    for i, n in enumerate((em, clear, path, either, mix, out)):
        n.location = (i * 180 - 700, (i % 2) * 160)
    return m


def bulb_live():
    m, t, out = _new("glow_bulb_live")
    p = t.nodes.new("ShaderNodeBsdfPrincipled")
    p.inputs["Base Color"].default_value = (.5, .45, .38, 1)
    p.inputs["Roughness"].default_value = .4
    p.inputs["Emission Color"].default_value = (1.0, .87, .64, 1)
    p.inputs["Emission Strength"].default_value = 1.0
    t.links.new(p.outputs[0], out.inputs[0])
    return m


def shade_live():
    """Pictures only: the cloth, and how it glows. export.py makes the pictures; they may not exist yet."""
    m, t, out = _new("glow_shade_live")
    p = t.nodes.new("ShaderNodeBsdfPrincipled")
    p.inputs["Specular IOR Level"].default_value = .3
    p.inputs["Emission Strength"].default_value = 1.0
    t.links.new(p.outputs[0], out.inputs[0])

    def picture(kind):
        n = t.nodes.new("ShaderNodeTexImage")
        n.image = bpy.data.images.new(f"sconce_shade_{kind}", 8, 8)
        n.image.source, n.image.filepath = "FILE", bpy.path.relpath(str(TEX / f"shade_{kind}.jpg"))
        n.image.colorspace_settings.name = "sRGB" if kind in ("albedo", "glow") else "Non-Color"
        return n.outputs[0]
    nm, sep = t.nodes.new("ShaderNodeNormalMap"), t.nodes.new("ShaderNodeSeparateColor")
    for a, b in ((picture("albedo"), p.inputs["Base Color"]), (picture("normal"), nm.inputs["Color"]), (nm.outputs[0], p.inputs["Normal"]),
                 (picture("roughness"), sep.inputs[0]), (sep.outputs[1], p.inputs["Roughness"]), (picture("glow"), p.inputs["Emission Color"])):
        t.links.new(a, b)
    return m
