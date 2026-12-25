"""Builds the hard materials and their sample forms, and saves assets/props/materials_hard/materials_hard.blend.

    tools/render blender/props/materials_hard/build_library.py

Every material comes twice:
  NAME         for Cycles. UVs in metres. Pictures plus live detail: random offsets per object, fine pores, edge wear.
  NAME_baked   three pictures only (colour, roughness, normal), for GLB files. UVs run 0 to 1 over one picture;
               hotel_materials.to_baked() makes the change from metres.
"""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surfaces import ASSETS, SURFACES, TEXTURES, linear  # noqa: E402

BLEND = ASSETS / "materials_hard.blend"
CATALOGS = {"wood": "5b0f3c52-6d0e-4c63-9f43-0b9a5d1c1a01", "metal": "5b0f3c52-6d0e-4c63-9f43-0b9a5d1c1a02",
            "plaster": "5b0f3c52-6d0e-4c63-9f43-0b9a5d1c1a03", "stone": "5b0f3c52-6d0e-4c63-9f43-0b9a5d1c1a04",
            "finish": "5b0f3c52-6d0e-4c63-9f43-0b9a5d1c1a05", "baked": "5b0f3c52-6d0e-4c63-9f43-0b9a5d1c1a06"}


def family(name):
    for key, fam in (("walnut", "wood"), ("brass", "metal"), ("steel", "metal"), ("plaster", "plaster"),
                     ("travertine", "stone"), ("marble", "stone")):
        if name.startswith(key):
            return fam
    return "finish"


class Graph:
    """Short names for adding shader nodes. Every method returns an output socket."""

    def __init__(self, mat):
        self.t = mat.node_tree
        self.t.nodes.clear()
        self.depth = {}

    def node(self, kind, inputs=(), **props):
        n = self.t.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        d = 0
        for key, v in (inputs.items() if isinstance(inputs, dict) else enumerate(inputs)):
            if v is None:
                continue
            if isinstance(v, bpy.types.NodeSocket):
                self.t.links.new(v, n.inputs[key])
                d = max(d, self.depth.get(v.node.name, 0) + 1)
            else:
                n.inputs[key].default_value = v
        self.depth[n.name] = d
        return n

    def math(self, op, a, b=None, c=None, clamp=False):
        return self.node("ShaderNodeMath", (a, b, c), operation=op, use_clamp=clamp).outputs[0]

    def mul(self, a, b): return self.math("MULTIPLY", a, b)
    def add(self, a, b): return self.math("ADD", a, b)

    def join(self, x=0.0, y=0.0, z=0.0):
        return self.node("ShaderNodeCombineXYZ", (x, y, z)).outputs[0]

    def split(self, v):
        return self.node("ShaderNodeSeparateXYZ", (v,)).outputs

    def uv(self):
        return self.split(self.node("ShaderNodeTexCoord").outputs["UV"])

    def rnd(self):
        return self.node("ShaderNodeObjectInfo").outputs["Random"]

    def dice(self, x, y=0.0, z=0.0):
        """Three random numbers for a whole-number position."""
        n = self.node("ShaderNodeTexWhiteNoise", {"Vector": self.join(x, y, z)}, noise_dimensions="3D")
        return self.split(n.outputs[1])

    def noise(self, vec, scale=1.0, detail=2.0, rough=0.5):
        return self.node("ShaderNodeTexNoise", {"Vector": vec, "Scale": scale, "Detail": detail, "Roughness": rough}).outputs[0]

    def remap(self, x, a, b, c=0.0, d=1.0, smooth=False):
        n = self.node("ShaderNodeMapRange", {0: x, 1: a, 2: b, 3: c, 4: d}, clamp=True)
        if smooth:
            n.interpolation_type = "SMOOTHSTEP"
        return n.outputs[0]

    def mix(self, fac, a, b, blend="MIX"):
        return self.node("ShaderNodeMix", {0: fac, 6: a, 7: b}, data_type="RGBA", blend_type=blend, clamp_factor=True).outputs[2]

    def mixf(self, fac, a, b):
        return self.node("ShaderNodeMix", {0: fac, 2: a, 3: b}, data_type="FLOAT").outputs[0]

    def tint(self, colour, value):
        """Multiply a colour by a number."""
        return self.node("ShaderNodeVectorMath", {0: colour, 3: value}, operation="SCALE").outputs[0]

    def picture(self, name, kind, vec=None):
        f = TEXTURES / f"{name}_{kind}.jpg"
        im = bpy.data.images.get(f.name) or bpy.data.images.load(str(f))
        im.colorspace_settings.name = "sRGB" if kind == "albedo" else "Non-Color"
        return self.node("ShaderNodeTexImage", (vec,), image=im).outputs[0]

    def normal(self, colour, strength=1.0):
        return self.node("ShaderNodeNormalMap", {"Strength": strength, "Color": colour}).outputs[0]

    def bump(self, height, metres, normal=None, strength=1.0):
        return self.node("ShaderNodeBump", {"Strength": strength, "Distance": metres, "Height": height, "Normal": normal}).outputs[0]

    def surface(self, **inputs):
        """Principled shader. Names use _ for spaces."""
        b = self.node("ShaderNodeBsdfPrincipled", {k.replace("_", " "): v for k, v in inputs.items()})
        return b.outputs[0]

    def finish(self, shader):
        self.node("ShaderNodeOutputMaterial", {"Surface": shader})
        rows = {}
        for n in self.t.nodes:                       # tidy columns, left to right
            d = self.depth[n.name]
            n.location = (d * 210, -rows.get(d, 0))
            rows[d] = rows.get(d, 0) + (n.height + 60 if n.type != "TEX_IMAGE" else 300)
            n.hide = n.type in {"MATH", "COMBXYZ", "SEPXYZ", "VECT_MATH", "MAP_RANGE", "MIX"}


# ---------------------------------------------------------------- materials for Cycles
def wood(g, name):
    s = SURFACES[name]
    W, H = s["tile"]
    u, v, _ = g.uv()
    r = g.rnd()
    if name == "walnut_end":
        vec = g.join(g.add(g.math("DIVIDE", u, W), g.mul(r, 7.3)), g.math("DIVIDE", v, H))
        tone, grain_u, grain_v = g.remap(r, 0, 1, .92, 1.08), g.mul(u, 2500), g.mul(v, 2500)
    else:
        # A long run is put together from separate leaves or staves, each from another part of the flitch
        step = {"walnut_veneer": 1.2, "walnut_flute": 0.15, "walnut_solid": 0.6}[name]
        cell = g.math("FLOOR", g.math("DIVIDE", u, step))
        a, b, c = g.dice(cell, g.math("FLOOR", g.mul(r, 9973)))
        if name == "walnut_flute":
            pu = g.add(g.math("DIVIDE", u, W), g.mul(g.math("FLOOR", g.mul(a, 7.99)), 1 / 8))
        elif name == "walnut_veneer":
            pu = g.add(g.math("DIVIDE", u, W), g.mul(g.math("FLOOR", g.mul(r, 1.99)), 1 / 2))
        else:
            pu = g.add(g.math("DIVIDE", u, W), g.mul(r, 13.7))
        vec = g.join(pu, g.add(g.math("DIVIDE", v, H), b))
        tone, grain_u, grain_v = g.remap(c, 0, 1, .90, 1.10), g.mul(u, 2600), g.mul(v, 170)
    col = g.picture(name, "albedo", vec)
    rough = g.picture(name, "roughness", vec)
    nor = g.normal(g.picture(name, "normal", vec))
    # Pores finer than the picture can hold, seen only from close by
    pore = g.remap(g.noise(g.join(grain_u, grain_v, g.mul(r, 50)), 1.0, 1.0), .60, .72)
    col = g.tint(col, g.mul(tone, g.remap(pore, 0, 1, 1.0, .62)))
    broad = g.noise(g.join(u, g.mul(v, .5), g.mul(r, 31)), 3.0, 3.0)
    rough = g.add(g.add(rough, g.remap(broad, .3, .7, -.045, .045)), g.mul(pore, .12))
    nor = g.bump(pore, 4e-5, nor, strength=0.6)
    g.finish(g.surface(Base_Color=col, Roughness=rough, Normal=nor, IOR=1.48))


def brass(g, name):
    s = SURFACES[name]
    u, v, _ = g.uv()
    r = g.rnd()
    vec = g.join(g.add(g.math("DIVIDE", u, s["tile"][0]), g.mul(r, 5.31)), g.add(g.math("DIVIDE", v, s["tile"][1]), g.mul(r, 9.17)))
    col = g.picture(name, "albedo", vec)
    rough = g.picture(name, "roughness", vec)
    nor = g.normal(g.picture(name, "normal", vec))
    if name == "brass_aged":
        # Corners that hands and cloths reach are brighter and smoother; corners that they miss keep their brown
        obj = g.node("ShaderNodeTexCoord").outputs["Object"]
        breakup = g.remap(g.noise(obj, 60.0, 4.0), .35, .65, .45, 1.0)
        out = g.node("ShaderNodeAmbientOcclusion", {"Distance": .0022}, samples=8, inside=True, only_local=True).outputs["AO"]
        inn = g.node("ShaderNodeAmbientOcclusion", {"Distance": .010}, samples=8, only_local=True).outputs["AO"]
        wear = g.mul(g.remap(out, .97, .62, 0, 1, True), breakup)
        dirt = g.mul(g.remap(inn, .85, .35, 0, 1, True), breakup)
        col = g.mix(g.mul(wear, .75), col, (*linear("#C9A872"), 1))
        col = g.mix(g.mul(dirt, .65), col, (*linear("#5E4526"), 1))
        rough = g.mixf(g.mul(wear, .7), rough, .20)
        rough = g.mixf(g.mul(dirt, .7), rough, .55)
    tan = g.node("ShaderNodeTangent", direction_type="UV_MAP").outputs[0]
    g.finish(g.surface(Base_Color=col, Metallic=1.0, Roughness=rough, Normal=nor, Anisotropic=.25, Tangent=tan))


def steel(g, name):
    s = SURFACES[name]
    u, v, _ = g.uv()
    r = g.rnd()
    vec = g.join(g.add(g.math("DIVIDE", u, s["tile"][0]), g.mul(r, 5.31)), g.add(g.math("DIVIDE", v, s["tile"][1]), g.mul(r, 9.17)))
    tan = g.node("ShaderNodeTangent", direction_type="UV_MAP").outputs[0]
    g.finish(g.surface(Base_Color=g.picture(name, "albedo", vec), Metallic=1.0, Roughness=g.picture(name, "roughness", vec),
                       Normal=g.normal(g.picture(name, "normal", vec)), Anisotropic=.55, Tangent=tan))


def layered(g, name, patch):
    """Two copies of the picture from different places, joined along a wandering edge, so nothing repeats."""
    s = SURFACES[name]
    W, H = s["tile"]
    u, v, _ = g.uv()
    where = g.join(u, v)
    a = g.join(g.math("DIVIDE", u, W), g.math("DIVIDE", v, H))
    b = g.join(g.math("DIVIDE", g.add(u, W * .381), W * 1.0), g.math("DIVIDE", g.add(v, H * .573), H * 1.0))
    m = g.remap(g.noise(where, 1 / patch, 3.0), .44, .56, 0, 1, True)
    pick = lambda kind: g.mix(m, g.picture(name, kind, a), g.picture(name, kind, b))
    return where, pick("albedo"), pick("roughness"), pick("normal")


def plaster(g, name):
    where, col, rough, nor = layered(g, name, 1.7)
    u, v, _ = g.uv()
    slow = g.noise(where, .55, 3.0)
    col = g.tint(col, g.remap(slow, .3, .7, .965, 1.03))
    rough = g.add(g.node("ShaderNodeRGBToBW", (rough,)).outputs[0], g.remap(g.noise(where, 1.3, 2.0), .3, .7, -.05, .05))
    # Finer than the picture can hold: the drag of the trowel, then the sand in the lime
    drag = g.noise(g.join(u, g.mul(v, 1.7)), 34.0, 5.0, .55)
    nor = g.bump(drag, 2.2e-4, g.normal(nor), strength=.5)
    nor = g.bump(g.noise(where, 900.0, 2.0), 3e-5, nor, strength=.5)
    rough = g.add(rough, g.remap(drag, .3, .7, -.03, .03))
    g.finish(g.surface(Base_Color=col, Roughness=rough, Normal=nor, IOR=1.45))


def travertine(g, name):
    if name == "travertine_plain":
        where, col, rough, nor = layered(g, name, 1.3)
        rough = g.node("ShaderNodeRGBToBW", (rough,)).outputs[0]
    else:
        W, H = s = SURFACES[name]["tile"]
        u, v, _ = g.uv()
        where = g.join(u, v)
        # Each slab of the floor takes one of the eight in the picture, so the floor never repeats
        cu, cv = g.math("DIVIDE", u, 1.2), g.math("DIVIDE", v, .6)
        a, b, c = g.dice(g.math("FLOOR", cu), g.math("FLOOR", cv), 4.0)
        pu = g.mul(g.add(g.math("FRACT", cu), g.math("FLOOR", g.mul(a, 1.999))), .5)
        pv = g.mul(g.add(g.math("FRACT", cv), g.math("FLOOR", g.mul(b, 3.999))), .25)
        vec = g.join(pu, pv)
        col = g.tint(g.picture(name, "albedo", vec), g.remap(c, 0, 1, .955, 1.045))
        rough, nor = g.picture(name, "roughness", vec), g.picture(name, "normal", vec)
    # Soft traffic: wide areas are rubbed a little smoother than others
    rough = g.add(rough, g.remap(g.noise(where, 1.1, 3.0), .3, .7, -.05, .05))
    grit = g.noise(where, 1400.0, 2.0)
    g.finish(g.surface(Base_Color=col, Roughness=rough, Normal=g.bump(grit, 1.5e-5, g.normal(nor), strength=.4), IOR=1.5))


def marble(g, name):
    s = SURFACES[name]
    W, H = s["tile"]
    u, v, _ = g.uv()
    r = g.rnd()
    if name == "marble_green":
        vec = g.join(g.add(g.math("DIVIDE", u, W), g.mul(r, 3.71)), g.add(g.math("DIVIDE", v, H), g.mul(r, 8.13)))
    else:                                            # the seam must stay at U = 0
        vec = g.join(g.math("DIVIDE", u, W), g.add(g.math("DIVIDE", v, H), g.mul(r, 8.13)))
    smear = g.noise(g.join(g.mul(u, 1.0), g.mul(v, 2.2), g.mul(r, 17)), 7.0, 4.0)
    rough = g.add(g.picture(name, "roughness", vec), g.remap(smear, .35, .7, -.02, .05))
    g.finish(g.surface(Base_Color=g.picture(name, "albedo", vec), Roughness=rough,
                       Normal=g.normal(g.picture(name, "normal", vec)), IOR=1.54))


def lacquer(g, name):
    s = SURFACES[name]
    u, v, _ = g.uv()
    vec = g.join(g.math("DIVIDE", u, s["tile"][0]), g.math("DIVIDE", v, s["tile"][1]))
    smear = g.noise(g.join(u, g.mul(v, .4)), 9.0, 4.0)
    coat = g.remap(smear, .3, .75, .025, .085)
    g.finish(g.surface(Base_Color=g.picture(name, "albedo", vec), Roughness=.42, IOR=1.5, Coat_Weight=1.0, Coat_IOR=1.52,
                       Coat_Roughness=coat, Coat_Tint=(1.0, .985, .955, 1), Coat_Normal=g.normal(g.picture(name, "normal", vec))))


def glass(g, name):
    s = SURFACES[name]
    u, v, _ = g.uv()
    vec = g.join(g.math("DIVIDE", u, s["tile"][0]), g.math("DIVIDE", v, s["tile"][1]))
    tint = (.40, .345, .295, 1)                      # each face lets this much through; two faces make a dark grey-brown
    smear = g.remap(g.noise(g.join(u, g.mul(v, 2)), 14.0, 4.0), .4, .75, .015, .05)
    body = g.surface(Base_Color=tint, Roughness=smear, IOR=1.52, Transmission_Weight=1.0,
                     Normal=g.normal(g.picture(name, "normal", vec)))
    clear = g.node("ShaderNodeBsdfTransparent", (tint,)).outputs[0]
    shadow = g.node("ShaderNodeLightPath").outputs["Is Shadow Ray"]
    g.finish(g.node("ShaderNodeMixShader", (shadow, body, clear)).outputs[0])


def rubber(g, name):
    s = SURFACES[name]
    u, v, _ = g.uv()
    r = g.rnd()
    vec = g.join(g.add(g.math("DIVIDE", u, s["tile"][0]), r), g.math("DIVIDE", v, s["tile"][1]))
    g.finish(g.surface(Base_Color=g.picture(name, "albedo", vec), Roughness=g.picture(name, "roughness", vec),
                       Normal=g.normal(g.picture(name, "normal", vec)), IOR=1.52, Specular_IOR_Level=.42))


MAKERS = {"walnut": wood, "brass": brass, "steel": steel, "plaster": plaster, "travertine": travertine,
          "marble": marble, "lacquer": lacquer, "glass": glass, "rubber": rubber}


def baked(g, name):
    """Three pictures and nothing else, which is all a GLB can carry."""
    s = SURFACES[name]
    kw = {}
    if name == "glass_smoked":
        kw["Alpha"] = .82
    g.finish(g.surface(Base_Color=g.picture(name, "albedo"), Metallic=float(s["metal"]), Roughness=g.picture(name, "roughness"),
                       Normal=g.normal(g.picture(name, "normal")), **kw))


def build_materials():
    for name, s in SURFACES.items():
        for suffix, make in (("", MAKERS[name.split("_")[0]]), ("_baked", baked)):
            m = bpy.data.materials.new(name + suffix)
            g = Graph(m)
            make(g, name)
            m.diffuse_color = (*linear(s["colour"]), 1)
            m.metallic, m.roughness = s["metal"], .4
            m["tile_m"] = s["tile"]
            m.use_fake_user = True
            m.asset_mark()
            d = m.asset_data
            unit = "UVs in metres." if not suffix else f"UVs 0 to 1 over {s['tile'][0]:g} x {s['tile'][1]:g} m."
            d.description = f"{s['use']} {unit} {s['uv']}"
            d.catalog_id = CATALOGS["baked" if suffix else family(name)]
            for t in ("solenne", family(name)):
                d.tags.new(t)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "blender_assets.cats.txt").write_text(
        "VERSION 1\n\n" + "".join(f"{i}:Hard materials/{k.capitalize()}:Hard materials-{k.capitalize()}\n" for k, i in CATALOGS.items()))
    build_materials()
    import forms
    forms.build()
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND), compress=True)
    bpy.ops.file.make_paths_relative()
    bpy.ops.wm.save_mainfile()
    print("saved", BLEND, len(bpy.data.materials), "materials", len(bpy.data.collections), "collections")


if __name__ == "__main__":
    main()
