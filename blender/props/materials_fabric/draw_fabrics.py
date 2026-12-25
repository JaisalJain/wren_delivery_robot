#!/usr/bin/env python3
"""Makes the repeating fabric textures from CC0 scans and a small weaving routine. Each covers 0.5 x 0.5 m.

    draw_fabrics.py [linen velvet cotton throw leather shade]      default: all
"""
import sys

import numpy as np

from texlib import (GZ, OUT, PALETTE, RAW, TILE, add_normals, ao_from_height, blur, flatten, lin, load, noise, normal, pack_n, resize,
                    rough_png, save, shrink_normals, unpack_n)

N = 2048
M = TILE / N


def scan(folder, copies, size=N):
    """Colour, normal and roughness of a scan laid copies x copies into the tile."""
    d = RAW / folder
    if (d / "Diffuse.jpg").exists():
        f = [d / "Diffuse.jpg", d / "nor_gl.jpg", d / "Rough.jpg"]
    else:
        f = [d / f"{folder}_4K-JPG_{k}.jpg" for k in ("Color", "NormalGL", "Roughness")]
    s = size // copies
    c = lin(load(f[0], (s, s)))
    n = load(f[1], (s, s))
    r = load(f[2], (s, s), gray=True)
    t = lambda a: np.tile(a, (copies, copies, 1) if a.ndim == 3 else (copies, copies))
    return t(c), unpack_n(t(n)), t(r)


def finish(name, albedo, n, rough, gz_size=1024, gz_albedo=None):
    save(albedo, f"{name}_albedo.jpg")
    save(pack_n(n), f"{name}_normal.jpg", colour=False, q=93)
    rough_png(resize(rough, (1024, 1024)), f"{name}_roughness.jpg")
    g = (gz_size, gz_size)
    save(resize(albedo if gz_albedo is None else gz_albedo, g), f"{name}_albedo.jpg", folder=GZ)
    save(shrink_normals(n, g), f"{name}_normal.jpg", colour=False, q=93, folder=GZ)
    rough_png(resize(rough, (512, 512)), f"{name}_roughness.jpg", GZ)


def contrast(d, k):
    return np.exp(np.log(np.clip(d, 0.05, 8)) * k)


def slubs(seed, thread, count, length=(0.02, 0.16)):
    """Thick places in the yarn, running along the threads both ways. 0..1."""
    rng = np.random.default_rng(seed)
    out = np.zeros((N, N), np.float32)
    t = np.arange(N)
    for k in range(count):
        ln = rng.uniform(*length) / M
        c, row = rng.uniform(0, N), rng.integers(0, N)
        d = (t - c + N / 2) % N - N / 2
        prof = np.exp(-(np.abs(d) / (ln * 0.5)) ** 3) * rng.uniform(0.35, 1.0)
        prof *= 0.75 + 0.25 * np.sin(t * 2 * np.pi * rng.integers(20, 60) / N + rng.uniform(0, 6))
        w = thread * rng.uniform(0.8, 1.35) / M / 2
        for o in range(-int(np.ceil(w)) - 1, int(np.ceil(w)) + 2):
            a = np.clip(1 - (abs(o) / (w + 0.5)) ** 2, 0, 1)
            if k % 5 < 3:                                    # more in the weft, as in real linen
                out[(row + o) % N] = np.maximum(out[(row + o) % N], prof * a)
            else:
                out[:, (row + o) % N] = np.maximum(out[:, (row + o) % N], prof * a)
    return out


def linen():
    c, n, r = scan("rough_linen", 2)
    d = contrast(flatten(c, 60), 1.5)
    warp = noise((N, N), (420, 2.4), 21) * 0.055             # every thread its own shade of flax
    weft = noise((N, N), (2.4, 300), 22) * 0.075
    s = slubs(23, 0.0011, 210)
    base = lin("#CDBFA6")
    flax = lin("#B79F78")
    tone = d * np.exp(warp + weft) * (1 + 0.10 * s) * (1 + 0.012 * noise((N, N), 180, 24, 2))
    k = np.clip(0.28 + 1.5 * (warp + weft) * -1 + 0.35 * s, 0, 1)[..., None]
    alb = (base * (1 - k * 0.45) + flax * k * 0.45) * tone[..., None]
    n = add_normals(n, normal(s * 0.00022 + (warp + weft) * 0.00035, M))
    finish("linen", np.clip(alb, 0, 0.86), n, np.clip(0.86 + 0.25 * (flatten(r[..., None].repeat(3, 2), 60) - 1) - 0.05 * s, 0.6, 1))


def nap(seed, tilt):
    """Slow changes in which way the pile lies, as slopes, plus the light and dark they cause."""
    a = noise((N, N), 420, seed, 3, 0.55)
    b = noise((N, N), 300, seed + 1, 3, 0.55)
    a, b = np.tanh(a * 0.9), np.tanh(b * 0.9)
    v = np.stack([a * tilt, b * tilt, np.ones_like(a)], -1)
    return v / np.linalg.norm(v, axis=-1, keepdims=True), b


def velvet():
    """Mohair: dense upright pile about 2 mm high. Seen close it is a fine nap of short fibres, all combed the same way, with small
    places where a hand has turned them. From further away it is even; its light and dark come from the shape under it."""
    c, n, r = scan("velour_velvet", 2)
    d = contrast(flatten(c, 40), 1.1)
    fibre = noise((N, N), (7, 1.5), 31, 2)                   # short, along V
    tuft = noise((N, N), (3.2, 2.2), 32)
    lie, light = nap(33, 0.05)
    turned = np.clip(np.abs(noise((N, N), (150, 60), 36, 2)) - 1.5, 0, 1)          # few and small
    pile = normal((fibre * 0.6 + tuft * 0.4) * 0.00006, M)
    for name, colour in (("mohair_rust", "#8A4530"), ("mohair_moss", "#565A3A")):
        base = lin(colour)
        tone = d * (1 + 0.13 * fibre + 0.07 * tuft) * (1 + 0.018 * light) * (1 - 0.13 * turned)
        alb = base * 0.80 * tone[..., None]
        # Gazebo has no sheen, so its picture carries a little of the pale bloom that sheen would add.
        bloom = np.clip(0.5 + 0.35 * light, 0, 1)[..., None]
        gz = base * (0.95 + 0.10 * bloom) * tone[..., None] + 0.010 * bloom * lin("#E9D9C6")
        finish(name, alb, add_normals(add_normals(lie, n), pile), np.clip(0.80 + 0.02 * light + 0.05 * (r - r.mean()) / r.std() * 0.4, 0.6, 1), gz_albedo=gz)


def cotton():
    c, n, r = scan("stretch_poplin", 2)
    d = contrast(flatten(c, 60), 1.0)
    # crease memory from ironing and use: long, soft, very shallow
    h = noise((N, N), (150, 420), 41, 3) * 0.00036 + noise((N, N), 70, 42, 2) * 0.00008
    for size, deep, seed in ((210, 0.00050, 45), (120, 0.00024, 46)):                # and the fine sharp lines of a crumple
        k = np.abs(noise((N, N), size, seed, 2, 0.4))
        h -= deep * np.exp(-(k / 0.10)) * np.clip(noise((N, N), size * 1.7, seed + 9) + 0.3, 0, 1.5)
    alb = lin("#EFE8DC") * (d * (1 + 0.006 * noise((N, N), 200, 43)))[..., None]
    finish("cotton", np.clip(alb, 0, 0.87), add_normals(normal(h, M), n), np.clip(0.80 + 0.02 * noise((N, N), 120, 44, 2), 0.6, 1))


def throw():
    """Herringbone woven here yarn by yarn: 2/2 twill that turns every 12 ends, pale warp and ochre weft."""
    big = 2
    s = N * big
    m = TILE / s
    ends = 240                                               # yarns across the tile, about 2.1 mm each; must divide by 24
    p = s / ends
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    wob = lambda k, sc: noise((s, s), sc, k) * 0.09 * p
    X, Y = xx + wob(51, (90, 30)), yy + wob(52, (30, 90))
    i, j = np.floor(X / p).astype(int), np.floor(Y / p).astype(int)
    u, v = X / p - i - 0.5, Y / p - j - 0.5
    i, j = i % ends, j % ends
    z = np.where(i % 24 < 12, i % 24, 23 - i % 24)
    up = ((z + j) % 4) < 2                                   # warp on top
    # How far along its float each yarn is, for the way it rises and dives.
    phw = ((j + z) % 4 + v + 0.5) / 2                         # 0..1 over a warp float
    base_i = np.where(i % 24 < 12, 1, -1)
    phf = (((z + j) % 4 - 2) + base_i * (u) + 0.5) / 2
    arch = lambda t: np.sqrt(np.clip(1 - (2 * np.clip(t, 0, 1) - 1) ** 2 * 0.75, 0, 1))
    hw = np.sqrt(np.clip(1 - (u / 0.56) ** 2, 0, 1)) * arch(phw)
    hf = np.sqrt(np.clip(1 - (v / 0.56) ** 2, 0, 1)) * arch(phf)
    h = np.where(up, hw, hf) * 0.0009
    twist = np.where(up, np.sin((v * 1.0 + u * 1.6 + 0.3) * 2 * np.pi * 1.6), np.sin((u * 1.0 + v * 1.6) * 2 * np.pi * 1.6))
    rng = np.random.default_rng(53)
    tw, tf = np.exp(rng.normal(0, 0.09, ends)), np.exp(rng.normal(0, 0.10, ends))
    wool = noise((s, s), 3, 54, 2)
    hair = noise((s, s), (2, 9), 55) + noise((s, s), (9, 2), 56)
    pale, warm = lin("#D6C9AF"), lin("#A58A55")
    alb = np.where(up[..., None], pale * tw[i][..., None], warm * tf[j][..., None])
    h2 = blur(h, 1.4) + 0.00006 * twist * (h > 0.0002) + 0.00007 * hair
    sh = np.clip(ao_from_height(h2, m, (0.0006, 0.0015)), 0.45, 1.1) * (0.62 + 0.38 * np.clip(h / 0.0009, 0, 1))
    alb = alb * (sh * (1 + 0.05 * twist + 0.05 * wool + 0.05 * hair))[..., None]
    # brushed finish: fibres carry each colour a little over its neighbour
    alb = 0.50 * alb + 0.30 * blur(alb, 7) + 0.20 * blur(alb, 24)
    # and lie over the weave as loose hairs, mostly along the cloth
    rng2 = np.random.default_rng(58)
    fuzz = np.zeros((s, s), np.float32)
    for _ in range(26000):
        x, y, ang, ln, bend = rng2.uniform(0, s), rng2.uniform(0, s), rng2.normal(np.pi / 2, 0.55), rng2.uniform(30, 120), rng2.normal(0, 1.1)
        t = np.linspace(0, 1, int(ln * 1.3))
        px = (x + np.cos(ang + bend * t) * ln * t).astype(int) % s
        py = (y + np.sin(ang + bend * t) * ln * t).astype(int) % s
        fuzz[py, px] = np.maximum(fuzz[py, px], np.sin(t * np.pi) ** 0.5 * rng2.uniform(0.3, 1))
    fuzz = blur(fuzz, 0.9)
    fuzz /= np.percentile(fuzz, 99.5)
    f = np.clip(fuzz, 0, 1)[..., None] * 0.38
    alb = alb * (1 - f) + lin("#D3C09A") * 0.92 * f
    alb *= (1 + 0.018 * noise((s, s), 420, 57, 2))[..., None]
    finish("throw", resize(alb, (N, N)), unpack_n(shrink_normals(normal(blur(h2, 3.0) + fuzz * 0.00010, m, 0.80), (N, N))),
           np.clip(resize(0.92 - 0.05 * (h / 0.0009) + 0.02 * wool, (N, N)), 0.7, 1))


def leather():
    """Vegetable-tanned saddle leather, waxed and handled: smooth, softly clouded, fine pores and a few creases that show only in the light."""
    c, n, r = scan("Leather038", 1)
    d = blur(contrast(flatten(c, 120), 0.45), 1.2)           # the scan's grain is far too coarse to leave at full strength
    cloud = 0.6 * noise((N, N), 300, 61, 3, 0.45) + 0.4 * noise((N, N), 90, 64, 2)
    k = np.clip(0.34 + 0.15 * cloud, 0, 1)[..., None]
    alb = (lin("#925A31") * (1 - k) + lin("#6A3C1E") * k) * d[..., None]
    pores = np.clip(noise((N, N), 3.4, 65) - 1.35, 0, 1.5)   # about 0.5 mm apart in clusters
    pores *= np.clip(0.55 + 0.35 * noise((N, N), 140, 66, 2), 0, 1)
    alb *= (1 - 0.16 * blur(pores, 0.7))[..., None]
    # fine scratches, few and pale
    rng = np.random.default_rng(62)
    s = np.zeros((N, N), np.float32)
    for _ in range(38):
        x, y, a, ln = rng.uniform(0, N), rng.uniform(0, N), rng.uniform(0, 6.28), rng.uniform(60, 420)
        t = np.linspace(0, 1, int(ln * 2))
        px = (x + np.cos(a + 0.25 * t) * ln * t).astype(int) % N
        py = (y + np.sin(a + 0.25 * t) * ln * t).astype(int) % N
        s[py, px] = np.maximum(s[py, px], np.sin(t * np.pi) * rng.uniform(0.2, 0.8))
    s = blur(s, 0.8)
    alb += (s * 0.10)[..., None] * lin("#C08A56")
    # Rubbed places are smoother; wax sits unevenly
    rr = np.clip(0.40 + 0.035 * noise((N, N), 230, 63, 4) + 0.05 * k[..., 0] + 0.10 * blur(pores, 1) + 0.12 * s, 0.28, 0.7)
    grain = unpack_n(pack_n(n) * np.array([0.5, 0.5, 1.0]) + np.array([0.25, 0.25, 0.0]))
    h = -blur(pores, 0.9) * 0.000035 - s * 0.00003 + noise((N, N), 26, 67, 2) * 0.000022
    finish("leather", alb, add_normals(grain, normal(h, M)), rr)


def shade():
    c, n, r = scan("rough_linen", 3, 2046)
    c, r = resize(c, (N, N)), resize(r, (N, N))
    n = unpack_n(resize(pack_n(n), (N, N)))
    d = contrast(flatten(c, 45), 1.5)
    s = slubs(71, 0.0009, 330, (0.01, 0.10))
    lines = noise((N, N), (2, 260), 72) * 0.07 + noise((N, N), (260, 2), 73) * 0.05
    alb = lin("#E3D6BE") * (d * np.exp(lines) * (1 + 0.05 * s))[..., None]
    finish("shade", np.clip(alb, 0, 0.86), add_normals(n, normal(s * 0.0002, M)), np.clip(0.88 - 0.04 * s, 0.6, 1))
    # How much light each point lets through: thick yarn and slubs show dark against the bulb.
    through = np.clip(0.74 * contrast(flatten(c, 45), -1.5) * np.exp(-1.5 * lines) * (1 - 0.50 * s), 0.1, 1)
    save(through / np.percentile(through, 99.7), "shade_through.jpg", colour=False)


ALL = dict(linen=linen, velvet=velvet, cotton=cotton, throw=throw, leather=leather, shade=shade)
if __name__ == "__main__":
    for k in sys.argv[1:] or ALL:
        ALL[k]()
