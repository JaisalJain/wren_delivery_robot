"""Builds the wall niche with its light and the sculpture in it, and saves assets/props/niche_sculpture/niche_sculpture.blend and .glb.

    tools/render blender/props/niche_sculpture/build.py

Collections: niche_sculpture (real time, the bronze with pictures baked from the fine one) and niche_sculpture_fine (path tracing).
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "tag_panel"), str(HERE.parent / "art_frames"), str(HERE)]
import kit  # noqa: E402
import studio  # noqa: E402
import figure  # noqa: E402
from design import JOINS  # noqa: E402
from mitre import frame  # noqa: E402

OUT = kit.ROOT / "assets/props/niche_sculpture"
TEX = OUT / "textures"
J = JOINS["niche_sculpture"]
W, H, D, TRIM = J["opening"][0] / 2, J["opening"][1], J["depth"], J["trim"]
LINTEL, ABOVE = .028, .066              # the wall hangs this thick in front of a space this high, which hides the lamp
ROUND = .045                            # the plaster turns the back corners in a curve, so the light fades without a line
STAND = (.296, .150, .120)              # the marble block
MIDDLE = .146                           # of block and bronze, from the front of the wall
SIZE = 1.09                             # the figures are modelled 0.54 m high and cast a little larger
FINE_STEP, LIVE_TRIANGLES, BAKE = .00125, 19000, 1024
LAMP = (0, .043, H + ABOVE - .0135)
PATINA = {"skin": (.040, .0265, .0165), "warm": (.066, .040, .022), "green": (.040, .050, .036), "rubbed": (.33, .205, .095)}


def lining():
    """Plaster: sides, back and the space for the lamp. U runs along the wall, V up."""
    s = kit.Shape()
    top, n = H + ABOVE, 8
    t = np.linspace(0, math.pi / 2, n)
    corner = [(W - ROUND + ROUND * math.cos(a), D - ROUND + ROUND * math.sin(a)) for a in t]
    plan = [(W, 0), (W, LINTEL), *corner, *[(-x, y) for x, y in corner[::-1]], (-W, LINTEL), (-W, 0)]
    plan = np.array(plan)
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(plan, axis=0), axis=1))]) + 1.1
    # The back meets the ceiling in the same curve
    ups = [(0, 0.0), (H, 0.0), (top - ROUND, 0.0)] + [(top - ROUND + ROUND * math.sin(a), ROUND * (1 - math.cos(a))) for a in t[1:]]
    rows, uv, v = [], [], 0.0
    for i, (z, pull) in enumerate(ups):
        p = plan.copy()
        back = np.clip((p[:, 1] - LINTEL) / (D - LINTEL - ROUND), 0, 1)
        p[:, 1] -= pull * back
        rows.append(np.column_stack([p, np.full(len(p), z)]))
        v += math.hypot(z - ups[i - 1][0], pull - ups[i - 1][1]) if i else 0
        uv.append(np.column_stack([along, np.full(len(p), v + .4)]))
    s.grid(rows[::-1], uv[::-1])
    last = rows[-1][1:-1][::-1]
    s.cap(last, last[:, :2] + 2.0)                            # ceiling of the lamp's space
    q = lambda a, b, c, d, ax: s.cap([a, b, c, d], [(p[0] + .3, p[ax] + .7) for p in (a, b, c, d)])
    q((-W, 0, H), (-W, LINTEL, H), (W, LINTEL, H), (W, 0, H), 1)
    q((W, LINTEL, H), (-W, LINTEL, H), (-W, LINTEL, top), (W, LINTEL, top), 2)
    return s


def stone(size, at, edge):
    """A sawn and honed block with eased edges."""
    s, (x, y, z) = kit.Shape(), size
    k = np.array(at)
    s.box(k + (-x / 2, -y / 2, 0), k + (x / 2, y / 2, z), bevel=edge, faces="xXyYZ", slot=0)
    return s


def smooth_mesh(name, v, quads):
    me = bpy.data.meshes.new(name)
    me.from_pydata(v.tolist(), [], quads.tolist())
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()
    return me


def bend(v, step=.0035):
    """How the surface curves at each point: above zero on ridges, below in hollows, for two sizes of feature."""
    out = []
    for h in (step, step * 3.2):
        near = np.zeros(len(v))
        for lo in range(0, len(v), 200000):
            p = v[lo:lo + 200000].astype("f4")
            f = lambda d: figure.points(p + np.array(d, "f4"))
            near[lo:lo + 200000] = sum(f(d) for d in ((h, 0, 0), (-h, 0, 0), (0, h, 0), (0, -h, 0), (0, 0, h), (0, 0, -h))) - 6 * f((0, 0, 0))
        out.append(near / h)
    return out


def bronze():
    """Brown patina under wax, greener in the hollows, and bare warm metal on the ridges where hands and cloths have been."""
    m, t, p = kit.principled("bronze_patina", PATINA["skin"], .4, .5)
    def ramp(sock, lo, hi):
        n = t.nodes.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = lo, hi
        t.links.new(sock, n.inputs["Value"])
        return n.outputs[0]
    def math2(op, a, b):
        n = t.nodes.new("ShaderNodeMath")
        n.operation = op
        for s, v in zip(n.inputs, (a, b)):
            if isinstance(v, (int, float)):
                s.default_value = v
            else:
                t.links.new(v, s)
        return n.outputs[0]
    def mix(k, a, b):
        n = t.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        f, x, y = n.inputs[0], n.inputs[6], n.inputs[7]
        t.links.new(k, f)
        for s, v in ((x, a), (y, b)):
            if isinstance(v, tuple):
                s.default_value = (*v, 1)
            else:
                t.links.new(v, s)
        return n.outputs[2]
    def noise(size, detail):
        n, c = t.nodes.new("ShaderNodeTexNoise"), t.nodes.new("ShaderNodeTexCoord")
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = 1 / size, detail
        t.links.new(c.outputs["Object"], n.inputs["Vector"])
        return n.outputs[0]
    def layer(name):
        n = t.nodes.new("ShaderNodeAttribute")
        n.attribute_name = name
        return n.outputs["Fac"]
    ridge, broad = layer("ridge"), layer("broad")
    cloud, fine = noise(.06, 4), noise(.004, 3)
    rub = ramp(math2("ADD", math2("ADD", math2("MULTIPLY", ridge, .55), math2("MULTIPLY", broad, .45)), math2("MULTIPLY", math2("SUBTRACT", cloud, .5), .55)), .66, 1.30)
    rub = math2("MULTIPLY", rub, math2("ADD", .55, math2("MULTIPLY", fine, .6)))
    low = ramp(math2("SUBTRACT", math2("MULTIPLY", math2("SUBTRACT", cloud, .5), .4), broad), .12, .60)
    colour = mix(ramp(cloud, .38, .66), PATINA["skin"], PATINA["warm"])
    colour = mix(math2("MULTIPLY", low, .75), colour, PATINA["green"])
    colour = mix(rub, colour, PATINA["rubbed"])
    rough = math2("ADD", math2("SUBTRACT", .40, math2("MULTIPLY", rub, .08)), math2("ADD", math2("MULTIPLY", low, .22), math2("MULTIPLY", math2("SUBTRACT", fine, .5), .16)))
    t.links.new(colour, p.inputs["Base Color"])
    t.links.new(rough, p.inputs["Roughness"])
    t.links.new(rub, p.inputs["Metallic"])
    p.inputs["Coat Weight"].default_value, p.inputs["Coat Roughness"].default_value = .25, .28
    b = t.nodes.new("ShaderNodeBump")
    b.inputs["Distance"].default_value, b.inputs["Strength"].default_value = .00025, .5
    t.links.new(noise(.0022, 3), b.inputs["Height"])
    t.links.new(b.outputs[0], p.inputs["Normal"])
    return m, colour, rough


def bake(fine, live, material, colour, rough):
    """Pictures for the real-time bronze, taken from the fine one."""
    sc, t = bpy.context.scene, material.node_tree
    studio.quality(sc, 16)
    out = next(n for n in t.nodes if n.type == "OUTPUT_MATERIAL")
    p = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    glow = t.nodes.new("ShaderNodeEmission")
    target = bpy.data.materials.new("bake_target")
    slot = target.node_tree.nodes.new("ShaderNodeTexImage")
    target.node_tree.nodes.active = slot
    live.data.materials.clear()
    live.data.materials.append(target)
    for o in sc.objects:
        o.select_set(o in (fine, live))
    bpy.context.view_layer.objects.active = live
    s = sc.render.bake
    s.use_selected_to_active, s.cage_extrusion, s.max_ray_distance, s.margin = True, .004, .010, 8
    for name, sock in (("albedo", colour), ("roughness", rough), ("normal", None)):
        im = bpy.data.images.new(f"bronze_{name}", BAKE, BAKE)
        im.colorspace_settings.name = "sRGB" if name == "albedo" else "Non-Color"
        slot.image = im
        if sock:
            t.links.new(sock, glow.inputs["Color"])
        t.links.new((glow if sock else p).outputs[0], out.inputs["Surface"])
        bpy.ops.object.bake(type="EMIT" if sock else "NORMAL")
        im.filepath_raw, im.file_format = str(TEX / f"bronze_{name}.jpg"), "JPEG"
        im.save(quality=92)
        bpy.data.images.remove(im)
    t.nodes.remove(glow)
    t.links.new(p.outputs[0], out.inputs["Surface"])
    bpy.data.materials.remove(target)
    live.data.materials.clear()
    live.data.materials.append(kit.pictured("bronze_patina_gz", TEX, "bronze", spec=.5))


def seen_from_front(coll, rays=6000):
    """Share of sight lines from the corridor through the opening that meet the back of a face. Gazebo would not draw those."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    v, f = [], []
    for o in coll.objects:
        if o.type == "MESH":
            f += [[len(v) + i for i in p.vertices] for p in o.data.polygons]
            v += [q.co for q in o.data.vertices]
    tree, rng, bad, missed = BVHTree.FromPolygons(v, f), np.random.default_rng(2), 0, 0
    for _ in range(rays):
        d = rng.normal(size=3)
        d[1] = abs(d[1]) + .15
        d = Vector(d / np.linalg.norm(d))
        at = Vector((rng.uniform(-W + .003, W - .003), 0, rng.uniform(.003, H - .003)))
        _, n, _, _ = tree.ray_cast(at - d * .02, d)
        missed += n is None
        bad += n is not None and n.dot(d) > 1e-6
    return bad, missed, rays


def main():
    TEX.mkdir(parents=True, exist_ok=True)
    path = OUT / "niche_sculpture.blend"
    kit.new_file(path)
    live = kit.collection("niche_sculpture", "Real-time version. Origin: middle of the sill's front edge, on the plaster. Front faces -Y.")
    fine = kit.collection("niche_sculpture_fine", "For path-traced pictures. Same outline and origin.")
    hard = lambda n: [kit.hm.load(n)[n]]

    def both(name, shape, mats, **k):
        o = kit.add(live, name, shape, mats, **k)
        fine.objects.link(o)
        return o
    both("niche_lining", lining(), hard("plaster_ivory"), sharp=50)
    sill = kit.Shape()
    sill.box((-W + .0008, .0010, -.02), (W - .0008, D - .0008, 0), bevel=.0008, faces="yZ", slot=0)
    both("niche_sill", sill, hard("travertine_plain"), sharp=30)
    over = TRIM - .0015
    section = [(0, -.0010, 0), (0, .0022, 1), (.0008, .0030, 0), (TRIM - .0008, .0030, 1), (TRIM, .0022, 0), (TRIM, -.0112, 1), (TRIM - .0006, -.0120, 0), (over, -.0120, 0)]
    o = both("metal_niche_trim", frame(2 * (W + over), H + 2 * over, section, 5), kit.brass(True), sharp=34)
    o.data.transform(kit.lights.Matrix.Translation((0, 0, H / 2)))
    both("niche_plinth", stone(STAND, (0, MIDDLE, 0), .0022), hard("marble_green"), sharp=30)
    led = kit.Shape()
    led.box((-.31, LAMP[1] - .008, H + ABOVE - .012), (.31, LAMP[1] + .008, H + ABOVE), faces="xXyYz", bevel=.001, slot=0)
    kit.add(live, "glow_niche_lamp", led, [kit.glowing("glow_niche_lamp", 1.0, tuple(min(v, 2.5) for v in kit.warm(2700)))], weigh=False)
    kit.add(fine, "glow_niche_lamp_fine", led, [kit.glowing("glow_niche_lamp_fine", 3.0, kit.warm(2700))], weigh=False)
    kit.mark(live, "light_0", LAMP)
    kit.mark(fine, "light_0.fine", LAMP)

    v, q = figure.skin(FINE_STEP)
    a = bpy.data.objects.new("niche_figures_fine", smooth_mesh("niche_figures_fine", v, q))
    fine.objects.link(a)
    ridge, broad = bend(v)
    for name, val, scale in (("ridge", ridge, .55), ("broad", broad, .75)):
        a.data.attributes.new(name, "FLOAT", "POINT").data.foreach_set("value", (val / scale).astype("f4"))
        print(name, np.percentile(val, (1, 10, 50, 90, 99)).round(3))
    material, colour, rough = bronze()
    a.data.materials.append(material)
    b = bpy.data.objects.new("niche_figures", a.data.copy())
    b.data.name = "niche_figures"
    live.objects.link(b)
    d = b.modifiers.new("fewer", "DECIMATE")
    d.ratio = LIVE_TRIANGLES / sum(len(p.vertices) - 2 for p in b.data.polygons)
    bpy.context.view_layer.update()
    for o in bpy.context.scene.objects:
        o.select_set(o is b)
    bpy.context.view_layer.objects.active = b
    bpy.ops.object.modifier_apply(modifier=d.name)
    for at in [x.name for x in b.data.attributes if x.name in ("ridge", "broad")]:
        b.data.attributes.remove(b.data.attributes[at])
    b.data.uv_layers.new(name="UVMap")
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=.004)
    bpy.ops.object.mode_set(mode="OBJECT")
    bake(a, b, material, colour, rough)
    for o in (a, b):
        o.data.transform(kit.lights.Matrix.Translation((0, MIDDLE, STAND[2] + .0008)) @ kit.lights.Matrix.Scale(SIZE, 4))
    for c in (live, fine):
        box = np.array([w.co for o in c.objects if o.type == "MESH" and "figures" in o.name for w in o.data.vertices])
        print(c.name, "bronze from", box.min(0).round(3), "to", box.max(0).round(3), "| backs seen, sight lines lost, of: %d, %d, %d" % seen_from_front(c))
    kit.finish(path, (live, fine))
    kit.write_glb([live], OUT / "niche_sculpture.glb")


main()
