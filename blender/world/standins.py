"""Plain shapes that hold a prop's place until the prop itself is made. Nothing here is meant to be looked at closely."""
import bpy
import numpy as np

import finishes
from meshkit import Builder


def _coll(name):
    return bpy.data.collections.new("standin_" + name)


def _lathe(coll, name, profile, material, n=40, smooth=True):
    a = np.linspace(0, 2 * np.pi, n + 1)
    b = Builder(name, finishes.get(material))
    pts = [[(r * np.cos(t), r * np.sin(t), z) for t in a] for r, z in profile]
    from meshkit import Chart
    ch = Chart(.3, .3)
    uv = [[(t * .1, z) for t in a] for _, z in profile]
    b.grid(pts, uv, ch, uv, smooth)
    return b.make(coll)


def shade_material():
    m = bpy.data.materials.get("standin_shade")
    if m:
        return m
    m, nt, out = finishes._new("standin_shade")
    d, t, x = (nt.nodes.new("ShaderNodeBsdf" + k) for k in ("Diffuse", "Translucent", "Diffuse"))
    mix = nt.nodes.new("ShaderNodeMixShader")
    d.inputs[0].default_value = t.inputs[0].default_value = (.80, .70, .55, 1)
    mix.inputs[0].default_value = .5
    nt.nodes.remove(x)
    for a, b in ((d.outputs[0], mix.inputs[1]), (t.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
        nt.links.new(a, b)
    return m


def door(variant):
    c, b, k = _coll(f"door_{variant}"), Builder(f"door_{variant}", finishes.get("walnut_veneer")), Builder(f"door_frame_{variant}", finishes.get("walnut_solid"))
    b.box((-.472, .03, .004), (.472, .09, 2.197), bevel=.002)
    for x0, x1, z0, z1, g in ((-.65, -.475, 0, 2.42, 2), (.475, .65, 0, 2.42, 2), (-.475, .475, 2.2, 2.42, 0)):
        k.box((x0, 0, z0), (x1, .2, z1), grain=g, bevel=.002)
    m = Builder(f"metal_door_{variant}", finishes.get("brass_aged"))
    m.box((-.055, .024, 1.515), (.055, .031, 1.585), bevel=.001)
    m.box((-.435, .020, .93), (-.385, .031, 1.13), bevel=.002)
    m.box((-.425, -.045, 1.02), (-.29, -.030, 1.035), grain=0, bevel=.003)
    for q in (b, k, m):
        q.make(c)
    return c


def sconce(_):
    c = _coll("sconce")
    b = Builder("metal_sconce", finishes.get("brass_aged"))
    b.box((-.022, -.008, -.17), (.022, 0, .10), bevel=.002)
    b.box((-.006, -.07, -.10), (.006, -.004, -.088), grain=1, bevel=.002)
    b.make(c)
    s = _lathe(c, "sconce_shade", [(.062, -.05), (.045, .13)], "void")
    s.data.materials[0] = shade_material()
    s.location = (0, -.068, 0)
    return c


def tag_panel(_):
    c = _coll("tag_panel")
    b = Builder("tag_plate", finishes.get("plaster_ivory"))
    b.box((-.13, -.0195, -.13), (.13, 0, .13))
    m = Builder("metal_tag_frame", finishes.get("brass_aged"))
    for lo, hi in (((-.14, -.025, -.14), (-.13, .008, .14)), ((.13, -.025, -.14), (.14, .008, .14)),
                   ((-.13, -.025, -.14), (.13, .008, -.13)), ((-.13, -.025, .13), (.13, .008, .14))):
        m.box(lo, hi, bevel=.0015)
    m.box((-.08, -.075, .226), (.08, -.060, .240), grain=0, bevel=.003)
    m.box((-.006, -.066, .229), (.006, 0, .237), grain=1, bevel=.002)
    m.box((-.02, -.004, .212), (.02, .008, .254), bevel=.001)
    b.make(c), m.make(c)
    return c


def cabinet(_):
    c, b, t = _coll("cabinet"), Builder("cabinet_body", finishes.get("walnut_veneer")), Builder("cabinet_top", finishes.get("marble_green"))
    b.box((-.59, -.37, .09), (.59, 0, .825), bevel=.002)
    b.box((-.57, -.34, 0), (.57, 0, .09), grain=0)
    t.box((-.6, -.38, .825), (.6, 0, .85), grain=0, bevel=.003)
    b.make(c), t.make(c)
    return c


def lamps(_):
    c = _coll("lamp")
    _lathe(c, "metal_lamp", [(0, 0), (.075, 0), (.078, .008), (.07, .018), (.014, .03), (.011, .06), (.011, .36)], "brass_aged")
    s = _lathe(c, "lamp_shade", [(.16, .27), (.11, .47)], "void")
    s.data.materials[0] = shade_material()
    return c


def art_frames(variant):
    wide = str(variant).startswith(("landscape", "wide", "pair"))
    w, h = (.80, .56) if wide else (.50, .68)
    c = _coll(f"art_{'w' if wide else 'p'}")
    f, p = Builder("art_frame", finishes.get("walnut_solid")), Builder("art_paper", finishes.get("plaster_ivory"))
    t = .028
    for lo, hi, g in (((-w / 2, -.03, -h / 2), (-w / 2 + t, 0, h / 2), 2), ((w / 2 - t, -.03, -h / 2), (w / 2, 0, h / 2), 2),
                      ((-w / 2 + t, -.03, -h / 2), (w / 2 - t, 0, -h / 2 + t), 0), ((-w / 2 + t, -.03, h / 2 - t), (w / 2 - t, 0, h / 2), 0)):
        f.box(lo, hi, grain=g, bevel=.002)
    p.box((-w / 2 + t, -.018, -h / 2 + t), (w / 2 - t, -.002, h / 2 - t), faces="y")
    f.make(c), p.make(c)
    return c


def recessed_spot(_):
    c = _coll("spot")
    _lathe(c, "metal_spot_ring", [(.0425, 0), (.0425, -.002), (.0415, -.003), (.034, -.003), (.0335, .002), (.0335, .02)], "brass_aged")
    _lathe(c, "spot_baffle", [(.0335, .02), (.026, .045), (0, .045)][::1], "void")
    return c


def smoke_detector(_):
    c = _coll("detector")
    _lathe(c, "detector", [(0, -.038), (.028, -.038), (.040, -.030), (.048, -.014), (.050, 0)], "plaster_ivory")
    return c


def sprinkler(_):
    c = _coll("sprinkler")
    _lathe(c, "metal_sprinkler", [(0, -.006), (.026, -.006), (.030, -.003), (.030, 0)], "brass_aged")
    return c


def lift_doors(_):
    c, b = _coll("lift"), Builder("metal_lift", finishes.get("brass_aged"))
    for lo, hi in (((-.62, -.015, 0), (-.5, .05, 2.32)), ((.5, -.015, 0), (.62, .05, 2.32)), ((-.5, -.015, 2.2), (.5, .05, 2.32)),
                   ((-.5, .02, 0), (-.001, .05, 2.2)), ((.001, .02, 0), (.5, .05, 2.2))):
        b.box(lo, hi, bevel=.002)
    b.make(c)
    return c


def niche_sculpture(_):
    c, b = _coll("niche"), Builder("niche_box", finishes.get("plaster_ivory"))
    w, h, d = .35, 1.10, .28
    b.quad((-w, d, 0), (w, d, 0), (w, d, h), (-w, d, h), [(0, 0), (.7, 0), (.7, 1.1), (0, 1.1)])
    b.quad((-w, 0, 0), (-w, d, 0), (-w, d, h), (-w, 0, h), [(0, 0), (.28, 0), (.28, 1.1), (0, 1.1)])
    b.quad((w, d, 0), (w, 0, 0), (w, 0, h), (w, d, h), [(0, 0), (.28, 0), (.28, 1.1), (0, 1.1)])
    b.quad((-w, 0, 0), (w, 0, 0), (w, d, 0), (-w, d, 0), [(0, 0), (.7, 0), (.7, .28), (0, .28)])
    b.quad((-w, d, h), (w, d, h), (w, 0, h), (-w, 0, h), [(0, 0), (.7, 0), (.7, .28), (0, .28)])
    m = Builder("metal_niche_trim", finishes.get("brass_aged"))
    for lo, hi in (((-w - .006, -.004, -.006), (-w + .006, .004, h + .006)), ((w - .006, -.004, -.006), (w + .006, .004, h + .006)),
                   ((-w + .006, -.004, -.006), (w - .006, .004, .006)), ((-w + .006, -.004, h - .006), (w - .006, .004, h + .006))):
        m.box(lo, hi, bevel=.001)
    b.make(c), m.make(c)
    v = _lathe(c, "niche_vase", [(0, 0), (.07, 0), (.11, .12), (.13, .28), (.10, .42), (.05, .50), (.045, .56), (.06, .60)], "marble_green")
    v.location = (0, .14, 0)
    return c


MAKERS = {f.__name__: f for f in (door, sconce, tag_panel, cabinet, lamps, art_frames, recessed_spot, smoke_detector, sprinkler,
                                  lift_doors, niche_sculpture)}
