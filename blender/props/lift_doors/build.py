"""Models a set of lift doors and saves assets/props/lift_doors/lift_doors.blend.

    tools/render blender/props/lift_doors/build.py

Two reeded brass leaves in a surround of green marble, with a call plate, a floor numeral and a grooved sill. The size of the opening and
of the surround comes from blender/world/props.yaml. Origin: middle of the opening, on the wall line, at floor level. Front faces -Y.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cabinet"))
import kit  # noqa: E402
import yaml  # noqa: E402
from surfaces import BRASS_METAL  # noqa: E402

OUT = kit.ROOT / "assets/props/lift_doors/lift_doors.blend"
J = yaml.safe_load((kit.ROOT / "blender/world/props.yaml").read_text())["joins"]["lift_doors"]
(WIDE, HIGH), FRAME, PROUD = J["opening"], J["frame_width"], J["frame_proud"]
FONT = kit.ROOT / "web/src/fonts/della-respira.woff2"

BACK = .050                         # how far the set may go behind the wall line
LEAF_Y, LEAF_D = .024, .024         # face of the leaves, their thickness
EDGE, TOP, KICK = .040, .060, .240  # plain margins of a leaf: sides, top, foot
BAND = (1.030, 1.070)               # plain band across the reeds, level with the rail of the panelling
REED, DEEP, STEPS = .0205, .0042, 6
CALL_X, CALL_Z = WIDE / 2 + FRAME / 2, 1.080


def reeds(s, x0, x1, z0, z1, y):
    """Half-round reeds, sunk into the leaf so that their crests lie on its face."""
    n = round((x1 - x0) / REED)
    p, prof = (x1 - x0) / n, []
    for i in range(n):
        c, half = x0 + (i + .5) * p, p / 2 - .0008
        prof += [(c - half * math.cos(t), DEEP * (1 - math.sin(t) ** .8)) for t in np.linspace(0, math.pi, STEPS + 1)]
    prof = np.array([(x0, 0), *prof, (x1, 0)])
    run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(prof, axis=0), axis=1))])
    s.rings([np.column_stack([prof[:, 0], y + prof[:, 1], np.full(len(prof), z)]) for z in (z0, z1)], [[(u, z) for u in run] for z in (z0, z1)], closed=False)


def leaf(s, side):
    """One leaf: a plain margin round two fields of reeds."""
    x0, x1 = (-WIDE / 2 + .002, -.0015) if side < 0 else (.0015, WIDE / 2 - .002)
    z0, z1, y, back = .006, HIGH - .003, LEAF_Y, LEAF_Y + LEAF_D
    off = (.13, .4) if side < 0 else (.41, 1.7)
    a, b = x0 + EDGE, x1 - EDGE
    b_ = lambda lo, hi, skip="", grain=2: s.board(lo, hi, grain=grain, r=.0016, skip=skip, off=off, edge=1)
    b_((x0, y, z0), (a, back, z1), "Y")
    b_((b, y, z0), (x1, back, z1), "Y")
    b_((a, y, z0), (b, back, KICK), "xXY", 0)
    b_((a, y, BAND[0]), (b, back, BAND[1]), "xXY", 0)
    b_((a, y, z1 - TOP), (b, back, z1), "xXY", 0)
    reeds(s, a, b, KICK, BAND[0], y + .0004)
    reeds(s, a, b, BAND[1], z1 - TOP, y + .0004)


def ring(s, x, z, y, r, profile, n=28):
    """A turned part on a front that looks at -Y: profile of (radius, how far out, slot)."""
    s.turned([(q * r, out, k) for q, out, k in profile], n, (x, y, z), axis="y")


def plate(s, x, z, w, h, y, out, r):
    """A flat plate with round corners and a turned-down edge."""
    q = [kit.outline(x - w / 2 + i, x + w / 2 - i, z - h / 2 + i, z + h / 2 - i, (r - i,) * 4, 5, like=(1,) * 4)[0] for i in (0, 0, .0012)]
    ys = (y, y - out + .001, y - out)
    run = np.linspace(0, 2 * (w + h), len(q[0]) + 1)
    s.rings([np.column_stack([p[:, 0], np.full(len(p), v), p[:, 1]]) for p, v in zip(q, ys)], [[(u, v) for u in run] for v in (0, out, out + .0015)], [1, 1, 1])
    s.cap(np.column_stack([q[2][:, 0], np.full(len(q[2]), ys[2]), q[2][:, 1]]), q[2])


def figure(text, high, x, z, y, coll, material):
    """The floor's numeral in the hotel's own typeface."""
    cu = bpy.data.curves.new("n", "FONT")
    cu.body, cu.font, cu.size, cu.resolution_u = text, bpy.data.fonts.load(str(FONT), check_existing=True), 1.0, 5
    t = bpy.data.objects.new("n", cu)
    bpy.context.scene.collection.objects.link(t)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(t.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(t)
    v = np.array([q.co[:2] for q in me.vertices])
    lo, hi = v.min(0), v.max(0)
    v = (v - (lo + hi) / 2) * high / (hi[1] - lo[1])
    for q, (a, b) in zip(me.vertices, v):
        q.co = (x + a, y, z + b)
    me.materials.clear()
    me.materials.append(material)
    me.name = "glow_lift_numeral"
    o = bpy.data.objects.new("glow_lift_numeral", me)
    coll.objects.link(o)
    if me.polygons[0].normal.y > 0:
        me.flip_normals()
    return o


def plain(name, colour, rough, glow=0.0):
    m = bpy.data.materials.new(name)
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (*colour, 1), rough
    p.inputs["Emission Color"].default_value, p.inputs["Emission Strength"].default_value = (1.0, .62, .30, 1), glow
    return m


def calm_brass():
    """The house's brass for a surface of two square metres: rubbed even by daily polishing. The patina of the shared brass is drawn for
    small parts and turns blotchy at this size. Without a picture, the real-time hotel takes the plain colour and roughness."""
    m = plain("brass_lift", hex_linear(BRASS_METAL), .30)
    t, p = m.node_tree, next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Metallic"].default_value = 1.0
    at, stretch, cloud, rng = (t.nodes.new(k) for k in ("ShaderNodeTexCoord", "ShaderNodeMapping", "ShaderNodeTexNoise", "ShaderNodeMapRange"))
    stretch.inputs["Scale"].default_value, cloud.inputs["Scale"].default_value = (2.6, 2.6, .8), 1.0
    rng.inputs["To Min"].default_value, rng.inputs["To Max"].default_value = .25, .36
    for a, b in ((at.outputs["Object"], stretch.inputs["Vector"]), (stretch.outputs[0], cloud.inputs["Vector"]), (cloud.outputs[0], rng.inputs["Value"]),
                 (rng.outputs[0], p.inputs["Roughness"])):
        t.links.new(a, b)
    return m


def hex_linear(h):
    v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in v]


def build(coll):
    stone, doors, fittings, dark = (kit.Skin(k, True) for k in ("stone", "doors", "fit", "dark"))
    x0, x1, top = WIDE / 2, WIDE / 2 + FRAME, HIGH + FRAME

    # Surround: two jambs standing on the floor, one lintel lying on them, a brass bead round the inner edge
    for s in (-1, 1):
        a, b = sorted((s * (x0 + .0045), s * x1))
        stone.board((a, -PROUD, 0), (b, BACK, HIGH + .0043), r=.0022, skip="YzZ", off=(.2 + .7 * (s > 0), .1), steps=2)
        a, b = sorted((s * x0, s * (x0 + .0045)))
        fittings.board((a, -PROUD + .0025, .004), (b, BACK, HIGH), r=.0010, skip="Yz", edge=1)
    stone.board((-x1, -PROUD, HIGH + .0051), (x1, BACK, top), grain=0, r=.0022, skip="Y", off=(1.1, .3), steps=2)
    fittings.board((-x0 - .0045, -PROUD + .0025, HIGH), (x0 + .0045, BACK, HIGH + .0045), grain=0, r=.0010, skip="Y", edge=1)
    dark.board((-x1 + .004, BACK - .002, 0), (x1 - .004, BACK, top - .004), r=0, skip="Y")           # nothing shines through the gap

    leaf(doors, -1), leaf(doors, 1)

    # Sill with its running grooves
    y = -PROUD + .001
    cuts = [y, .004, .009, .019, .024, .034, .039, BACK]
    for k in range(0, len(cuts) - 1, 2):
        fittings.board((-x0, cuts[k], -.006), (x0, cuts[k + 1], .0030), grain=0, r=.0006, skip="z", edge=1)
    dark.board((-x0, y + .001, -.006), (x0, BACK, -.0015), grain=0, r=0, skip="xXYz")

    # Call plate and its two buttons, let into the right jamb
    face = -PROUD
    plate(fittings, CALL_X, CALL_Z, .058, .168, face, .0032, .008)
    for s in (-1, 1):
        z = CALL_Z + s * .030
        ring(dark, CALL_X, z, face - .0032, .0172, [(1, 0, 0), (1, .0003, 0), (0, .0003, 0)])
        ring(fittings, CALL_X, z, face - .0032, .0155, [(1, 0, 0), (1, .0034, 1), (.93, .0046, 1), (.80, .0044, 0), (.35, .0038, 0), (0, .0036, 0)])
        tri = [(-.0042, -.0026), (.0042, -.0026), (0, .0040)] if s > 0 else [(-.0042, .0026), (0, -.0040), (.0042, .0026)]
        dark.cap([(CALL_X + a, face - .0032 - .0045, z + b) for a, b in tri], tri)
    for s in (-1, 1):                # one small screw above, one below
        ring(fittings, CALL_X, CALL_Z + s * .070, face - .0032, .0032, [(1, 0, 0), (.9, .0010, 1), (0, .0014, 0)], 12)

    # Floor numeral behind dark glass, in a brass bezel
    z = HIGH + .0045 + FRAME / 2
    plate(fittings, 0, z, .120, .076, face, .0040, .008)
    q = kit.outline(-.052, .052, z - .030, z + .030, (.004,) * 4, 4, like=(1,) * 4)[0]
    dark.cap(np.column_stack([q[:, 0], np.full(len(q), face - .0042), q[:, 1]]), q)
    figure("1", .046, 0, z, face - .0045, coll, plain("glow_lift_numeral", (.02, .015, .01), .5, .8))

    stone.make("lift_surround", coll, [kit.hm.load("marble_green")["marble_green"]], 40)
    brass = [calm_brass()] * 2
    doors.make("metal_lift_leaves", coll, brass, 50)
    fittings.make("metal_lift_fittings", coll, brass, 40)
    dark.make("lift_dark_parts", coll, [plain("lift_dark_glass", (.012, .010, .008), .22)], 40, weigh=False)


if __name__ == "__main__":
    kit.start(OUT)
    c = kit.collection("lift_doors", f"Lift doors, opening {WIDE} x {HIGH} m, surround {FRAME} m wide. Origin: middle, on the wall line, at the floor. Front faces -Y.")
    build(c)
    kit.finish(OUT, [c])
