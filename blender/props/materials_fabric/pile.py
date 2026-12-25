"""Real pile: squares of tufts, 0.2 m wide, laid side by side to make the runner and the rug for close pictures.

Each square is one Curves object. The strands lean the same way everywhere, as woven pile does, and squares on an outside edge
let their outermost tufts fall over the binding. Colour comes from where the square lies in the whole carpet, which is stored on
the object as `patch`, so squares share their geometry.
"""
import math

import bpy
import numpy as np

import fabrics
from draw_sizes import HAIR, LINE
from fabrics import Graph, image, srgb

CELL = 0.2


def tufts(name, pitch_n, strands, height, radius, spread, lean, edges="", seed=0, clump=0.33, limit=(CELL, CELL)):
    """One square of pile. edges: any of N E S W where the carpet ends. limit: where it ends, for a last square cut short.
    z = 0 is the top of the pile."""
    rng = np.random.default_rng(seed)
    p = CELL / pitch_n
    gx, gy = np.meshgrid(np.arange(pitch_n), np.arange(pitch_n))
    root = np.stack([(gx.ravel() + 0.5) * p, (gy.ravel() + 0.5) * p], -1)
    centre = root.copy()
    root += rng.normal(0, 0.11 * p, root.shape)
    inside = (centre[:, 0] < limit[0]) & (centre[:, 1] < limit[1])
    root, centre = root[inside], centre[inside]
    n = len(root)
    # each tuft leans a little its own way round the common lie of the pile
    tl = np.array(lean) + rng.normal(0, 0.10, (n, 2)) * height
    th = height * (1 + rng.normal(0, 0.030, n))
    k = strands
    a = rng.uniform(0, 2 * np.pi, (n, k))
    q = np.sqrt(rng.uniform(0, 1, (n, k)))
    off = np.stack([np.cos(a) * q, np.sin(a) * q], -1)
    base = root[:, None] + off * p * clump * 0.55
    tip = root[:, None] + tl[:, None] + off * p * spread + rng.normal(0, 0.06 * p, (n, k, 2))
    h = th[:, None] * (1 - 0.10 * q ** 2 + rng.normal(0, 0.020, (n, k)))
    d = np.full(n, 9.0)
    push = np.zeros((n, 2))
    for e in edges:
        dist, out = {"W": (root[:, 0], (-1, 0)), "E": (limit[0] - root[:, 0], (1, 0)), "S": (root[:, 1], (0, -1)), "N": (limit[1] - root[:, 1], (0, 1))}[e]
        f = np.clip(1 - dist / 0.010, 0, 1) ** 1.5
        push += f[:, None] * np.array(out)
        d = np.minimum(d, dist)
    f = np.clip(1 - d / 0.010, 0, 1) ** 1.5
    tip += (push * height * 0.55)[:, None]
    h *= (1 - 0.30 * f)[:, None]
    ts = np.array([0.0, 0.38, 0.74, 1.0])
    pts = np.empty((n, k, 4, 3), np.float32)
    bend = ts ** 1.5
    pts[..., :2] = base[:, :, None] * (1 - bend)[None, None, :, None] + tip[:, :, None] * bend[None, None, :, None]
    pts[..., 2] = h[:, :, None] * ts[None, None] - height
    m = n * k
    cu = bpy.data.hair_curves.new(name)
    cu.add_curves([4] * m)
    cu.position_data.foreach_set("vector", pts.reshape(-1))
    r = cu.attributes.get("radius") or cu.attributes.new("radius", "FLOAT", "POINT")
    rad = (radius * rng.uniform(0.8, 1.2, m))[:, None] * np.array([0.8, 1.0, 1.0, 0.75])
    r.data.foreach_set("value", rad.astype(np.float32).ravel())
    t = cu.attributes.new("tone", "FLOAT", "CURVE")
    t.data.foreach_set("value", (np.repeat(rng.normal(0, 1, n), k) * 0.75 + rng.normal(0, 0.65, m)).astype(np.float32))
    # which of the yarn's shades each strand is: 0..1, mostly alike within a tuft
    he = np.where(rng.random((n, k)) < 0.62, rng.random((n, 1)), rng.random((n, k)))
    sh = cu.attributes.new("shade", "FLOAT", "CURVE")
    sh.data.foreach_set("value", he.astype(np.float32).ravel())
    ro = cu.attributes.new("knot", "FLOAT2", "CURVE")
    ro.data.foreach_set("vector", np.repeat(centre, k, 0).astype(np.float32).ravel())
    cu["edges"] = edges
    return cu


def _spot(g):
    """Carpet coordinates in metres of the knot being shaded."""
    a = g.n("ShaderNodeAttribute", attribute_type="GEOMETRY", attribute_name="knot")
    b = g.n("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name="patch")
    s = g.n("ShaderNodeVectorMath", operation="ADD")
    g.t.links.new(a.outputs["Vector"], s.inputs[0])
    g.t.links.new(b.outputs["Vector"], s.inputs[1])
    return s.outputs[0]


# Gaps between strands swallow light, so the yarn is paler than the finished carpet. Measured with bake_pile.py.
# The green is a heather, spun from five dyed wools: (share, colour). From a few steps away they mix to the hotel's bottle green.
YARN = dict(green=((0.42, (0.0137, 0.0423, 0.0296)), (0.24, (0.0080, 0.0235, 0.0180)), (0.16, (0.0150, 0.0520, 0.0470)),
                   (0.12, (0.0290, 0.0500, 0.0210)), (0.06, (0.0480, 0.0900, 0.0600))),
            ochre=((0.55, (0.485, 0.254, 0.048)), (0.25, (0.340, 0.165, 0.028)), (0.20, (0.560, 0.330, 0.090))))
LIFT = dict(green=(3.0, 3.0, 3.0), ochre=(1.55, 1.65, 2.0))
RUG_LIFT = 0.62


def heather(g, which):
    """Colour of each strand, picked from the yarn's wools."""
    r = g.n("ShaderNodeValToRGB", ins={0: g.n("ShaderNodeAttribute", attribute_type="GEOMETRY", attribute_name="shade").outputs["Fac"]})
    r.color_ramp.interpolation = "CONSTANT"
    at, el = 0.0, r.color_ramp.elements
    for i, (share, col) in enumerate(YARN[which]):
        e = el[0] if i == 0 else (el[1] if i == 1 else el.new(at))
        e.position, e.color = at, tuple(min(c * k, 1) for c, k in zip(col, LIFT[which])) + (1,)
        at += share
    return r.outputs[0]


def _wool(g, col, tone=0.10, sheen=0.25, tint="#FFFFFF", slow_scale=1.1, bake=False):
    at = _spot(g)
    t = g.n("ShaderNodeAttribute", attribute_type="GEOMETRY", attribute_name="tone").outputs["Fac"]
    k = g.math("ADD", g.math("MULTIPLY", t, tone), 1.0)
    if not bake:                                            # the picture has to repeat, so nothing slow goes into it
        k = g.math("MULTIPLY", k, g.ramp(g.noise(slow_scale, 4, at), 0.25, 0.75, 0.93, 1.07))
    # wool gets paler where it is cut, darker down in the pile
    hi = g.n("ShaderNodeHairInfo").outputs["Intercept"]
    k = g.math("MULTIPLY", k, g.ramp(hi, 0.35, 1.0, 0.80, 1.08))
    c = g.scale_colour(col, k)
    p = g.n("ShaderNodeBsdfPrincipled", ins={"Base Color": c, "Roughness": 0.72, "Specular IOR Level": 0.0 if bake else 0.20, "Sheen Weight": 0.0 if bake else sheen,
            "Sheen Roughness": 0.4, "Sheen Tint": srgb(tint)})
    tr = g.n("ShaderNodeBsdfTranslucent", ins={"Color": c})
    m = g.n("ShaderNodeMixShader", ins={0: 0.16, 1: p.outputs[0], 2: tr.outputs[0]})
    return g.end(m.outputs[0])


def runner_material(name, out, line, hair, bake=False):
    """out: the outline as limits w, e, s, n and the inside corner ix, iy (1e6 where there is none).
    Lines keep their distance from the outline and mitre at the turn."""
    g = Graph(name)
    s = g.n("ShaderNodeSeparateXYZ", ins={0: _spot(g)})
    x, y = s.outputs[0], s.outputs[1]
    lo = lambda a, b: g.math("MINIMUM", a, b)
    sub = lambda a, b: g.math("SUBTRACT", a, b)
    west, east, south, north = sub(x, out["w"]), sub(out["e"], x), sub(y, out["s"]), sub(out["n"], y)
    inner = g.math("MAXIMUM", sub(out["iy"], y), sub(x, out["ix"]))
    d = lo(lo(lo(south, east), lo(west, north)), inner)
    band = lambda b: g.math("MULTIPLY", g.math("GREATER_THAN", d, b[0]), g.math("LESS_THAN", d, b[1]))
    on = g.math("MAXIMUM", band(line), band(hair))
    return _wool(g, g.mix_colour(on, heather(g, "green"), heather(g, "ochre")), 0.11, 0.25, "#A9C4B4", 0.9, bake)


def rug_material(name, size, bake=False):
    g = Graph(name)
    v = g.n("ShaderNodeVectorMath", operation="DIVIDE")
    g.t.links.new(_spot(g), v.inputs[0])
    v.inputs[1].default_value = (size[0], size[1], 1)
    t = g.n("ShaderNodeTexImage", image=image("rug_knots.png"), interpolation="Closest", extension="EXTEND")
    g.t.links.new(v.outputs[0], t.inputs[0])
    lift = g.n("ShaderNodeGamma", ins={0: t.outputs[0], 1: RUG_LIFT})
    return _wool(g, lift.outputs[0], 0.06, 0.22, "#F0E6CF", 1.4, bake)


def runner_square(name, edges, seed, limit=(CELL, CELL)):
    """Runner pile: 3 mm between tufts, 7 mm tall, leaning gently along the corridor."""
    return tufts(name, 67, 34, 0.0070, 0.00023, 0.74, (0.0012, 0.0005), edges, seed, limit=limit)


def rug_square(name, edges, seed):
    """Rug pile: a knot every 2 mm, clipped to 5.5 mm."""
    return tufts(name, 100, 16, 0.0055, 0.00019, 0.70, (0.0012, 0.0002), edges, seed)


def lay(coll, make, material, cells, origin, variants=4, seed=0, z=0.0, prefix="pile", wrap=None):
    """Put a square at every cell. cells: list of (i, j, edges). origin: position of cell 0, 0 in the carpet's coordinates.
    wrap: (columns, rows) after which squares and their colours start again, for pictures that repeat."""
    pick = np.random.default_rng(seed).integers(variants, size=(997,))
    made = {}
    for i, j, e in cells:
        ci, cj = (i % wrap[0], j % wrap[1]) if wrap else (i, j)
        v = int(pick[(ci * 37 + cj * 101) % 997]) if not e else 0
        key = (e, v)
        if key not in made:
            cu = make(f"{prefix}_{e or 'field'}_{v}", e, seed * 100 + len(made))
            cu.materials.append(material)
            made[key] = cu
        o = bpy.data.objects.new(f"{prefix}_{i:03d}_{j:03d}", made[key])
        o.location = (origin[0] + i * CELL, origin[1] + j * CELL, z)
        o["patch"] = (origin[0] + ci * CELL, origin[1] + cj * CELL, 0.0)
        coll.objects.link(o)
    return made


def lay_runner(coll, near=None, reach=2.5, name="fabric_runner_pile"):
    """The corridor runner as modelled pile, for pictures taken close to the floor. In layout coordinates, pile top at z = 0.
    near: leave out every square further than `reach` metres from this point (x, y); None lays the whole runner."""
    p = fabrics.runner_plan()
    h, cx, cy, x0, y1 = p["h"], p["cx"], p["cy"], p["x0"], p["y1"]
    m = bpy.data.materials.get(name) or runner_material(name, dict(w=x0, e=cx + h, s=cy - h, n=y1, ix=cx - h, iy=cy + h), LINE, HAIR)
    pick, made, count = np.random.default_rng(5), {}, 0
    across = round(2 * h / CELL)
    for ox, oy, nx, ny, lx, ly in ((x0, cy - h, None, across, cx - h - x0, 2 * h), (cx - h, cy - h, across, None, 2 * h, y1 - cy + h)):
        wing = nx is not None
        nx, ny = nx or math.ceil(lx / CELL - 1e-6), ny or math.ceil(ly / CELL - 1e-6)
        for j in range(ny):
            for i in range(nx):
                x, y = ox + i * CELL, oy + j * CELL
                v = int(pick.integers(4))
                if near and math.hypot(x + CELL / 2 - near[0], y + CELL / 2 - near[1]) > reach:
                    continue
                lim = (round(min(CELL, lx - i * CELL), 4), round(min(CELL, ly - j * CELL), 4))
                e = ("S" if j == 0 else "") + ("N" if j == ny - 1 else "")
                e += ("E" if wing and i == nx - 1 else "") + ("W" if i == 0 and (not wing or j >= across) else "")
                if e or lim != (CELL, CELL):
                    v = 0
                key = (e, v, lim)
                if key not in made:
                    cu = runner_square(f"pile_{e or 'field'}_{len(made)}", e, 100 + len(made), lim)
                    cu.materials.append(m)
                    made[key] = cu
                o = bpy.data.objects.new(f"pile_{count:04d}", made[key])
                o.location, o["patch"] = (x, y, 0.0), (x, y, 0.0)
                coll.objects.link(o)
                count += 1
    print(f"PILE {count} squares, {len(made)} different")
    return m
