"""What lies in Wren's bay in the film: glass bottles, slippers, and simple forms for the rest of the menu.

Finished models win: a collection named by the menu id in assets/props/room_service_items/room_service_items.blend is used as it is.
"""
import math
import sys
import types
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[2]
FINISHED = ROOT / "assets/props/room_service_items/room_service_items.blend"
SERIF = "/usr/share/fonts/opentype/linux-libertine/LinLibertine_DR.otf"


def _bay():
    """The hotel's own rule for where each thing goes. Its module also writes Gazebo models; what only that needs is left out here."""
    looks, layout = types.ModuleType("hotel_description.looks"), types.ModuleType("hotel_layout")
    looks.plain_material = looks.visual = None
    layout.ROOT = ROOT
    sys.modules.update({"hotel_description": types.ModuleType("hotel_description"), "hotel_description.looks": looks, "hotel_layout": layout})
    sys.path.insert(0, str(ROOT / "src/hotel_gazebo"))
    from hotel_gazebo import bay
    return bay


bay = _bay()


def srgb(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c) + (1.0,)


def material(name, grain=None, **values):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    t = m.node_tree
    p = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    for k, v in values.items():
        p.inputs[k.replace("_", " ")].default_value = v
    if grain:                                   # size of the grain and its depth, metres
        c, n, b = t.nodes.new("ShaderNodeTexCoord"), t.nodes.new("ShaderNodeTexNoise"), t.nodes.new("ShaderNodeBump")
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = 1 / grain[0], 3
        b.inputs["Distance"].default_value = grain[1]
        t.links.new(c.outputs["Object"], n.inputs["Vector"])
        t.links.new(n.outputs[0], b.inputs["Height"])
        t.links.new(b.outputs[0], p.inputs["Normal"])
    return m


def brass():
    return bpy.data.materials.get("brass_aged") or material("film_brass", Base_Color=srgb("#A88452"), Metallic=1.0, Roughness=.3)


def mesh(name, v, f, m, smooth=True, bevel=0.0):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(p) for p in v], [], f)
    me.materials.append(m)
    me.update()
    me.polygons.foreach_set("use_smooth", [smooth or bevel > 0] * len(me.polygons))
    ob = bpy.data.objects.new(name, me)
    if bevel:
        b = ob.modifiers.new("edges", "BEVEL")
        b.width, b.segments, b.limit_method, b.harden_normals = bevel, 3, "ANGLE", True
    return ob


def lathe(name, profile, m, n=64):
    """Turned from (radius, height) points; a radius of 0 closes it."""
    v, f, rows = [], [], []
    for r, z in profile:
        rows.append(range(len(v), len(v) + (n if r > 0 else 1)))
        v += [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), z) for i in range(n)] if r > 0 else [(0, 0, z)]
    for a, b in zip(rows, rows[1:]):
        for i in range(n):
            j = (i + 1) % n
            q = [a[i % len(a)], a[j % len(a)], b[j % len(b)], b[i % len(b)]]
            f.append(tuple(dict.fromkeys(q)))
    return mesh(name, v, f, m)


def rounded(points, steps=6):
    """A profile with soft corners: points are (radius, height, rounding)."""
    out = []
    for i, (r, z, c) in enumerate(points):
        if not c or i in (0, len(points) - 1):
            out.append((r, z))
            continue
        p, a, b = np.array((r, z)), np.array(points[i - 1][:2]), np.array(points[i + 1][:2])
        a, b = p + (a - p) / np.linalg.norm(a - p) * c, p + (b - p) / np.linalg.norm(b - p) * c
        out += [tuple((1 - s) ** 2 * a + 2 * s * (1 - s) * p + s * s * b) for s in np.linspace(0, 1, steps + 1)]
    return out


def words(name, text, size, m, radius, z):
    """Lettering printed round a bottle, its middle facing +x."""
    c = bpy.data.curves.new(name, "FONT")
    if Path(SERIF).exists():
        c.font = bpy.data.fonts.load(SERIF, check_existing=True)
    c.body, c.size, c.align_x, c.align_y, c.space_character, c.resolution_u = text, size, "CENTER", "CENTER", 1.12, 6
    ob = bpy.data.objects.new(name, c)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(ob)
    for v in me.vertices:
        a = v.co.x / radius
        v.co = (radius * math.cos(a), radius * math.sin(a), z + v.co.y)
    me.materials.clear()
    me.materials.append(m)
    return bpy.data.objects.new(name, me)


def bottle(item):
    sparkling = item == "water_sparkling"
    glass = material("film_glass_green" if sparkling else "film_glass", Base_Color=srgb("#4F8A63") if sparkling else (.93, .97, .95, 1),
                     Roughness=.03, IOR=1.5, Transmission_Weight=.94)    # quite clear glass turns black in front of the dark bay
    water = material("film_water", Base_Color=(1, 1, 1, 1), Roughness=.0, IOR=1.33, Transmission_Weight=1.0)
    paper = material("film_label", grain=(.0008, .00006), Base_Color=srgb("#E9E1D3"), Roughness=.75)
    ink = material("film_ink", Base_Color=srgb("#1F3A30"), Roughness=.6)
    outer = [(0, .004, 0), (.024, .002, .004), (.034, 0, .006), (.034, .194, .014), (.0165, .206, .008), (.0160, .234, 0)]
    inner = [(.0130, .234, 0), (.0135, .205, .008), (.0310, .192, .013), (.0310, .007, .006), (0, .009, 0)]
    level = [(0, .0088, 0), (.03115, .0068, .006), (.03115, .1910, .011), (.0200, .1975, 0), (0, .1975, 0)]
    a, b = .052, .122
    parts = [lathe("glass", rounded(outer) + rounded(inner), glass), lathe("water", rounded(level), water),
             lathe("cap", rounded([(0, .250, 0), (.0185, .250, .0015), (.0185, .216, .0008), (.0163, .216, 0)]), brass()),
             lathe("label", [(.03402, a), (.0342, a + .0002), (.0342, b - .0002), (.03402, b)], paper)]
    for text, size, z in (("The Solenne", .0098, .096), ("sparkling water" if sparkling else "still water", .0064, .078)):
        parts.append(words("print", text, size, ink, .03428, z))
    for z in (.0590, .1140):
        parts.append(lathe("rule", [(.03427, z), (.03427, z + .0005)], ink))
    return parts


def _foot(n=72):
    """Outline of a slipper, 0.25 m long, toe towards +x."""
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    x = .125 * np.cos(a)
    half = np.interp(x, [-.125, -.10, -.05, 0, .05, .09, .125], [.028, .032, .033, .037, .044, .043, .034])
    return np.column_stack([x, half * np.sign(np.sin(a)) * np.abs(np.sin(a)) ** .62])


def _cord(name, points, radius, m):
    """A round cord through these points."""
    c = bpy.data.curves.new(name, "CURVE")
    c.dimensions, c.bevel_depth, c.bevel_resolution = "3D", radius, 3
    line = c.splines.new("POLY")
    line.points.add(len(points) - 1)
    for p, at in zip(line.points, points):
        p.co = (*at, 1)
    c.materials.append(m)
    return bpy.data.objects.new(name, c)


def slippers():
    """A pair of towelling slippers, one on the other, held by a paper band. The band sits on the toes, so that both openings show."""
    cloth = material("film_towelling", grain=(.0016, .0009), Base_Color=srgb("#EDE6DA"), Roughness=1.0, Sheen_Weight=.4)
    sole = material("film_sole", grain=(.0008, .0001), Base_Color=srgb("#8E6F4C"), Roughness=.9)
    band, ink = material("film_band", grain=(.0008, .00005), Base_Color=srgb("#1F3A30"), Roughness=.7), material("film_gilt", Base_Color=srgb("#B98A3E"), Roughness=.45, Metallic=.6)
    o, parts = _foot(), []
    outline = np.array([[x, y] for x, y in o if y >= 0])
    outline = outline[np.argsort(outline[:, 0])]
    for turn, z0 in ((5, 0.0), (-5, .0315)):
        def slab(name, grow, z, thick, m):
            n = len(o)
            v = [(*(p * grow), h) for h in (z, z + thick) for p in o]
            f = [tuple(range(n))[::-1], tuple(range(n, 2 * n))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
            return mesh(name, v, f, m, bevel=.0018)
        pair = [slab("sole", 1.0, 0, .0055, sole), slab("insole", .97, .005, .0055, cloth)]
        across, along = np.linspace(-1, 1, 33), np.linspace(0, 1, 26)
        v = []
        for q in along:
            for s in across:
                mouth = .006 - .034 * s * s                    # the opening: deepest over the instep, swept back along the sides
                x = mouth + (.1235 - mouth) * q
                half = np.interp(x, outline[:, 0], outline[:, 1])
                high = np.interp(x, [-.03, .006, .05, .10, .1235], [.010, .0245, .0225, .014, .002])
                v.append((x, s * half, .006 + high * (1 - abs(s) ** 2.8)))
        n = len(across)
        f = [(i * n + j, i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j) for i in range(len(along) - 1) for j in range(n - 1)]
        top = mesh("upper", v, f, cloth)
        thick = top.modifiers.new("cloth", "SOLIDIFY")
        thick.thickness, thick.offset = .003, 1             # inwards: the faces look down
        pair += [top, _cord("piping", [(x, y, z - .0012) for x, y, z in v[:n]], .0021, band)]
        for p in pair:
            p.matrix_world = Matrix.Translation((0, 0, z0)) @ Matrix.Rotation(math.radians(turn), 4, "Z")
        parts += pair
    w, h, r, back, front = .0500, .0605, .012, .046, .076
    ring = [(sy * (w - r) + r * math.cos(q), (h - r if sz > 0 else r) + r * math.sin(q))
            for sy, sz, q0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)) for q in np.radians(np.linspace(q0, q0 + 90, 7))]
    n = len(ring)
    parts.append(mesh("band", [(x, y, z) for x in (back, front) for y, z in ring], [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)], band))
    for x in (back + .0025, front - .0035):
        parts.append(mesh("line", [(x + d, y * 1.004, z + (z - h / 2) * .006) for d in (0, .001) for y, z in ring], [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)], ink))
    return parts


def plain(item):
    """The rest of the menu: right in size and colour, without detail."""
    length, width, height = bay.SIZE[item]
    if item == "towel_bath":
        cloth = material("film_towelling", grain=(.0016, .0009), Base_Color=srgb("#EDE6DA"), Roughness=1.0, Sheen_Weight=.4)
        a = np.linspace(.6, 1, 260) ** .5 * 7 * 2 * math.pi
        r = .006 + (height / 2 - .008) * a / a[-1]
        a, r = np.linspace(2, 7 * 2 * math.pi, 420), np.linspace(.010, height / 2 - .004, 420)
        v = [(x, q * math.cos(b), height / 2 + q * math.sin(b)) for x in (-length / 2, length / 2) for b, q in zip(a, r)]
        ob = mesh("towel", v, [(i, i + 1, 421 + i, 420 + i) for i in range(419)], cloth)
        ob.modifiers.new("cloth", "SOLIDIFY").thickness = .006
        return [ob]
    x, y = length / 2 - .001, width / 2 - .001
    v = [(sx * x, sy * y, z) for z in (0, height) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    f = [(3, 2, 1, 0), (4, 5, 6, 7)] + [(i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i) for i in range(4)]
    return [mesh(item, v, f, material("film_" + item, grain=(.001, .0001), Base_Color=(*[c ** 2.2 for c in bay.COLOUR[item]], 1), Roughness=.7), bevel=.004)]


def model(item):
    """The parts of one thing, its origin in the middle of its underside and its length along x."""
    if FINISHED.exists():
        with bpy.data.libraries.load(str(FINISHED), link=True) as (src, dst):
            dst.collections = [c for c in src.collections if c == item]
        if dst.collections:
            ob = bpy.data.objects.new(item, None)
            ob.instance_type, ob.instance_collection = "COLLECTION", dst.collections[0]
            return [ob]
    return bottle(item) if item in bay.BOTTLES else slippers() if item == "slippers" else plain(item)


def fill(load, rig, collection):
    """Puts an order in the bay, under the empty `rig`. Gives every object made."""
    made = []
    for i, (item, at, way) in enumerate(bay.lay_out(load)):
        turn = Matrix.Identity(4)
        if way == bay.TURNED:
            turn = Matrix.Rotation(math.pi / 2, 4, "Z")
        elif way == bay.ON_END:
            turn = Matrix.Translation((bay.SIZE[item][2] / 2, 0, bay.SIZE[item][0] / 2)) @ Matrix.Rotation(-math.pi / 2, 4, "Y")
        if item in bay.BOTTLES:                 # labels towards the open side, never lined up like soldiers
            turn = Matrix.Rotation(math.radians(62 + 19 * (i % 3)), 4, "Z")
        for ob in model(item):
            ob.matrix_basis = Matrix.Translation(at) @ turn @ ob.matrix_basis
            ob.parent = rig
            collection.objects.link(ob)
            made.append(ob)
    return made
