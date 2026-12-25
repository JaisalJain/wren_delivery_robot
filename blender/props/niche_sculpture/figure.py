"""The sculpture as a solid: two standing figures in cloaks, the taller one bent over the smaller, light passing between them.

Everything is a distance field on a grid (numpy only), so the two bodies melt into each other the way modelled clay does. `solid`
gives the field, `skin` turns it into a mesh of quads. Metres; origin in the middle of the foot, front faces -Y.
"""
import numpy as np

LOW, HIGH = np.array([-.150, -.080, -.006]), np.array([.155, .085, .560])

# Height, middle in x and y, half width, half depth, turn of the section in degrees
TALL = np.array([
    (-.02, -.064, .004, .070, .054, 0), (.00, -.064, .004, .069, .053, 0), (.05, -.071, .003, .059, .047, 4), (.12, -.077, .002, .051, .041, 9),
    (.20, -.076, .000, .046, .037, 13), (.28, -.068, -.002, .046, .035, 15), (.345, -.055, -.003, .049, .034, 16), (.385, -.045, -.004, .046, .031, 16),
    (.412, -.036, -.005, .034, .026, 16), (.434, -.029, -.007, .0205, .0200, 16), (.456, -.023, -.009, .0140, .0160, 16), (.500, -.013, -.013, .0110, .0130, 16)])
SMALL = np.array([
    (-.02, .063, -.002, .060, .049, 0), (.00, .063, -.002, .059, .048, 0), (.05, .069, -.003, .050, .042, -5), (.12, .072, -.004, .043, .037, -10),
    (.19, .067, -.005, .040, .033, -14), (.245, .058, -.006, .042, .031, -16), (.280, .050, -.007, .038, .028, -16), (.305, .043, -.008, .028, .024, -16),
    (.324, .037, -.009, .0175, .0175, -16), (.342, .032, -.010, .0125, .0145, -16), (.385, .025, -.013, .0100, .0120, -16)])
# Middle, half sizes, lean in degrees (towards +x)
HEADS = [((-.0095, -.0145, .5060), (.0190, .0250, .0350), 30), ((.0225, -.0135, .3910), (.0165, .0220, .0300), -20)]
ARM = [(-.070, .012, .372), (-.020, .030, .338), (.040, .033, .292), (.086, .016, .262)]        # the cloak laid round the smaller one


def smin(a, b, k):
    h = np.clip(.5 + .5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def _spline(z, table):
    """Smooth curves through the rows of a table, by their heights."""
    t, v = table[:, 0], table[:, 1:]
    d = np.diff(v, axis=0) / np.diff(t)[:, None]
    m = np.vstack([d[:1], (d[1:] + d[:-1]) / 2, d[-1:]])
    i = np.clip(np.searchsorted(t, z) - 1, 0, len(t) - 2)
    h = (t[i + 1] - t[i])[:, None]
    s = np.clip((z - t[i])[:, None] / h, 0, 1)
    return ((2 * s**3 - 3 * s**2 + 1) * v[i] + (s**3 - 2 * s**2 + s) * h * m[i] + (3 * s**2 - 2 * s**3) * v[i + 1] + (s**3 - s**2) * h * m[i + 1]).T


def smax(a, b, k):
    return -smin(-a, -b, k)


def _flats(f, x, y, z, planes, soft=.004, top=9.0):
    """Pares the body down to a few flat planes. plane: a point on it, its direction in degrees (0 faces +x, -90 the front), its tilt upwards.
    Above `top`, where the neck begins, they give way."""
    away = .13 * (np.hypot(z - top, .03) + z - top)
    for (px, py, pz), turn, up in planes:
        t, u = np.radians(turn), np.radians(up)
        f = smax(f, (x - px) * np.cos(t) * np.cos(u) + (y - py) * np.sin(t) * np.cos(u) + (z - pz) * np.sin(u) - away, soft)
    return f


def _noise(x, y, z, size, seed):
    """Soft bumps of about this size, between -1 and 1."""
    rng = np.random.default_rng(seed)
    n = np.ceil((HIGH - LOW) / size).astype(int) + 4
    table = rng.uniform(-1, 1, n).astype("f4")
    p = [((v - lo) / size + 1) for v, lo in zip((x, y, z), LOW)]
    i = [np.clip(np.floor(q).astype(int), 0, m - 2) for q, m in zip(p, n)]
    f = [q - np.floor(q) for q in p]
    f = [q * q * (3 - 2 * q) for q in f]
    out = 0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = (f[0] if dx else 1 - f[0]) * (f[1] if dy else 1 - f[1]) * (f[2] if dz else 1 - f[2])
                out = out + w * table[i[0] + dx, i[1] + dy, i[2] + dz]
    return out


def _body(x, y, z, table, folds):
    cx, cy, a, b, turn = _spline(z.ravel(), table)
    c, s = np.cos(np.radians(turn)), np.sin(np.radians(turn))
    px, py = (x - cx) * c + (y - cy) * s, -(x - cx) * s + (y - cy) * c
    r, th = np.hypot(px / a, py / b), np.arctan2(py / b, px / a)
    deep = np.interp(z.ravel(), [0, .06, .22, .34, .42], [1, .95, .55, .30, 0])
    for at, twist, wide, k in folds:                # a fold: steep on one side, fading out on the other
        d = (th - at - twist * z.ravel() + np.pi) % (2 * np.pi) - np.pi
        r = r + k * deep * (np.exp(-(d / wide) ** 2) - .8 * np.exp(-((d - 1.5 * wide) / (1.1 * wide)) ** 2))
    return np.maximum((r - 1) * np.minimum(a, b) * .85, z - table[-1, 0])          # ends inside the head


def _capsules(x, y, z, pts, radius):
    out = None
    for (p, q, r0, r1) in zip(np.array(pts[:-1]), np.array(pts[1:]), radius[:-1], radius[1:]):
        d = q - p
        t = np.clip(((x - p[0]) * d[0] + (y - p[1]) * d[1] + (z - p[2]) * d[2]) / (d @ d), 0, 1)
        e = np.sqrt((x - p[0] - t * d[0]) ** 2 + ((y - p[1] - t * d[1])) ** 2 + ((z - p[2] - t * d[2]) * .62) ** 2) - (r0 + (r1 - r0) * t)
        out = e if out is None else smin(out, e, .012)
    return out


def _head(x, y, z, middle, half, lean):
    c, s = np.cos(np.radians(lean)), np.sin(np.radians(lean))
    u, v, w = x - middle[0], y - middle[1], z - middle[2]
    p = u * c - w * s, v, u * s + w * c
    narrow = 1 + .30 * np.clip(-p[2] / half[2], -1, 1)                  # chin end is slimmer
    return (np.sqrt((p[0] / half[0] * narrow) ** 2 + (p[1] / half[1] * narrow) ** 2 + (p[2] / half[2]) ** 2) - 1) * min(half)


def solid(x, y, z, worked=True):
    """Distance to the bronze, on broadcast grids with z along the last axis."""
    a = _body(x, y, z, TALL, [(-1.95, 2.6, .20, .085), (-1.05, 3.4, .26, .075), (-2.75, 1.2, .24, .070), (1.4, -2.0, .3, .07), (2.4, 2.0, .3, .06)])
    b = _body(x, y, z, SMALL, [(-1.30, -3.0, .22, .085), (-2.15, -3.6, .26, .070), (-.35, -1.0, .26, .070), (1.7, 2.0, .3, .07)])
    a = _flats(a, x, y, z, [((-.090, -.026, .30), -112, 5), ((-.050, -.0335, .22), -66, 6), ((-.075, .031, .25), 100, 4), ((-.119, -.006, .25), -168, 6)], top=.350)
    b = _flats(b, x, y, z, [((.070, -.030, .18), -72, 6), ((.040, -.0265, .20), -128, 7), ((.060, .0275, .16), 82, 5)], top=.250)
    ha, hb = (_head(x, y, z, *h) for h in HEADS)
    ha = _flats(ha, x, y, z, [((.0040, -.0215, .505), -38, -14)], .003)                   # the faces, turned to each other
    hb = _flats(hb, x, y, z, [((.0095, -.0205, .388), -142, -6)], .003)
    a, b = smin(a, ha, .015), smin(b, hb, .015)
    arm = _capsules(x, y, z, ARM, [.020, .017, .015, .010])
    f = smin(smin(a, arm, .022), b, .016)
    if worked:                                      # flats and dents left by the tool in the plaster it was cast from
        n1, n2 = _noise(x, y, z, .026, 3), _noise(x, y, z * .6, .011, 4)
        f = f + .0011 * n1 + .0006 * np.abs(n2)
    return np.maximum(f, -z)                        # flat underneath


def grid(step):
    axes = [np.arange(lo, hi + step, step, dtype="f4") for lo, hi in zip(LOW, HIGH)]
    return axes, np.meshgrid(*axes, indexing="ij", sparse=True)


def skin(step, worked=True):
    """Surface nets: one point per cell that the surface crosses, one quad per grid edge it crosses."""
    axes, g = grid(step)
    f = np.broadcast_to(solid(*g, worked=worked), [len(a) for a in axes]).astype("f4")
    inside = f < 0
    corners = np.stack([inside[i:f.shape[0] - 1 + i, j:f.shape[1] - 1 + j, k:f.shape[2] - 1 + k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    cells = corners.any(0) & ~corners.all(0)
    idx = np.argwhere(cells)
    total, count = np.zeros((len(idx), 3)), np.zeros(len(idx))
    for axis in range(3):
        for u in (0, 1):
            for v in (0, 1):
                off = np.insert([u, v], axis, 0)
                end = off.copy()
                end[axis] = 1
                fa, fb = f[tuple((idx + off).T)], f[tuple((idx + end).T)]
                hit = (fa < 0) != (fb < 0)
                t = np.where(hit, fa / np.where(hit, fa - fb, 1), 0)
                p = np.tile(off.astype(float), (len(idx), 1))
                p[:, axis] = t
                total[hit] += p[hit]
                count += hit
    v = LOW + (idx + total / count[:, None]) * step
    number = np.full(cells.shape, -1)
    number[tuple(idx.T)] = np.arange(len(idx))
    quads = []
    for axis in range(3):
        a, b = [k for k in range(3) if k != axis]
        cut = np.argwhere(np.take(inside, range(f.shape[axis] - 1), axis) != np.take(inside, range(1, f.shape[axis]), axis))
        cut = cut[(cut[:, a] > 0) & (cut[:, b] > 0) & (cut[:, a] < f.shape[a] - 1) & (cut[:, b] < f.shape[b] - 1)]
        ea, eb = np.eye(3, dtype=int)[a], np.eye(3, dtype=int)[b]
        q = np.stack([number[tuple((cut - s * ea - t * eb).T)] for s, t in ((1, 1), (0, 1), (0, 0), (1, 0))], 1)
        out = inside[tuple(cut.T)] ^ (axis == 1)
        q[~out] = q[~out][:, ::-1]
        quads.append(q)
    return v, np.concatenate(quads)


def points(p):
    """The field at single points, for measuring how the surface curves. The points may lie anywhere."""
    p = np.asarray(p)
    order = np.argsort(p[:, 2])
    out = np.empty(len(p))
    q = p[order]
    out[order] = solid(q[:, 0], q[:, 1], q[:, 2])
    return out
