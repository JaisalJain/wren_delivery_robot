"""Builds the fabric materials as shader nodes. Import inside Blender.

Two of each: `fabric_x` for Cycles (sheen, light passing through, slow variation) and `fabric_x_gz`, plain image
textures only, for models that go to Gazebo. Both use the same UVs, so swapping one for the other changes nothing else.
"""
import json
import os
import subprocess
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
ASSET = ROOT / "assets" / "props" / "materials_fabric"
TEX = ASSET / "textures"
TILE = 0.5
RUNNER = 1.8
LAY = 0.70                      # how strongly the runner shows which way its pile was pushed
UV_TILE = f"1 UV unit = {TILE} m, both ways. V follows the length of the cloth. fabric_uv.fit_uvs(obj) sets this."


def layout():
    """The hotel layout. Blender's own Python has no yaml, so the system one reads the file through tools/layout.py."""
    code = "import sys, json; sys.path.insert(0, sys.argv[1]); import layout; print(json.dumps(layout.load()))"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON") and k != "LD_LIBRARY_PATH"}
    return json.loads(subprocess.check_output(["/usr/bin/python3", "-c", code, str(ROOT / "tools")], env=env))


def runner_plan():
    """Where the runner lies, from the layout: middle of corridor and wing, stopping short of the lobby and the end window."""
    b = layout()["building"]
    cor, wing = b["corridor"], b["wing"]
    cy, cx = sum(cor["y"]) / 2, sum(wing["x"]) / 2
    return dict(x0=cor["x"][0] + 0.12, y1=wing["y"][1] - 0.38, cx=cx, cy=cy, h=RUNNER / 2)


def srgb(h, a=1.0):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (a,)


def image(rel, data=False):
    p = TEX / rel
    img = bpy.data.images.load(str(p), check_existing=True)
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    return img


class Graph:
    """Small helper for wiring nodes without repeating myself."""
    def __init__(self, name):
        old = bpy.data.materials.get(name)
        if old:
            bpy.data.materials.remove(old)
        self.m = bpy.data.materials.new(name)
        if self.m.node_tree is None:
            self.m.use_nodes = True
        self.t = self.m.node_tree
        self.t.nodes.clear()
        self.x = -1400

    def n(self, kind, label=None, **props):
        n = self.t.nodes.new(kind)
        self.x += 60
        n.location = (self.x, -(len(self.t.nodes) * 97) % 900)
        if label:
            n.label = label
        ins = props.pop("ins", {})
        for k, v in props.items():
            setattr(n, k, v)
        for k, v in ins.items():
            self.set(n, k, v)
        return n

    def set(self, n, key, v):
        s = n.inputs[key]
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, s)
        elif isinstance(v, bpy.types.Node):
            self.t.links.new(v.outputs[0], s)
        else:
            s.default_value = v

    def tex(self, rel, data=False, uv=None, interp="Linear"):
        n = self.n("ShaderNodeTexImage", rel.split(".")[0], image=image(rel, data), interpolation=interp)
        if uv is not None:
            self.set(n, "Vector", uv)
        return n

    def math(self, op, a, b=0.0, clamp=False):
        n = self.n("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.set(n, 0, a)
        self.set(n, 1, b)
        return n.outputs[0]

    def ramp(self, v, lo, hi, a, b):
        """Map lo..hi to a..b, clamped."""
        n = self.n("ShaderNodeMapRange", ins={"Value": v, "From Min": lo, "From Max": hi, "To Min": a, "To Max": b})
        return n.outputs[0]

    def noise(self, scale, detail=3.0, coord=None, rough=0.5):
        n = self.n("ShaderNodeTexNoise", ins={"Scale": scale, "Detail": detail, "Roughness": rough})
        if coord is not None:
            self.set(n, "Vector", coord)
        return n.outputs[0]

    def scale_colour(self, col, k):
        n = self.n("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
        n.inputs[0].default_value = 1.0
        self.t.links.new(col, n.inputs[6])
        g = self.n("ShaderNodeCombineColor", ins={0: k, 1: k, 2: k})
        self.t.links.new(g.outputs[0], n.inputs[7])
        return n.outputs[2]

    def mix_colour(self, f, a, b):
        n = self.n("ShaderNodeMix", data_type="RGBA")
        for i, v in ((0, f), (6, a), (7, b)):
            if isinstance(v, bpy.types.NodeSocket):
                self.t.links.new(v, n.inputs[i])
            else:
                n.inputs[i].default_value = v
        return n.outputs[2]

    def place(self):
        """Metres from the object's own origin, shifted for each copy so that no two match."""
        tc = self.n("ShaderNodeTexCoord")
        oi = self.n("ShaderNodeObjectInfo")
        add = self.n("ShaderNodeVectorMath", operation="ADD")
        self.t.links.new(tc.outputs["Object"], add.inputs[0])
        sc = self.math("MULTIPLY", oi.outputs["Random"], 37.0)
        cb = self.n("ShaderNodeCombineXYZ", ins={0: sc, 1: sc, 2: sc})
        self.t.links.new(cb.outputs[0], add.inputs[1])
        self.random = oi.outputs["Random"]
        return add.outputs[0]

    def end(self, shader):
        o = self.n("ShaderNodeOutputMaterial")
        self.t.links.new(shader, o.inputs["Surface"])
        self.m.diffuse_color = (0.5, 0.5, 0.5, 1)
        return self.m


def note(m, uv, text, tile=TILE, view=(0.5, 0.5, 0.5, 1)):
    m["tile_m"] = tile
    m["uv_scale"] = uv
    m.diffuse_color = view
    m.asset_mark()
    m.asset_data.description = f"{text} UV: {uv}"
    m.asset_data.author = "The Solenne"
    for t in ("fabric", m.name.split("_")[1]) + (("gazebo",) if m.name.endswith("_gz") else ("cycles",)):
        m.asset_data.tags.new(t, skip_if_exists=True)
    m.use_fake_user = True
    return m


def plain(name, base, normal=None, rough=None, strength=1.0):
    """Image textures only: what the GLB carries to Gazebo."""
    g = Graph(name)
    p = g.n("ShaderNodeBsdfPrincipled", ins={"Metallic": 0.0, "Specular IOR Level": 0.35})
    a = g.tex(f"gazebo/{base}_albedo.jpg")
    g.set(p, "Base Color", a.outputs[0])
    nm = g.n("ShaderNodeNormalMap", ins={"Strength": strength, "Color": g.tex(f"gazebo/{normal or base}_normal.jpg", True).outputs[0]})
    g.set(p, "Normal", nm.outputs[0])
    sep = g.n("ShaderNodeSeparateColor", ins={0: g.tex(f"gazebo/{rough or base}_roughness.jpg", True).outputs[0]})
    g.set(p, "Roughness", sep.outputs[1])
    return g.end(p.outputs[0])


def brushed(g, k):
    """Shading from the way the runner's pile was last pushed: paler where it leans away from the eye, darker towards it.
    The picture lies in layout coordinates, once over corridor and wing. Anywhere else the pile is untouched."""
    p = runner_plan()
    low, size = (p["x0"], p["cy"] - p["h"]), (p["cx"] + p["h"] - p["x0"], p["y1"] - p["cy"] + p["h"])
    m = g.n("ShaderNodeMapping", ins={"Vector": g.n("ShaderNodeTexCoord").outputs["Object"], "Scale": (1 / size[0], 1 / size[1], 0),
                                      "Location": (-low[0] / size[0], -low[1] / size[1], 0)})
    t = g.n("ShaderNodeTexImage", "how the pile lies", image=image("runner_lay.jpg", True), extension="CLIP")
    g.set(t, "Vector", m)
    lay = g.n("ShaderNodeSeparateColor", ins={0: t.outputs[0]})
    eye = g.n("ShaderNodeSeparateXYZ", ins={0: g.n("ShaderNodeNewGeometry").outputs["Incoming"]})
    both = [g.math("MULTIPLY", g.math("SUBTRACT", lay.outputs[i], 0.5), eye.outputs[i]) for i in (0, 1)]
    push = g.math("MULTIPLY", g.math("ADD", *both), t.outputs["Alpha"])          # -0.5 .. 0.5
    return g.math("MULTIPLY", k, g.math("SUBTRACT", 1.0, g.math("MULTIPLY", push, LAY)))


def cloth(name, base, *, normal=None, rough=None, bump=1.0, tone=0.05, tone_scale=2.2, sheen=0.0, sheen_rough=0.5, sheen_tint="#FFFFFF",
          through=0.0, through_map=None, through_tint="#FFF3DF", velvet=None, wrinkle=None, spec=0.3, coat=0.0, rough_var=0.05, face_uv=None, lay=False):
    g = Graph(name)
    at = g.place()
    col = g.tex(f"{base}_albedo.jpg", uv=face_uv).outputs[0]
    slow = g.noise(tone_scale, 4, at)
    each = g.ramp(g.random, 0, 1, 1 - tone * 0.5, 1 + tone * 0.5)
    k = g.math("MULTIPLY", g.ramp(slow, 0.25, 0.75, 1 - tone, 1 + tone), each)
    n_in = g.n("ShaderNodeNormalMap", ins={"Strength": bump, "Color": g.tex(f"{normal or base}_normal.jpg", True).outputs[0]}).outputs[0]
    if wrinkle:
        scale, dist = wrinkle
        n_in = g.n("ShaderNodeBump", ins={"Strength": 1.0, "Distance": dist, "Height": g.noise(scale, 3, at, 0.45), "Normal": n_in}).outputs[0]
    if velvet:
        # Pile seen end-on swallows light, pile seen from the side shines. Brushed areas shift between the two.
        dark, bright = velvet
        lw = g.n("ShaderNodeLayerWeight", ins={"Blend": 0.5, "Normal": n_in})
        face = g.ramp(lw.outputs["Facing"], 0.05, 0.85, dark, bright)
        hand = g.ramp(g.noise(9.0, 5, at, 0.62), 0.30, 0.70, 0.94, 1.06)
        k = g.math("MULTIPLY", g.math("MULTIPLY", k, face), hand)
    if lay:
        k = brushed(g, k)
    col = g.scale_colour(col, k)
    sep = g.n("ShaderNodeSeparateColor", ins={0: g.tex(f"{rough or base}_roughness.jpg", True).outputs[0]})
    r = g.math("ADD", sep.outputs[1], g.ramp(g.noise(tone_scale * 2.3, 4, at), 0.25, 0.75, -rough_var, rough_var), True)
    p = g.n("ShaderNodeBsdfPrincipled", ins={"Base Color": col, "Roughness": r, "Normal": n_in, "Specular IOR Level": spec, "Metallic": 0.0,
            "Diffuse Roughness": 0.6, "Sheen Weight": sheen, "Sheen Roughness": sheen_rough, "Sheen Tint": srgb(sheen_tint)})
    if coat:
        g.set(p, "Coat Weight", coat)
        g.set(p, "Coat Roughness", 0.28)
    out = p.outputs[0]
    if through:
        lit = g.mix_colour(0.35, col, srgb(through_tint))
        f = through
        if through_map:
            f = g.math("MULTIPLY", g.tex(through_map, True).outputs[0], through)
        tr = g.n("ShaderNodeBsdfTranslucent", ins={"Color": lit, "Normal": n_in})
        mx = g.n("ShaderNodeMixShader", ins={0: f, 1: out, 2: tr.outputs[0]})
        out = mx.outputs[0]
    return g.end(out)


def build_all():
    made = []

    def both(name, base, text, uv=UV_TILE, tile=TILE, view="#808080", gz_kw=None, **kw):
        v = srgb(view)
        made.append(note(cloth(name, base, **kw), uv, text, tile, v))
        made.append(note(plain(name + "_gz", base, **(gz_kw or {})), uv, text + " Image textures only, for Gazebo.", tile, v))

    both("fabric_mohair_rust", "mohair_rust", "Mohair velvet, rust, 2 mm pile brushed downwards.", view="#9A4B2F",
         sheen=0.60, sheen_rough=0.30, sheen_tint="#E9C3AC", velvet=(0.62, 1.30), wrinkle=(9, 0.0022), tone=0.03, spec=0.12, bump=1.3)
    both("fabric_mohair_moss", "mohair_moss", "Mohair velvet, moss, 2 mm pile brushed downwards.", view="#5A5F3A",
         sheen=0.60, sheen_rough=0.30, sheen_tint="#D2D2B4", velvet=(0.62, 1.30), wrinkle=(9, 0.0022), tone=0.03, spec=0.12, bump=1.3)
    both("fabric_linen_curtain", "linen", "Heavy natural linen with slubs. Lets some light through.", view="#CDBFA6",
         through=0.30, sheen=0.10, tone=0.03, wrinkle=(9, 0.002), bump=1.1)
    both("fabric_cotton_bedding", "cotton", "Crisp ivory percale, faintly creased.", view="#EFE8DC",
         through=0.12, through_tint="#FFF8EC", sheen=0.08, tone=0.015, wrinkle=(7, 0.003))
    both("fabric_wool_throw", "throw", "Brushed wool herringbone, oat and ochre.", view="#C0A778",
         sheen=0.45, sheen_rough=0.42, sheen_tint="#F2E8D4", tone=0.04, bump=1.0, wrinkle=(10, 0.002))
    both("leather_saddle", "leather", "Waxed saddle leather, tan, with a little pull-up and few scratches.", view="#8E5730",
         spec=0.5, coat=0.18, tone=0.06, tone_scale=3.0, rough_var=0.05, wrinkle=(12, 0.0010))
    both("fabric_lampshade_linen", "shade", "Lampshade linen. Glows by itself when a real light is inside.", view="#E3D6BE",
         through=0.52, through_map="shade_through.jpg", through_tint="#FFD9A3", tone=0.02)

    for kind, text in (("strip", "straight length, repeats every 1.8 m"), ("corner", "square corner, in from -U, out at +V"),
                       ("end", "last 1.8 m, line across at -V")):
        both(f"fabric_runner_{kind}", f"runner_{kind}", f"Cut-pile wool runner, bottle green with an ochre line: {text}.",
             uv=f"1 UV unit = {RUNNER} m. U crosses the full width once, V runs along the corridor.", tile=RUNNER, view="#1F3A30",
             normal="runner", rough="runner", sheen=0.22, sheen_rough=0.45, sheen_tint="#86AFAE", tone=0.05, tone_scale=0.9, spec=0.15, bump=0.6, lay=True,
             gz_kw=dict(normal="runner", rough="runner"))
    both("fabric_rug_lobby", "rug", "Hand-knotted lobby rug: flower lattice on moss, rust border.",
         uv="0..1 over the whole rug, 3.6 m along U and 2.6 m along V.", tile=3.6, view="#4C5236",
         sheen=0.18, sheen_rough=0.45, sheen_tint="#E9DEC4", tone=0.04, tone_scale=1.6, spec=0.18)
    return made
