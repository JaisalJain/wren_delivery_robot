"""Finds a finish by name: the shared material library first, then the few that only the building needs."""
import sys

import bpy

from design import ROOT

sys.path.insert(0, str(ROOT / "blender/props/materials_hard"))
import hotel_materials as hm  # noqa: E402
from surfaces import SURFACES  # noqa: E402


SKY = .15                   # brightness of the evening outside, against the lamps inside


def _black_body(t):
    """Linear RGB of a glowing body, by way of its place on the CIE chart (Kim's approximation, 1667 to 25000 K)."""
    a, b, c = 1e9 / t ** 3, 1e6 / t ** 2, 1e3 / t
    x = -.2661239 * a - .2343589 * b + .8776956 * c + .179910 if t < 4000 else -3.0258469 * a + 2.1070379 * b + .2226347 * c + .240390
    k = (-1.1063814, -1.34811020, 2.18555832, -.20219683) if t < 2222 else (-.9549476, -1.37418593, 2.09137015, -.16748867) if t < 4000 \
        else (3.0817580, -5.87338670, 3.75112997, -.37001483)
    y = k[0] * x ** 3 + k[1] * x ** 2 + k[2] * x + k[3]
    X, Z = x / y, (1 - x - y) / y
    return (3.2404542 * X - 1.5371385 - .4985314 * Z, -.9692660 * X + 1.8760108 + .0415560 * Z, .0556434 * X - .2040259 + 1.0572252 * Z)


def warm(kelvin=2700):
    """Colour of a lamp, at the brightness of plain white."""
    c = [max(v, 0) for v in _black_body(kelvin)]
    y = .2126 * c[0] + .7152 * c[1] + .0722 * c[2]
    return tuple(v / y for v in c)


def _new(name):
    m = bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    return m, nt, nt.nodes.new("ShaderNodeOutputMaterial")


def _own(name):
    m, nt, out = _new(name)
    if name == "light_cove":
        n = nt.nodes.new("ShaderNodeEmission")
        n.inputs["Color"].default_value = (*warm(), 1)
        n.inputs["Strength"].default_value = 60.0
        nt.links.new(n.outputs[0], out.inputs[0])
    elif name == "skyline":
        im, n = nt.nodes.new("ShaderNodeTexImage"), nt.nodes.new("ShaderNodeEmission")
        im.image, im.extension = bpy.data.images.load(str(ROOT / "assets/world/textures/skyline.jpg")), "EXTEND"
        n.inputs["Strength"].default_value = SKY
        tint = nt.nodes.new("ShaderNodeVectorMath")
        tint.operation, tint.inputs[1].default_value = "MULTIPLY", (1.75, 1.0, .50)     # the picture is as the eye sees it, the camera is set for lamps
        nt.links.new(im.outputs[0], tint.inputs[0])
        nt.links.new(tint.outputs[0], n.inputs["Color"])
        nt.links.new(n.outputs[0], out.inputs[0])
    elif name == "window_glass":
        # Thin panes: a clear film with reflections, so dusk light passes without noise
        clear, gloss, mix, fres = (nt.nodes.new(k) for k in ("ShaderNodeBsdfTransparent", "ShaderNodeBsdfGlossy", "ShaderNodeMixShader", "ShaderNodeFresnel"))
        clear.inputs[0].default_value = (.93, .95, .94, 1)
        gloss.inputs["Roughness"].default_value = 0.0
        fres.inputs["IOR"].default_value = 1.55
        for a, b in ((fres.outputs[0], mix.inputs[0]), (clear.outputs[0], mix.inputs[1]), (gloss.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
            nt.links.new(a, b)
    else:
        colour, rough = {"grout": ((.36, .31, .24), .95), "void": ((.006, .0055, .005), .8)}[name]
        n = nt.nodes.new("ShaderNodeBsdfPrincipled")
        n.inputs["Base Color"].default_value = (*colour, 1)
        n.inputs["Roughness"].default_value = rough
        nt.links.new(n.outputs[0], out.inputs[0])
    return m


def walked(mat):
    """The runner as it lies in this corridor: the pile leans one way or the other over a metre or two, darker lanes run
    along the way people walk, and the wool takes light at its edges. Returns a copy that belongs to this file.
    The node called `lay` can be switched off, for baking the bare colour."""
    m = mat.copy()
    m.name = mat.name.split(".")[0]
    t = m.node_tree
    p = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    base = p.inputs["Base Color"]
    if not base.links:
        return m
    new = lambda kind, **kw: _set(t.nodes.new(kind), **kw)
    pos = new("ShaderNodeNewGeometry")
    tones = []
    for stretch, seed, detail, amount in (((.55, 1.5, 1), 3.1, 2.0, .30), ((2.6, 3.4, 1), 9.7, 3.0, .16)):
        # The wing turns a quarter: people walk along y there
        scale = new("ShaderNodeVectorMath", operation="MULTIPLY")
        scale.inputs[1].default_value = stretch
        n = new("ShaderNodeTexNoise", noise_dimensions="4D")
        n.inputs["W"].default_value, n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = seed, 1.0, detail
        r = new("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
        r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = .32, .68
        r.inputs["To Min"].default_value, r.inputs["To Max"].default_value = (1 - amount) * .89, (1 + amount * .8) * .89
        for a, b in ((pos.outputs["Position"], scale.inputs[0]), (scale.outputs[0], n.inputs["Vector"]), (n.outputs[0], r.inputs["Value"])):
            t.links.new(a, b)
        tones.append(r.outputs["Result"])
    both = new("ShaderNodeMath", operation="MULTIPLY")
    t.links.new(tones[0], both.inputs[0])
    t.links.new(tones[1], both.inputs[1])
    lay = new("ShaderNodeVectorMath", operation="SCALE")
    calm = new("ShaderNodeHueSaturation", name="lay", label="lay")
    calm.inputs["Saturation"].default_value, calm.inputs["Value"].default_value = .66, .88
    t.links.new(base.links[0].from_socket, lay.inputs[0])
    t.links.new(both.outputs[0], lay.inputs["Scale"])
    t.links.new(lay.outputs[0], calm.inputs["Color"])
    # Only the green is calmed: the ochre border keeps its colour
    parts, more, much = new("ShaderNodeSeparateColor"), new("ShaderNodeMath", operation="SUBTRACT"), new("ShaderNodeMath", operation="MULTIPLY", use_clamp=True)
    much.inputs[1].default_value = 60.0
    t.links.new(base.links[0].from_socket, parts.inputs[0])
    t.links.new(parts.outputs[1], more.inputs[0])
    t.links.new(parts.outputs[0], more.inputs[1])
    t.links.new(more.outputs[0], much.inputs[0])
    t.links.new(much.outputs[0], calm.inputs["Factor"] if "Factor" in calm.inputs else calm.inputs["Fac"])
    bare = base.links[0].from_socket
    t.links.new(calm.outputs[0], base)
    m["bare"] = f"{bare.node.name}|{bare.identifier}"
    p.inputs["Sheen Weight"].default_value = .4
    for n in t.nodes:
        if n.type == "NORMAL_MAP":
            n.inputs["Strength"].default_value = 1.7
    return m


def _set(node, **kw):
    for k, v in kw.items():
        setattr(node, k, v)
    return node


def picture_node(sock, what=()):
    """The picture that feeds a shader's input, however many nodes lie between. what: words in its file name to prefer."""
    todo, found = [l.from_node for l in sock.links], []
    while todo:
        n = todo.pop(0)
        if n.type == "TEX_IMAGE" and n.image and n not in found:
            found.append(n)
        elif n.type != "TEX_IMAGE":
            todo += [l.from_node for s in n.inputs for l in s.links]
    fits = [n for n in found if any(w in n.image.filepath.lower() for w in what)]
    return (fits or found or [None])[0]


def bare(mat, on):
    """Switches a material to the plain picture that Gazebo will show, and back."""
    if mat.node_tree is None:
        return
    t = mat.node_tree
    p = next((n for n in t.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if p is None:
        return
    base = p.inputs["Base Color"]
    if "bare" not in mat:                       # mohair and others that shade their picture with more nodes
        n = picture_node(base, ("albedo",))
        if on and n and base.links[0].from_node != n:
            mat["dressed"] = f"{base.links[0].from_node.name}|{base.links[0].from_socket.identifier}"
            t.links.new(n.outputs["Color"], base)
        elif not on and "dressed" in mat:
            name, ident = mat["dressed"].split("|")
            t.links.new(next(o for o in t.nodes[name].outputs if o.identifier == ident), base)
        return
    name, ident = mat["bare"].split("|")
    src = next(o for o in t.nodes[name].outputs if o.identifier == ident) if on else t.nodes["lay"].outputs[0]
    t.links.new(src, base)


def get(name):
    if name in SURFACES:
        return hm.load(name)[name]
    return bpy.data.materials.get(name) or _own(name)
