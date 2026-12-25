"""Surfaces of the sconce: turned, bent and cut brass, and the linen shade. Metres, z up, the wall at y = 0, front -Y.

The outside size comes from blender/world/props.yaml. Everything else is the design of the lamp and lives here.
Two levels of detail share every curve: `fine` for path-traced pictures, `live` for the real-time hotel.
"""
import math
import sys
from pathlib import Path

import bpy
import bmesh
import numpy as np

sys.path.append("/usr/lib/python3/dist-packages")          # Blender's own Python has no yaml; last, so that its numpy stays in use
import yaml  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "blender/props/materials_hard"))
FIT = yaml.safe_load((ROOT / "blender/world/props.yaml").read_text())["joins"]["sconce"]
WIDTH, HEIGHT, DEPTH = FIT["width"], FIT["height"], FIT["depth"]

LAMP_Y = -0.0700                    # the lamp's own axis, in front of the plaster
LIGHT_Z = 0.0480                    # middle of the bulb
PLATE_W = 0.0560
NUT_Z = HEIGHT / 2 - PLATE_W / 2    # fixing nuts sit at the centres of the plate's round ends
BOSS_Z, BEND = -0.1120, 0.0460      # where the arm leaves the plate, and the radius it bends at

# Shade: an oval cone. Half-widths at the bottom and top edges, before the hem is added
SHADE_Z = (-0.0350, 0.1550)
HEM, HEM_T = 0.0070, 0.0007         # turned-over edge: how deep, and how far it stands off the cloth
SHADE_A = (WIDTH / 2 - HEM_T - 0.0003, 0.0560)
SHADE_B = (0.0530, 0.0455)
CLOTH = 0.5                         # metres of cloth in one picture
LINING = .00035                     # the stiff paper the linen is glued to lies this far inside it

# Profiles: (radius or inset, height, True when the face up to the next point is a narrow bevel)
PLATE = [(0, 0, 0), (0, .0026, 1), (.0003, .0034, 1), (.0009, .0039, 0), (.0016, .0040, 0), (.0046, .0040, 0), (.0053, .0042, 0), (.0058, .0047, 0),
         (.0060, .0054, 1), (.0063, .0061, 1), (.0069, .0066, 0), (.0078, .0068, 0), (.0120, .00715, 0), (.0190, .00742, 0), (.0280, .0075, 0)]
BOSS = [(.0150, .0058, 0), (.0150, .0092, 1), (.0147, .0099, 1), (.0140, .0102, 0), (.0122, .0102, 0), (.0117, .0104, 0), (.0115, .0109, 0), (.0113, .0122, 0),
        (.0104, .0142, 0), (.0089, .0157, 0), (.0074, .0166, 0), (.0066, .0172, 1), (.0065, .0177, 0), (.0070, .0180, 1), (.0073, .0186, 1), (.0070, .0192, 0),
        (.0062, .0195, 0), (.0046, .0195, 0)]
NUT = [(.0056, .0060, 0), (.0056, .0080, 1), (.0054, .0084, 1), (.0050, .0086, 0), (.0043, .0086, 0), (.0041, .0088, 0), (.0041, .0101, 0), (.0038, .0114, 0),
       (.0030, .0125, 0), (.0018, .0131, 0), (.0000, .0133, 0)]
CUP = [(.0036, -.0690, 0), (.0056, -.0688, 0), (.0063, -.0680, 1), (.0063, -.0672, 1), (.0056, -.0664, 0), (.0045, -.0660, 0), (.0042, -.0650, 0), (.0044, -.0630, 0),
       (.0056, -.0602, 0), (.0078, -.0578, 0), (.0105, -.0561, 0), (.0140, -.0546, 0), (.0172, -.0527, 0), (.0190, -.0505, 1), (.0194, -.0493, 1),
       (.0191, -.0487, 1), (.0184, -.0489, 0), (.0168, -.0508, 0), (.0140, -.0524, 0), (.0123, -.0528, 0), (.0119, -.0525, 0), (.0118, -.0518, 0),
       (.0118, -.0290, 1), (.0123, -.0285, 0), (.0140, -.0283, 1), (.0144, -.0278, 0), (.0144, -.0252, 1), (.0140, -.0247, 0), (.0123, -.0245, 1), (.0118, -.0240, 0),
       (.0118, -.0020, 1), (.0114, -.0009, 1), (.0104, -.0004, 0), (.0084, -.0004, 0), (.0082, -.0020, 0)]
BULB = [(.0076, -.0022), (.0077, .0030), (.0084, .0080), (.0105, .0150), (.0136, .0220), (.0161, .0290), (.0173, .0350), (.0175, .0400), (.0171, .0460), (.0159, .0540),
        (.0140, .0630), (.0117, .0720), (.0092, .0800), (.0067, .0865), (.0044, .0910), (.0021, .0934), (.0000, .0940)]


def smooth(profile, times):
    """Rounds a profile with a Catmull-Rom curve through its points; bevel flags stay with their piece."""
    p = np.array([q[:2] for q in profile], float)
    flags = [q[2] if len(q) > 2 else 0 for q in profile]
    out = []
    for i in range(len(p) - 1):
        a, b = p[max(i - 1, 0)], p[i]
        c, d = p[i + 1], p[min(i + 2, len(p) - 1)]
        la, lb, lc = (max(np.linalg.norm(v), 1e-9) for v in (b - a, c - b, d - c))
        # tangents scaled to the shorter neighbour, so long flats stay flat and small rounds stay round
        m0 = (c - a) / (la + lb) * min(la, lb) if i else (c - b)
        m1 = (d - b) / (lb + lc) * min(lb, lc) if i < len(p) - 2 else (c - b)
        for k in range(times):
            t = k / times
            q = (2 * t**3 - 3 * t**2 + 1) * b + (t**3 - 2 * t**2 + t) * m0 + (-2 * t**3 + 3 * t**2) * c + (t**3 - t**2) * m1
            out.append((max(q[0], 0.0), q[1], flags[i]))
    out.append((*p[-1], 0))
    return out


class Skin:
    """Collects rings of points into one mesh, with UVs in metres (or any scale given)."""

    def __init__(self):
        self.v, self.f, self.uv, self.mat, self.n = [], [], [], [], 0

    def rings(self, pts, uv, flags=None, closed=True):
        """pts [rows][columns][3]. Faces look towards (column direction) x (row direction). uv has one column more if closed.
        flags: material number for each row of faces."""
        pts, uv = np.asarray(pts, float), np.asarray(uv, float)
        r, c = pts.shape[:2]
        base = self.n
        self.v.append(pts.reshape(-1, 3))
        self.n += r * c
        for i in range(r - 1):
            for j in range(c if closed else c - 1):
                k = (j + 1) % c
                self.f.append([base + i * c + j, base + i * c + k, base + (i + 1) * c + k, base + (i + 1) * c + j])
                self.uv += [uv[i, j], uv[i, j + 1], uv[i + 1, j + 1], uv[i + 1, j]]
                self.mat.append(int(flags[i]) if flags else 0)

    def mesh(self, name, sharp=38.0, merge=1e-6):
        me = bpy.data.meshes.new(name)
        me.from_pydata(np.concatenate(self.v).tolist(), [], self.f)
        layer = me.uv_layers.new(name="UVMap")
        layer.data.foreach_set("uv", np.asarray(self.uv, np.float32).ravel())
        me.polygons.foreach_set("material_index", self.mat)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=merge)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-7)
        for f in bm.faces:
            f.smooth = True
        for e in bm.edges:
            e.smooth = not (len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(sharp))
        bm.to_mesh(me)
        bm.free()
        return me


def frame(axis, at):
    """Turns (radius cos, radius sin, height) into the room: axis 'z' upwards, axis 'y' out of the wall."""
    at = np.array(at, float)
    if axis == "z":
        return lambda x, y, h: at + np.stack([x, y, h], -1)
    return lambda x, y, h: at + np.stack([x, -h, y], -1)


def turned(skin, profile, n, place, offset=(0, 0), start=0.0):
    """A turned part. The faint tool marks of the brass follow V, so V runs round the piece."""
    th = start + np.arange(n) * 2 * math.pi / n
    r = np.array([p[0] for p in profile])
    h = np.array([p[1] for p in profile])
    pts = np.stack([place(ri * np.cos(th), ri * np.sin(th), np.full(n, hi)) for ri, hi in zip(r, h)])
    along = np.concatenate([[0], np.cumsum(np.hypot(np.diff(r), np.diff(h)))])
    around = np.linspace(0, 2 * math.pi * r.max(), n + 1)
    uv = np.stack(np.meshgrid(along, around, indexing="ij"), -1) + np.array(offset)
    skin.rings(pts, uv, [p[2] if len(p) > 2 else 0 for p in profile])


def plate(skin, profile, arc, offset=(0, 0)):
    """The back plate: a slot shape whose edge follows a profile of (inset, height)."""
    R, straight = PLATE_W / 2, HEIGHT / 2 - PLATE_W / 2
    a = np.linspace(0, math.pi, arc + 1)
    th = np.concatenate([a, a + math.pi])
    cz = np.concatenate([np.full(arc + 1, straight), np.full(arc + 1, -straight)])
    pts, uv = [], []
    for inset, h, *_ in profile:
        r = max(R - inset, 0.0)
        x, z = r * np.cos(th), cz + r * np.sin(th)
        pts.append(np.stack([x, np.full_like(x, -h), z], -1))
        q = np.stack([x * (1 + h / R), z * (1 + h / HEIGHT)], -1)
        uv.append(np.concatenate([q, q[:1]]) + np.array(offset))
    skin.rings(pts, uv, [p[2] for p in profile])


def tube(skin, path, radii, n, offset=(0, 0), side=(1, 0, 0)):
    """A bent rod along a flat path. V follows its length."""
    path, side = np.asarray(path, float), np.asarray(side, float)
    t = np.gradient(path, axis=0)
    t /= np.linalg.norm(t, axis=1)[:, None]
    other = np.cross(t, side)
    ph = np.arange(n) * 2 * math.pi / n
    pts = path[:, None] + np.asarray(radii)[:, None, None] * (np.cos(ph)[None, :, None] * side + np.sin(ph)[None, :, None] * other[:, None])
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    u = np.linspace(0, 2 * math.pi * np.max(radii), n + 1)
    skin.rings(pts, np.stack(np.broadcast_arrays(u[None], s[:, None]), -1) + np.array(offset))


def arm_path(steps):
    straight = np.array([[0, y, BOSS_Z] for y in np.linspace(-.0170, LAMP_Y + BEND, 3)])[:-1]
    a = np.linspace(0, math.pi / 2, steps + 1)
    bend = np.stack([0 * a, LAMP_Y + BEND - BEND * np.sin(a), BOSS_Z + BEND - BEND * np.cos(a)], -1)
    return np.concatenate([straight, bend, [[0, LAMP_Y, BOSS_Z + BEND + .0015]]])


def oval(z, off, th, wobble=0.0):
    """Points on the shade at height z, `off` metres outside the cloth. Hand-made: it wanders by a fraction of a millimetre."""
    k = (np.asarray(z) - SHADE_Z[0]) / (SHADE_Z[1] - SHADE_Z[0])
    a, b = (s[0] + (s[1] - s[0]) * k for s in (SHADE_A, SHADE_B))
    nx, ny = np.cos(th) / a, np.sin(th) / b
    ln = np.hypot(nx, ny)
    w = off + wobble * (.45 * np.sin(2 * th + 1.1 + 2 * k) + .3 * np.sin(3 * th - .7 - 3 * k) + .25 * np.sin(5 * th + 4 * k)) if wobble else off
    return np.stack([a * np.cos(th) + w * nx / ln, LAMP_Y + b * np.sin(th) + w * ny / ln, np.broadcast_to(z, np.shape(th)).astype(float)], -1)


def _around():
    a, b = (SHADE_A[0] + SHADE_A[1]) / 2, (SHADE_B[0] + SHADE_B[1]) / 2
    h = ((a - b) / (a + b)) ** 2
    return math.pi * (a + b) * (1 + 3 * h / (10 + math.sqrt(4 - 3 * h)))


AROUND = _around()
BACK = math.pi / 2                  # the seam of the shade looks at the wall
FOLD = [(.00012, .0070), (.00045, .0068), (.0007, .0063), (.0007, .0040), (.0007, .0012), (.00062, .0005), (.00038, .0001), (0, 0),
        (-.00038, .0001), (-.00062, .0005), (-.0007, .0012), (-.0007, .0035), (-.0007, .0048), (-.00045, .0053), (-.00012, .0055)]


def shade_fine(skin, n=288, rows=60, wobble=.00035, cut=(0, 0)):
    """One layer of linen on a paper lining, a hem folded over each edge and a lapped seam at the back. Each layer is a
    real sheet, so light has to pass three more of them at the hems and one at the seam, which is why those look darker when
    it is lit. Materials: 0 linen, 1 lining. cut: where on the roll the cloth is cut, in pictures."""
    th = BACK + np.arange(n) * 2 * math.pi / n
    u = cut[0] + np.linspace(0, AROUND / CLOTH, n + 1)
    zs = np.linspace(SHADE_Z[0] + .0006, SHADE_Z[1] - .0006, rows)
    skin.rings([oval(z, 0, th, wobble) for z in zs], [[(q, cut[1] + (z - SHADE_Z[0]) / CLOTH) for q in u] for z in zs])
    zs = np.linspace(SHADE_Z[1] - .0009, SHADE_Z[0] + .0009, rows)                   # downwards, so it faces the bulb
    skin.rings([oval(z, -LINING, th, wobble) for z in zs], [[(q, z / CLOTH) for q in u] for z in zs], [1] * rows)
    for low in (True, False):
        edge, sign = (SHADE_Z[0], 1) if low else (SHADE_Z[1], -1)
        fold = FOLD[::-1] if low else FOLD
        pts, uv = [], []
        run = np.concatenate([[0], np.cumsum([math.dist(p, q) for p, q in zip(fold, fold[1:])])])
        uneven = 1 + .035 * np.sin(3 * th + (1 if low else 2.2)) + .03 * np.sin(7 * th)
        for (off, s), l in zip(fold, run):
            z = edge + sign * s * uneven
            pts.append(oval(z, off, th, wobble))
            uv.append([(q + (.31 if low else .67), l / CLOTH + (.13 if low else .55)) for q in u])
        skin.rings(pts, uv)
    lap = BACK + np.linspace(-.075, .075, 9)
    lz = np.linspace(SHADE_Z[0] + .0072, SHADE_Z[1] - .0072, rows)
    skin.rings([oval(z, .0003 * (1 - .5 * abs(lap - BACK) / .075), lap, wobble) for z in lz],
               [[(.8 + (q - BACK) * AROUND / (2 * math.pi) / CLOTH, z / CLOTH + .4) for q in lap] for z in lz], closed=False)


SPLIT = 0.20                         # the picture of the lit shade: inside below this line, outside above it


def shade_live(skin, n=72):
    """Closed shell of the same outline with one picture wrapped round it: U once round from the back, V down the
    inside and then up the outside."""
    th = BACK + np.arange(n) * 2 * math.pi / n
    z0, z1, h = SHADE_Z[0], SHADE_Z[1], HEM_T
    out = [(0, z0), (h * .85, z0 + .0004), (h, z0 + .0012), (h, z0 + .0063), (.0001, z0 + .0070), (.0001, z1 - .0070), (h, z1 - .0063),
           (h, z1 - .0012), (h * .85, z1 - .0004), (0, z1)]
    inn = [(0, z0), (-h, z0 + .0010), (-h, z0 + .0050), (-.0002, z0 + .0055), (-.0002, z1 - .0055), (-h, z1 - .0050), (-h, z1 - .0010), (0, z1)]
    u = np.linspace(0, 1, n + 1)
    for prof, lo, hi, order in ((out, SPLIT + .004, .998, 1), (inn, .002, SPLIT - .004, -1)):
        p = prof[::order]
        rise = np.array([(z - z0) / (z1 - z0) for _, z in p]) if order == 1 else np.array([(z1 - z) / (z1 - z0) for _, z in p])
        skin.rings([oval(z, off, th) for off, z in p], [[(q, lo + (hi - lo) * k) for q in u] for k in rise])


def brass(live):
    """Plate, two nuts, boss, arm, cup with lampholder, and the four-armed carrier that holds the shade."""
    s = Skin()
    t = 1 if live else 4
    prof = lambda p, drop=(): smooth([q for i, q in enumerate(p) if not (live and i in drop)], t)
    plate(s, prof(PLATE, (4, 6, 12)), 12 if live else 48, (.31, .22))
    for i, z in enumerate((NUT_Z, -NUT_Z)):
        turned(s, prof(NUT, (3, 5, 9)), 14 if live else 48, frame("y", (0, 0, z)), (.05 + .2 * i, .40))
    turned(s, prof(BOSS, (3, 5, 7, 12, 13)), 28 if live else 96, frame("y", (0, 0, BOSS_Z)), (.50, .11))
    path = arm_path(12 if live else 56)
    tube(s, path, np.linspace(.0049, .0039, len(path)), 14 if live else 48, (.12, .05))
    turned(s, prof(CUP, (1, 4, 7, 12, 16, 19, 20, 23, 24, 27, 28, 32)), 28 if live else 96, frame("z", (0, LAMP_Y, 0)), (.22, .33))
    for i, deg in enumerate((38, 142, 218, 322)):
        a = math.radians(deg)
        end = oval(SHADE_Z[0] + .0060, -.0004, np.array([a]))[0]
        d = np.array([end[0], end[1] - LAMP_Y])
        reach = np.linalg.norm(d)
        d /= reach
        q = np.linspace(0, 1, 5 if live else 24)
        rad = .0135 + (reach - .0135) * q
        z = -.0265 + (end[2] + .0265) * (3 * q**2 - 2 * q**3)
        tube(s, np.stack([d[0] * rad, LAMP_Y + d[1] * rad, z], -1), np.full(len(q), .0009), 5 if live else 16, (.4 + .03 * i, .6),
             side=(-d[1], d[0], 0))
    return s


def bulb(live):
    s = Skin()
    p = [(r, z, 0) for r, z in BULB]
    turned(s, p[::2] if live else smooth(p, 3), 20 if live else 64, frame("z", (0, LAMP_Y, 0)))
    return s
