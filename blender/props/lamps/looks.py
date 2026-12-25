"""Finishes of the lamps. Brass, travertine and linen are the hotel's shared materials, linked; only what glows and the cable are made here."""
import sys

import bpy
import numpy as np

import shapes as sh

ROOT = sh.kit.ROOT
sys.path.append(str(ROOT / "blender/world"))
import lights  # noqa: E402       the hotel's own table of lamps
from finishes import warm  # noqa: E402

FABRICS = ROOT / "assets/props/materials_fabric/materials_fabric.blend"
TEX = ROOT / "assets/props/lamps/textures"
KELVIN, LAMP_RADIUS = 2700, .03
PAPER = (.46, .36, .22)         # the lining from inside: matt antique gold, so that a look into the shade is warm, not white
BULB_PER_WATT = 22.0            # brightness of a frosted bulb of this size for each watt it gives off


def linen():
    name = "fabric_lampshade_linen"
    if name not in bpy.data.materials:
        with bpy.data.libraries.load(str(FABRICS), link=True, relative=bool(bpy.data.filepath)) as (_, dst):
            dst.materials = [name]
    return bpy.data.materials[name]


def quiet_cut(height):
    """Where to cut the cloth: a shade maker avoids the piece with the longest thick threads running up it. In pictures."""
    im = bpy.data.images.load(str(FABRICS.parent / "textures/shade_through.jpg"))
    w, h = im.size
    a = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(a)
    bpy.data.images.remove(im)
    a = a.reshape(h, w, 4)[::4, :, 0]
    a = np.concatenate([a, a])
    side = sum(np.roll(a, k, 1) for k in (-12, -9, 9, 12)) / 4
    c = np.cumsum(np.clip(side - a, 0, None), 0)
    rows = int(height * h / 4)
    bad = {v: float((((c[v + rows] - c[v]) / rows) ** 3).sum()) for v in range(0, h // 4, 8)}
    return 0.0, min(bad, key=bad.get) * 4 / h


def _new(name):
    m = bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    m.node_tree.nodes.clear()
    return m, m.node_tree, m.node_tree.nodes.new("ShaderNodeOutputMaterial")


def lining(through):
    """Parchment paper behind the linen. It hides the bulb, keeps the shade stiff and turns the light golden."""
    m, t, out = _new("lamp_shade_lining")
    d, tr, mix = (t.nodes.new("ShaderNode" + k) for k in ("BsdfDiffuse", "BsdfTranslucent", "MixShader"))
    d.inputs[0].default_value, tr.inputs[0].default_value = (*PAPER, 1), (.90, .92, .80, 1)
    mix.inputs[0].default_value = through
    for a, b in ((d.outputs[0], mix.inputs[1]), (tr.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
        t.links.new(a, b)
    return m


def bulb_fine(watts):
    """Seen directly or in the brass it is a glowing opal bulb. For all other rays it is not there: the lamp object inside it
    gives the light, which keeps renders clean and counts the light once."""
    m, t, out = _new("glow_bulb_opal")
    em, clear, mix, path, either = (t.nodes.new("ShaderNode" + k) for k in ("Emission", "BsdfTransparent", "MixShader", "LightPath", "Math"))
    em.inputs["Color"].default_value, em.inputs["Strength"].default_value = (*warm(KELVIN), 1), watts * BULB_PER_WATT
    either.operation = "MAXIMUM"
    for a, b in ((path.outputs["Is Camera Ray"], either.inputs[0]), (path.outputs["Is Glossy Ray"], either.inputs[1]), (either.outputs[0], mix.inputs[0]),
                 (clear.outputs[0], mix.inputs[1]), (em.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
        t.links.new(a, b)
    return m


def plain(name, colour, roughness, glow=None):
    m, t, out = _new(name)
    p = t.nodes.new("ShaderNodeBsdfPrincipled")
    p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (*colour, 1), roughness
    if glow:
        p.inputs["Emission Color"].default_value, p.inputs["Emission Strength"].default_value = (*glow, 1), 1.0
    t.links.new(p.outputs[0], out.inputs[0])
    return m


def shade_live():
    """Pictures only: the cloth, and how it glows. export.py makes the pictures; they may not exist yet."""
    m, t, out = _new("glow_lamp_shade_live")
    p, nm, sep = (t.nodes.new("ShaderNode" + k) for k in ("BsdfPrincipled", "NormalMap", "SeparateColor"))
    p.inputs["Specular IOR Level"].default_value, p.inputs["Emission Strength"].default_value = .3, 1.0

    def picture(kind):
        n = t.nodes.new("ShaderNodeTexImage")
        n.image = bpy.data.images.new(f"lamp_shades_{kind}", 8, 8)
        n.image.source, n.image.filepath = "FILE", bpy.path.relpath(str(TEX / f"shades_{kind}.jpg"))
        n.image.colorspace_settings.name = "sRGB" if kind in ("albedo", "glow") else "Non-Color"
        return n.outputs[0]
    for a, b in ((p.outputs[0], out.inputs[0]), (picture("albedo"), p.inputs["Base Color"]), (picture("normal"), nm.inputs["Color"]),
                 (nm.outputs[0], p.inputs["Normal"]), (picture("roughness"), sep.inputs[0]), (sep.outputs[1], p.inputs["Roughness"]),
                 (picture("glow"), p.inputs["Emission Color"])):
        t.links.new(a, b)
    return m
