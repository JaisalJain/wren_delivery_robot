"""Wren's materials. Lacquer, walnut, brass, smoked glass, rubber and leather are the hotel's own, linked from the shared
libraries; only what belongs to Wren alone is made here. Texture coordinates on the mesh are metres, V along the grain."""
import sys
from pathlib import Path

import bpy

import shapes

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "blender/props/materials_hard"))
import hotel_materials as hotel  # noqa: E402

FABRICS = ROOT / "assets/props/materials_fabric/materials_fabric.blend"
HARD, FABRIC = ROOT / "assets/downloads/materials_hard", ROOT / "assets/downloads/materials_fabric"

def srgb(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1.0,)


class Mat:
    """Small helper around one Principled material."""

    def __init__(self, name):
        old = bpy.data.materials.get(name)
        if old:
            bpy.data.materials.remove(old)
        self.m = bpy.data.materials.new(name)
        self.m.use_nodes = True
        self.t = self.m.node_tree
        self.b = next(n for n in self.t.nodes if n.type == "BSDF_PRINCIPLED")
        self.uv = None

    def set(self, **k):
        for a, v in k.items():
            self.b.inputs[a.replace("_", " ")].default_value = v
        return self

    def node(self, kind, **k):
        n = self.t.nodes.new(kind)
        for a, v in k.items():
            setattr(n, a, v)
        return n

    def link(self, a, b):
        self.t.links.new(a, b)

    def coords(self, tile, turn=0.0, shift=(0, 0)):
        u, mp = self.node("ShaderNodeUVMap", uv_map="UVMap"), self.node("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1 / tile, 1 / tile, 1)
        mp.inputs["Rotation"].default_value = (0, 0, turn)
        mp.inputs["Location"].default_value = (*shift, 0)
        self.link(u.outputs[0], mp.inputs[0])
        return mp.outputs[0]

    def image(self, path, vec, data=True):
        n = self.node("ShaderNodeTexImage")
        n.image = bpy.data.images.load(str(path), check_existing=True)
        n.image.colorspace_settings.name = "Non-Color" if data else "sRGB"
        self.link(vec, n.inputs[0])
        return n.outputs[0]

    def noise(self, scale, detail=4, rough=0.55):
        c, n = self.node("ShaderNodeTexCoord"), self.node("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value, n.inputs["Roughness"].default_value = scale, detail, rough
        self.link(c.outputs["Object"], n.inputs["Vector"])
        return n.outputs["Fac"] if "Fac" in n.outputs else n.outputs[0]

    def range(self, src, lo, hi, a=0.0, b=1.0):
        n = self.node("ShaderNodeMapRange")
        for i, v in zip((1, 2, 3, 4), (a, b, lo, hi)):
            n.inputs[i].default_value = v
        self.link(src, n.inputs[0])
        return n.outputs[0]

    def normal(self, src, strength):
        n = self.node("ShaderNodeNormalMap", uv_map="UVMap")
        n.inputs["Strength"].default_value = strength
        self.link(src, n.inputs["Color"])
        self.link(n.outputs[0], self.b.inputs["Normal"])

    def bump(self, src, distance, strength=1.0, into=("Normal",)):
        n = self.node("ShaderNodeBump")
        n.inputs["Distance"].default_value, n.inputs["Strength"].default_value = distance, strength
        self.link(src, n.inputs["Height"])
        for i in into:
            self.link(n.outputs[0], self.b.inputs[i])

    def multiply(self, src, colour):
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
        n.inputs["Factor"].default_value = 1.0
        a = [i for i in n.inputs if i.type == "RGBA"]
        self.link(src, a[0]); a[1].default_value = colour
        return next(o for o in n.outputs if o.type == "RGBA")

    def base(self, out):
        self.link(out, self.b.inputs["Base Color"])



SHARED = dict(ivory="lacquer_ivory", walnut="walnut_veneer", walnut_solid="walnut_solid", metal_brass="brass_aged", smoked_glass="glass_smoked",
              rubber="rubber_black", dark_metal="steel_dark")


OWN = {k: "wren_" + k for k in ("dark", "lens", "print", "thread", "light_band", "leather_dark", "green")}


def fabric(name, link=True):
    if not bpy.data.materials.get(name):
        with bpy.data.libraries.load(str(FABRICS), link=link, relative=bool(bpy.data.filepath)) as (_, dst):
            dst.materials = [name]


def plain():
    """What belongs to Wren alone. Single values only, so these work the same in Blender and in Gazebo."""
    Mat("wren_dark").set(Base_Color=srgb("#1B1714"), Roughness=0.75)
    Mat("wren_lens").set(Base_Color=(0.004, 0.005, 0.009, 1), Roughness=0.03, Coat_Weight=1.0, Coat_Roughness=0.0)
    Mat("wren_print").set(Base_Color=srgb("#CDBE9E"), Roughness=0.6, Emission_Color=srgb("#E9C98F"), Emission_Strength=0.05)
    Mat("wren_thread").set(Base_Color=srgb("#CDB48A"), Roughness=0.8)


def make(light=(1.0, 0.40, 0.11), power=0.42):
    """Full materials, linked from the shared libraries, for Cycles. The light matches the hotel's 2700 K lamps and evening exposure; a
    brightly lit set needs more power."""
    hotel.load(*SHARED.values())
    fabric("leather_saddle")
    shapes.ALIAS.clear(); shapes.UNIT.clear()
    shapes.ALIAS.update(SHARED, leather="leather_saddle", **OWN)
    shapes.UNIT.update(leather=(0.5, 0.5))
    plain()
    Mat("wren_green").set(Base_Color=srgb("#1F3A30"), Roughness=0.36, Coat_Weight=0.6, Coat_Roughness=0.06)
    d = Mat("wren_leather_dark").set(Base_Color=srgb("#3B2317"), Roughness=0.5)
    d.bump(d.noise(420, 4), 0.00025, 0.5)
    Mat("wren_light_band").set(Base_Color=(0.9, 0.85, 0.75, 1), Emission_Color=(*light, 1), Emission_Strength=power, Roughness=0.5)


def make_for_gazebo():
    """Picture-only versions for the GLB files."""
    baked = {k: v + "_baked" for k, v in SHARED.items()}
    hotel.load(*baked.values(), link=False)
    fabric("leather_saddle_gz", link=False)
    shapes.ALIAS.clear(); shapes.UNIT.clear()
    shapes.ALIAS.update(baked, leather="leather_saddle_gz", **OWN)
    shapes.UNIT.update({k: hotel.SURFACES[v]["tile"] for k, v in SHARED.items()}, leather=(0.5, 0.5))
    plain()
    bpy.data.materials["glass_smoked_baked"].use_backface_culling = True      # the cameras look out through its back
    Mat("wren_leather_dark").set(Base_Color=srgb("#3B2317"), Roughness=0.55)
    Mat("wren_light_band").set(Base_Color=(1.0, 0.86, 0.66, 1), Emission_Color=(1.0, 0.78, 0.52, 1), Emission_Strength=1.0, Roughness=0.6)
