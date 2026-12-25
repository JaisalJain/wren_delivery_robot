#!/usr/bin/env python3
"""Draws the lobby rug, an original design in moss, rust and ivory, one knot at a time.

The field is a lattice of blossoms joined by vines, in the manner of the old all-over flower rugs; the main border
is a slow vine with palmettes, between two narrow ivory guards. 3.6 x 2.6 m, 1800 x 1300 knots, 2 mm apart.
Colours are chosen per knot, so curves step the way they do in a woven rug.
"""
import math

import cairo
import numpy as np
from PIL import Image

from texlib import GZ, OUT, ao_from_height, blur, lin, noise, normal, resize, rough_png, save, shrink_normals

LX, LY = 360.0, 260.0           # centimetres; the picture's width is the rug's length
KX, KY = 1800, 1300
UP = 3                          # drawn this many times finer, then each knot takes the colour at its middle

# index: linear colour. Natural dyes: nothing pure, nothing bright.
DYES = {"moss": "#4F5239", "moss_dark": "#393C2B", "moss_pale": "#80815F", "rust": "#874631", "rust_dark": "#663325",
        "rust_pale": "#AE7657", "ivory": "#D3C7AE", "ochre": "#A78752", "brown": "#3B2D23"}
NAMES = list(DYES)
CODE = {n: (i + 1) / 255 for i, n in enumerate(NAMES)}


class Pen:
    def __init__(self):
        self.s = cairo.ImageSurface(cairo.FORMAT_RGB24, KX * UP, KY * UP)
        self.c = c = cairo.Context(self.s)
        c.set_antialias(cairo.ANTIALIAS_NONE)
        c.scale(KX * UP / LX, KY * UP / LY)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.set_line_cap(cairo.LINE_CAP_ROUND)

    def ink(self, name):
        v = CODE[name]
        self.c.set_source_rgb(v, v, v)

    def fill(self, name, edge=None, w=0.34):
        if edge:
            self.ink(edge)
            self.c.set_line_width(w * 2)
            self.c.stroke_preserve()
        self.ink(name)
        self.c.fill()

    def stroke(self, name, w, edge=None, ew=0.4):
        if edge:
            self.ink(edge)
            self.c.set_line_width(w + 2 * ew)
            self.c.stroke_preserve()
        self.ink(name)
        self.c.set_line_width(w)
        self.c.stroke()

    def rect(self, x0, y0, x1, y1, name):
        self.ink(name)
        self.c.rectangle(x0, y0, x1 - x0, y1 - y0)
        self.c.fill()

    def smooth(self, pts, closed=False):
        """Catmull-Rom curve through the points."""
        c, n = self.c, len(pts)
        g = (lambda i: pts[i % n]) if closed else (lambda i: pts[min(max(i, 0), n - 1)])
        c.new_path()
        c.move_to(*pts[0])
        for i in range(n if closed else n - 1):
            p0, p1, p2, p3 = g(i - 1), g(i), g(i + 1), g(i + 2)
            c.curve_to(p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6, p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6, *p2)
        if closed:
            c.close_path()

    # ---- flowers -------------------------------------------------------
    def lobes(self, x, y, r, n, depth=0.2, rot=0.0, point=1.0):
        c = self.c
        c.new_path()
        for k in range(n * 14):
            t = 2 * math.pi * k / (n * 14)
            f = abs(math.cos(n * (t - rot) / 2)) ** point
            q = r * (1 - depth + depth * f)
            (c.line_to if k else c.move_to)(x + q * math.cos(t), y + q * math.sin(t))
        c.close_path()

    def rosette(self, x, y, r, cols, n=8, rot=0.0):
        """Rings of petals from outside in, a dark line round each."""
        a, b, m, eye = cols
        self.lobes(x, y, r, n, 0.24, rot, 0.8)
        self.fill(a, "brown")
        c = self.c
        for k in range(n):                                      # veins between petals
            t = rot + (k + 0.5) * 2 * math.pi / n
            c.move_to(x + 0.50 * r * math.cos(t), y + 0.50 * r * math.sin(t))
            c.line_to(x + 0.80 * r * math.cos(t), y + 0.80 * r * math.sin(t))
            self.stroke("brown", 0.28)
        self.lobes(x, y, r * 0.60, n, 0.22, rot + math.pi / n, 0.8)
        self.fill(b, "brown", 0.26)
        self.lobes(x, y, r * 0.36, max(n // 2, 4), 0.18, rot)
        self.fill(m, "brown", 0.22)
        c.arc(x, y, r * 0.15, 0, 7)
        self.fill(eye)

    def daisy(self, x, y, r, petal="ivory", eye="ochre", n=6, rot=0.0):
        c = self.c
        for k in range(n):
            t = rot + k * 2 * math.pi / n
            c.save()
            c.translate(x + 0.58 * r * math.cos(t), y + 0.58 * r * math.sin(t))
            c.rotate(t)
            c.scale(0.44 * r, 0.27 * r)
            c.arc(0, 0, 1, 0, 7)
            c.restore()
            self.fill(petal, "brown", 0.22)
        c.arc(x, y, 0.27 * r, 0, 7)
        self.fill(eye, "brown", 0.25)

    def leaf(self, x, y, length, width, ang, bend=0.0, col="moss_pale", mid="moss_dark", teeth=0, edge="brown"):
        """Lancet leaf starting at (x, y), curving as it goes."""
        L, R, spine = [], [], []
        n = 16
        px, py, a = x, y, ang - bend / 2
        for k in range(n + 1):
            t = k / n
            w = width * (math.sin(math.pi * t ** 0.72) ** 0.9) / 2
            if teeth and 0 < k < n:
                w *= 1 + 0.22 * (1 if k % 2 else -1)
            s, co = math.sin(a), math.cos(a)
            L.append((px - s * w, py + co * w))
            R.append((px + s * w, py - co * w))
            spine.append((px, py))
            px, py, a = px + co * length / n, py + s * length / n, a + bend / n
        c = self.c
        if teeth:
            c.new_path()
            for i, p in enumerate(L + R[::-1]):
                (c.line_to if i else c.move_to)(*p)
            c.close_path()
        else:
            self.smooth(L + R[::-1], True)
        self.fill(col, edge, 0.24)
        self.smooth(spine[1:-2])
        self.stroke(mid, 0.4)

    def palmette(self, x, y, s, ang, cols):
        """Lotus seen from the side: a fan of pointed petals over a calyx, layers of colour."""
        outer, middle, inner, heart = cols
        c = self.c
        c.save()
        c.translate(x, y)
        c.rotate(ang)
        c.scale(s, s)

        def fan(r, n, spread, base, col, tip=0.20, squash=1.0):
            c.new_path()
            for k in range(n * 10 + 1):
                t = k / (n * 10)
                a = (t - 0.5) * 2 * spread
                f = abs(math.sin(math.pi * n * t)) ** 0.7
                long = 1 - 0.32 * abs(a / spread) ** 1.6
                q = r * long * (1 - tip + tip * f)
                (c.line_to if k else c.move_to)(q * math.cos(a) * squash - base, q * math.sin(a))
            c.curve_to(-0.36, -0.30 * r, -0.36, 0.30 * r, r * 0.68 * math.cos(-spread) * squash - base, r * 0.68 * math.sin(-spread))
            c.close_path()
            self.fill(col, "brown", 0.30 / s)

        fan(1.0, 9, 1.75, 0.10, outer)
        fan(0.76, 7, 1.60, 0.10, middle, 0.18)
        fan(0.52, 5, 1.40, 0.10, inner, 0.18)
        c.save()
        c.translate(0.12, 0)
        c.scale(0.20, 0.13)
        c.arc(0, 0, 1, 0, 7)
        c.restore()
        self.fill(heart, "brown", 0.3 / s)
        for sgn in (-1, 1):                                     # calyx
            c.new_path()
            c.move_to(-0.50, 0)
            c.curve_to(-0.42, sgn * 0.42, -0.12, sgn * 0.62, 0.10, sgn * 0.72)
            c.curve_to(-0.10, sgn * 0.42, -0.18, sgn * 0.22, -0.16, 0)
            c.close_path()
            self.fill("moss_pale" if outer != "moss_pale" else "ochre", "brown", 0.35 / s)
        c.restore()


def field(p, x0, y0, x1, y1):
    """Lattice of blossoms. Lines join each large rosette to four middle ones; daisies ride the crossings."""
    c = p.c
    c.save()
    c.rectangle(x0, y0, x1 - x0, y1 - y0)
    c.clip()
    p.rect(x0, y0, x1, y1, "moss")
    nx, ny = 8, 6                                               # whole cells, so the field closes evenly at every edge
    q = 0.72                                                    # size of the flowers
    w, h = (x1 - x0) / nx, (y1 - y0) / ny
    P = lambda i, j: (x0 + i * w, y0 + j * h)

    def vine(a, b, bulge, col="rust_pale"):
        ax, ay, bx, by = *a, *b
        mx, my = (ax + bx) / 2, (ay + by) / 2
        nxv, nyv = -(by - ay), bx - ax
        p.smooth([(ax, ay), ((ax + mx) / 2 + nxv * bulge, (ay + my) / 2 + nyv * bulge), (mx, my),
                  ((bx + mx) / 2 - nxv * bulge, (by + my) / 2 - nyv * bulge), (bx, by)])
        p.stroke(col, 0.6, "moss_dark", 0.25)

    rng = np.random.default_rng(5)
    for j in range(-1, ny + 1):
        for i in range(-1, nx + 1):
            cx, cy = P(i + 0.5, j + 0.5)
            for a, s in (((i, j), 1), ((i + 1, j), -1), ((i, j + 1), -1), ((i + 1, j + 1), 1)):
                vine(P(*a), (cx, cy), 0.13 * s)
    for j in range(-1, ny + 2):
        for i in range(-1, nx + 2):
            x, y = P(i, j)
            # leaves springing from the large rosettes, along the lattice's straight directions
            for k in range(4):
                a = k * math.pi / 2
                p.leaf(x + 5.6 * q * math.cos(a), y + 5.6 * q * math.sin(a), (9.6 if k % 2 == 0 else 8.4) * q, 2.6 * q, a, 0.0, "moss_pale", "moss_dark", 0)
                for sg in (-1, 1):
                    p.leaf(x + 5.4 * q * math.cos(a + sg * 0.42), y + 5.4 * q * math.sin(a + sg * 0.42), 7.2 * q, 1.9 * q, a + sg * 0.62, sg * 1.0, "moss_pale", "moss_dark")
    for j in range(-1, ny + 1):
        for i in range(-1, nx + 1):
            cx, cy = P(i + 0.5, j + 0.5)
            for a, b in (((i, j), 0.5), ((i + 1, j), 0.5), ((i, j + 1), 0.5), ((i + 1, j + 1), 0.5)):
                ax, ay = P(*a)
                p.daisy(ax + (cx - ax) * b, ay + (cy - ay) * b, 3.5 * q, "ivory", "rust", 6, math.atan2(cy - ay, cx - ax))
            for k in range(4):
                a = math.pi / 4 + k * math.pi / 2
                a2 = k * math.pi / 2
                p.leaf(cx + 3.8 * q * math.cos(a2), cy + 3.8 * q * math.sin(a2), 5.4 * q, 1.7 * q, a2, 0, "ochre", "brown")
            warm = (i + j) % 2 == 0
            p.rosette(cx, cy, 5.2 * q, ("rust_pale", "ivory", "rust", "ochre") if warm else ("ochre", "ivory", "rust", "moss_dark"), 8, math.pi / 8)
    for j in range(-1, ny + 2):
        for i in range(-1, nx + 2):
            x, y = P(i, j)
            odd = (i + j) % 2
            p.rosette(x, y, 7.8 * q, ("rust", "ivory", "rust_pale", "moss_dark") if odd else ("ivory", "rust", "ivory", "moss_dark"), 10, 0)
            # small buds in the open spaces between large and middle flowers
            for sx in (-1, 1):
                p.daisy(x + sx * w / 2, y, 2.1 * q, "rust_pale", "ivory", 5, 0 if sx > 0 else math.pi)
                p.daisy(x, y + sx * h / 2, 2.1 * q, "rust_pale", "ivory", 5, math.pi / 2)
    c.restore()


class Side:
    """Walks one side of a border: s along it, t from the outer edge inwards. Turned a quarter for each side."""
    def __init__(self, k):
        self.k = k
        self.len = LX if k % 2 == 0 else LY

    def __call__(self, s, t):
        return [(s, t), (LX - t, s), (LX - s, LY - t), (t, LY - s)][self.k]

    @property
    def ang(self):                                              # direction of +s
        return self.k * math.pi / 2


def border(p, inset, width):
    """Rust ground; a vine that crosses from edge to edge, palmettes in each bend, a rosette on each crossing."""
    p.rect(inset, inset, LX - inset, LY - inset, "rust")
    mid, amp = inset + width / 2, width * 0.25
    room = 6.5                                                  # kept free beside the corner flowers
    for k in range(4):
        sd = Side(k)
        run = sd.len - 2 * (mid + room)
        n = round(run / 25.0 / 2) * 2                           # even, so opposite corners match
        step = run / n
        pts = [sd(mid + room + run * q / (n * 12), mid + amp * math.sin(math.pi * q / 12)) for q in range(n * 12 + 1)]
        p.smooth(pts)
        p.stroke("moss_pale", 0.8, "brown", 0.25)
        for m in range(n):
            s, sg = mid + room + (m + 0.5) * step, 1 if m % 2 == 0 else -1
            # tendrils and serrated leaves following the vine
            for e in (-1, 1):
                x, y = sd(s + e * step * 0.18, mid + sg * amp * 0.70)
                p.leaf(x, y, 10.0, 3.0, sd.ang + (0 if e > 0 else math.pi) - sg * e * 0.80, sg * e * 1.05, "moss_pale", "brown", 1)
                x, y = sd(s + e * step * 0.27, mid + sg * amp * 0.62)
                p.leaf(x, y, 6.6, 1.9, sd.ang + (0 if e > 0 else math.pi) + sg * e * 1.05, sg * e * -0.9, "ochre", "brown")
        for m in range(n):
            s, sg = mid + room + (m + 0.5) * step, 1 if m % 2 == 0 else -1
            x, y = sd(s, mid + sg * amp * 0.62)
            p.palmette(x, y, 7.0, sd.ang - sg * math.pi / 2, ("ivory", "rust_pale", "moss", "ivory") if m % 2 else ("ivory", "moss", "rust_pale", "ivory"))
            x, y = sd(s, mid - sg * amp * 1.25)
            p.daisy(x, y, 2.5, "ivory", "ochre", 6)
        for m in range(1, n):
            x, y = sd(mid + room + m * step, mid)
            p.rosette(x, y, 3.7, ("ochre", "ivory", "rust", "moss_dark"), 8, sd.ang)
    for cx, cy in ((mid, mid), (LX - mid, mid), (LX - mid, LY - mid), (mid, LY - mid)):
        for q in range(4):
            a = math.pi / 4 + q * math.pi / 2
            p.leaf(cx + 5 * math.cos(a), cy + 5 * math.sin(a), 8.2, 2.7, a, 0, "moss_pale", "brown", 1)
        p.rosette(cx, cy, 7.2, ("ivory", "rust_pale", "moss", "ivory"), 10, 0)


def guard(p, inset, width):
    """Narrow ivory stripe with a stepping vine and small flowers."""
    p.rect(inset, inset, LX - inset, LY - inset, "ivory")
    mid = inset + width / 2
    for k in range(4):
        sd = Side(k)
        run = sd.len - 2 * mid
        n = round(run / 9.0 / 2) * 2
        step = run / n
        pts = [sd(mid + run * q / (n * 8), mid + width * 0.20 * math.sin(math.pi * q / 8)) for q in range(n * 8 + 1)]
        p.smooth(pts)
        p.stroke("moss", 0.55)
        for m in range(n):
            s, sg = mid + (m + 0.5) * step, 1 if m % 2 == 0 else -1
            x, y = sd(s, mid - sg * width * 0.13)
            p.daisy(x, y, 1.75, "rust" if m % 4 < 2 else "moss_pale", "ivory", 5, sd.ang + sg * math.pi / 2)
            for e in (-1, 1):
                x, y = sd(s + e * step * 0.22, mid + sg * width * 0.17)
                p.leaf(x, y, 2.6, 0.95, sd.ang + (0 if e > 0 else math.pi) + sg * e * 0.5, 0, "moss", "moss_dark", 0, None)
    for cx, cy in ((mid, mid), (LX - mid, mid), (LX - mid, LY - mid), (mid, LY - mid)):
        p.daisy(cx, cy, 2.2, "rust", "ivory", 8)


def stripe(p, inset, *bands):
    for w, name in bands:
        p.rect(inset, inset, LX - inset, LY - inset, name)
        inset += w
    return inset


def teeth(p, inset, width, a, b):
    """Fine two-colour rope line."""
    p.rect(inset, inset, LX - inset, LY - inset, a)
    for k in range(4):
        sd = Side(k)
        n = round((sd.len - 2 * inset) / 2.2)
        st = (sd.len - 2 * inset) / n
        for m in range(n):
            q = [sd(inset + (m + u) * st, inset + v * width) for u, v in ((0.0, 0), (0.5, 0), (1.0, 1), (0.5, 1))]
            p.c.new_path()
            for i, z in enumerate(q):
                (p.c.line_to if i else p.c.move_to)(*z)
            p.c.close_path()
            p.fill(b)
    return inset + width


def draw():
    p = Pen()
    i = stripe(p, 0, (2.4, "moss_dark"), (0.5, "brown"))
    i = teeth(p, i, 1.0, "rust", "ivory")
    i = stripe(p, i, (0.5, "brown"))
    guard(p, i, 6.2)
    i += 6.2
    i = stripe(p, i, (0.5, "brown"), (0.8, "ochre"), (0.5, "brown"))
    border(p, i, 25.0)
    i += 25.0
    i = stripe(p, i, (0.5, "brown"), (0.8, "ochre"), (0.5, "brown"))
    guard(p, i, 6.2)
    i += 6.2
    i = stripe(p, i, (0.5, "brown"))
    i = teeth(p, i, 1.0, "rust", "ivory")
    i = stripe(p, i, (0.6, "brown"))
    field(p, i, i, LX - i, LY - i)
    a = np.ndarray((KY * UP, KX * UP, 4), np.uint8, p.s.get_data())[..., 0].copy()
    return np.clip(a, 1, len(NAMES)) - 1


def main():
    big = draw()
    # hand work: rows wander a few millimetres
    yy, xx = np.mgrid[0:KY, 0:KX].astype(np.float32)
    wx = noise((KY, KX), 260, 1, 2) * 1.1 + noise((KY, KX), (900, 40), 2) * 0.5
    wy = noise((KY, KX), 260, 3, 2) * 1.1
    sx = np.clip((xx + 0.5 + wx) * UP, 0, KX * UP - 1).astype(int)
    sy = np.clip((yy + 0.5 + wy) * UP, 0, KY * UP - 1).astype(int)
    idx = big[sy, sx]

    dyes = np.stack([lin(DYES[n]) for n in NAMES])
    rng = np.random.default_rng(9)
    col = dyes[idx]
    # Each batch of dyed wool differs a little, so colour shifts in bands across the width, strongest in the moss.
    strength = dict(moss=1.0, moss_dark=0.8, moss_pale=0.7, rust=0.6, rust_dark=0.6, rust_pale=0.5, ivory=0.22, ochre=0.5, brown=0.4)
    ragged = noise((KY, KX), (160, 60), 21, 3) * 5 + rng.normal(0, 3.0, (KY, KX))
    at = np.clip(np.arange(KX)[None, :] + ragged, 0, KX - 1).astype(int)
    for c, n in enumerate(NAMES):
        r2 = np.random.default_rng(100 + c)
        edges = np.sort(r2.integers(0, KX, 34))
        lv = np.cumsum(r2.normal(0, 0.055, 35))
        lv = lv - np.convolve(np.pad(lv, 4, mode="edge"), np.ones(9) / 9, "valid") + r2.normal(0, 0.030, 35)
        band = np.convolve(np.pad(lv[np.searchsorted(edges, np.arange(KX))], 12, mode="edge"), np.ones(25) / 25, "valid") + r2.normal(0, 0.012, KX)
        hue = np.convolve(np.pad(r2.normal(0, 0.035, 35)[np.searchsorted(edges, np.arange(KX))], 12, mode="edge"), np.ones(25) / 25, "valid")
        m = idx == c
        k, hh = np.exp(band * strength[n])[at[m]], (hue * strength[n])[at[m]]
        col[m] *= np.stack([k * (1 + hh), k, k * (1 - hh)], -1)
    knot = np.exp(rng.normal(0, 0.10, (KY, KX)))[..., None]     # single knots
    col = col * knot
    wear = np.clip(0.5 + 0.5 * noise((KY, KX), 330, 12, 2), 0, 1)
    col = col * (1 + 0.05 * wear[..., None]) + 0.004 * wear[..., None]
    knots = np.clip(col, 0, 0.8).astype(np.float32)
    Image.fromarray((np.clip(__import__("texlib").srgb(knots), 0, 1) * 255 + 0.5).astype(np.uint8)).save(OUT / "rug_knots.png", optimize=True)
    print("rug_knots.png", (OUT / "rug_knots.png").stat().st_size / 1e6, "MB")

    # Pictures for the plain version: every knot gets a rounded, slightly leaning top.
    f = 4
    H, W = KY * f, KX * f
    m = LX / 100 / W
    y4, x4 = np.mgrid[0:H, 0:W].astype(np.float32)
    jx, jy = rng.normal(0, 0.10, (KY, KX)), rng.normal(0, 0.10, (KY, KX))
    iy, ix = (y4 // f).astype(int), (x4 // f).astype(int)
    u, v = (x4 + 0.5) / f - ix - 0.5 + jx[iy, ix], (y4 + 0.5) / f - iy - 0.5 + jy[iy, ix]
    dome = np.clip(1 - (u * u * 1.5 + v * v * 1.9), 0, 1)
    top = rng.normal(0, 1, (KY, KX)).astype(np.float32)
    h = (0.8 * dome + 0.10 * top[iy, ix]) * 0.0007 + 0.00006 * noise((H, W), 3, 15, 2)
    sh = (0.52 + 0.48 * dome) * (1 + 0.05 * noise((H, W), 2, 14))
    alb = knots.repeat(f, 0).repeat(f, 1) * sh[..., None] * 1.12
    alb = 0.8 * alb + 0.2 * blur(alb, 1.6)
    save(resize(alb, (2048, 1480)), "rug_albedo.jpg", q=94)
    save(resize(alb, (2048, 1480)), "rug_albedo.jpg", q=91, folder=GZ)
    n = normal(h + noise((H, W), 500, 16, 3) * 0.0004, m, 0.8)
    save(shrink_normals(n, (2048, 1480)), "rug_normal.jpg", colour=False, q=92)
    save(shrink_normals(n, (1024, 740)), "rug_normal.jpg", colour=False, q=92, folder=GZ)
    r = np.clip(0.88 - 0.05 * dome + 0.02 * noise((H, W), 300, 17, 2), 0.7, 1)
    rough_png(resize(r, (1024, 740)), "rug_roughness.jpg")
    rough_png(resize(r, (512, 370)), "rug_roughness.jpg", GZ)


if __name__ == "__main__":
    main()
