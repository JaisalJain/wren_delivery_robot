"""Room numbers cut into a brass plate: real grooves with a dark filling, from the outlines of the hotel's own typeface."""
import math

import bpy
import numpy as np
from mathutils import Vector
from mathutils.geometry import delaunay_2d_cdt, interpolate_bezier

from sizes import PLATE, ROOT

FONT = ROOT / "web/src/fonts/della-respira.woff2"
CUT, FILL = .0009, .00045           # depth of the groove, and how far the filling lies below the surface
WALL = .00012                       # slope of the groove's sides


def outlines(text, height, steps=5, spacing=1.06):
    """Closed outlines of a line of text, centred on 0, 0. height: that of a capital or figure."""
    font = bpy.data.fonts.load(str(FONT), check_existing=True)

    def raw(t):
        cu = bpy.data.curves.new("t", "FONT")
        cu.body, cu.font, cu.size, cu.space_character = t, font, 1.0, spacing
        ob = bpy.data.objects.new("t", cu)
        bpy.context.scene.collection.objects.link(ob)
        bpy.context.view_layer.update()
        done = ob.to_curve(bpy.context.evaluated_depsgraph_get())
        loops = []
        for s in done.splines:
            b, pts = s.bezier_points, []
            for i in range(len(b)):
                p, q = b[i], b[(i + 1) % len(b)]
                straight = (p.handle_right - p.co).cross(q.co - p.co).length < 1e-6 and (q.handle_left - q.co).cross(q.co - p.co).length < 1e-6
                pts += [Vector(c[:2]) for c in ([p.co] if straight else interpolate_bezier(p.co, p.handle_right, q.handle_left, q.co, steps + 1)[:-1])]
            loops.append(pts)
        ob.to_curve_clear()
        bpy.data.objects.remove(ob)
        bpy.data.curves.remove(cu)
        return loops
    k = height / max(p.y for lp in raw("1" if text[0].isdigit() else "L") for p in lp)
    loops = [[p * k for p in lp] for lp in raw(text)]
    x = [p.x for lp in loops for p in lp]
    y = 0, height
    c = Vector(((min(x) + max(x)) / 2, sum(y) / 2))
    clean = []
    for lp in loops:
        pts = [p - c for p in lp]
        pts = [p for i, p in enumerate(pts) if (p - pts[i - 1]).length > 2e-5]
        clean.append(pts)
    return clean


def area(lp):
    return sum(a.x * b.y - b.x * a.y for a, b in zip(lp, lp[1:] + lp[:1])) / 2


def grow(lp, d):
    """Moves an outline to its right-hand side by d."""
    out = []
    for i, p in enumerate(lp):
        a, b = (p - lp[i - 1]).normalized(), (lp[(i + 1) % len(lp)] - p).normalized()
        n = Vector((a.y + b.y, -a.x - b.x))
        n = n.normalized() / max(.4, math.sqrt(max(0, (1 + a.dot(b)) / 2))) if n.length > 1e-6 else Vector((a.y, -a.x))
        out.append(p + n * d)
    return out


def depth(lp, loops):
    """How many of the other outlines lie round this one."""
    p, n = lp[0], 0
    for q in loops:
        if q is not lp:
            inside = False
            for a, b in zip(q, q[1:] + q[:1]):
                if (a.y > p.y) != (b.y > p.y) and p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x:
                    inside = not inside
            n += inside
    return n


def cut_side(lp, loops):
    """1 when the stroke of the letter lies on the right-hand side of its outline, -1 when on the left."""
    return (-1 if area(lp) > 0 else 1) * (1 if depth(lp, loops) % 2 == 0 else -1)


def fill(loops):
    """Triangles of the area between outlines (holes stay open). Returns points and faces."""
    pts, faces = [], []
    for lp in loops:
        n = len(pts)
        pts += [Vector(p) for p in lp]
        faces.append(list(range(n, n + len(lp))))
    v, _, f, *_ = delaunay_2d_cdt(pts, [], faces, 2, 1e-7)      # 2: inside, with holes, by crossing count
    out = []
    for t in f:
        a = (v[t[1]] - v[t[0]]).cross(v[t[2]] - v[t[0]])
        out.append(tuple(t) if a > 0 else tuple(t)[::-1])
    got = sum((v[b] - v[a]).cross(v[c] - v[a]) for a, b, c in out) / 2
    want = sum(abs(area(q)) * (1 if depth(q, loops) % 2 == 0 else -1) for q in loops)
    if abs(got - want) > .02 * want:
        raise ValueError(f"area not filled properly: {got:.7f} instead of {want:.7f}")
    return v, out


def scooped(w, h, r, n=7):
    """Outline of a plate whose corners are hollowed, anticlockwise."""
    pts = []
    for sx, sy, a0 in ((1, 1, 270), (-1, 1, 360), (-1, -1, 90), (1, -1, 180)):
        for a in np.linspace(a0, a0 - 90, n):
            a = math.radians(a)
            pts.append(Vector((sx * w / 2 + r * math.cos(a), sy * h / 2 + r * math.sin(a))))
    return pts


def plate(part, ink, text, at, brass="brass_aged", dark="door_enamel"):
    """part takes the brass, ink the filling. at: middle of the plate's back; it faces -Y."""
    w, h, t = PLATE
    x0, y0, z0 = at
    height = .037 if text[0].isdigit() else .030
    W = lambda p, d: (x0 + p.x, y0 - t + d, z0 + p.y)           # d: below the front of the plate
    s = part.rng.uniform(0, 5)
    uv = lambda p: (p.y + s, p.x + s)
    outer = scooped(w, h, .0085)
    ring = lambda off, d: [W(p, d) for p in grow(outer, off)]
    # Edge: straight side, a rounded arris, then the face
    rows = [ring(0, t), ring(0, .0008), ring(-.00023, .00023), ring(-.0008, 0)]
    uvs = [[uv(p) for p in grow(outer, o)] for o in (.003, 0, -.0003, -.0008)]
    part.grid([r + r[:1] for r in rows], [u + u[:1] for u in uvs], brass)
    # A fine engraved line inside the edge
    line = [scooped(w - 2 * i, h - 2 * i, .0085 - (0 if i else 0)) for i in (.0042, .0046, .0050)]
    letters = outlines(text, height)
    border = [grow(outer, -.0008)]

    def face(loops, target, d, mat):
        v, f = fill(loops)
        for tri in f:
            target.face([W(v[i], d) for i in tri], [uv(v[i]) for i in tri], mat)
    face(border + [line[0]], part, 0, brass)
    a, b, c = line
    closed = lambda lp: lp + lp[:1]
    part.grid([[W(p, 0) for p in closed(a)], [W(p, .00028) for p in closed(b)], [W(p, 0) for p in closed(c)]],
              [[uv(p) for p in closed(q)] for q in (a, b, c)], brass)
    face([c] + letters, part, 0, brass)
    # Numerals: sloping sides down to a flat floor
    for lp in letters:
        right = cut_side(lp, letters)
        rows = [[W(p, 0) for p in closed(lp)], [W(p, CUT) for p in closed(grow(lp, right * WALL))]]
        part.grid(rows, [[uv(p) for p in closed(lp)]] * 2, brass, flip=right > 0)
    v, f = fill([grow(lp, cut_side(lp, letters) * WALL * FILL / CUT) for lp in letters])
    for tri in f:
        ink.face([W(v[i], FILL) for i in tri], [(v[i].x, v[i].y) for i in tri], dark)
