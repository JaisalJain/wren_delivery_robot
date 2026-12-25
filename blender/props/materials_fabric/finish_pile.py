#!/usr/bin/env python3
"""Turns the overhead photographs of the modelled pile into the runner's and the rug's textures.

    finish_pile.py [runner] [rug]         default: both
"""
import sys

import numpy as np

from draw_sizes import HAIR, LINE
from texlib import GZ, OUT, ROOT, blur, lin, noise, normal, pack_n, resize, rough_png, save, shrink_normals, unpack_n

BAKE = ROOT / "generated" / "materials_fabric" / "bake"
WIDTH = 1.8
PX = 2048
# Mean colour of the finished wool, in linear light. The hotel's lamps are 2700 K and pull a blue-green towards emerald and an ochre
# towards salmon, so the wool is dyed bluer and the border yellower than the palette. Lit by those lamps both land on the palette.
FIELD = np.array([0.0062, 0.0264, 0.0300], np.float32)
OCHRE = np.array([0.375, 0.250, 0.011], np.float32)
# Gazebo has no sheen, which greys and lifts the wool a little in Cycles, so its pictures carry that themselves: wool, border
PLAIN = np.array([1.30, 1.07, 1.10], np.float32), np.array([1.05, 0.985, 1.4], np.float32)
CORD, GROOVE = 0.0068, 0.0090          # the edge is whipped with yarn up to here, then a narrow groove before the pile starts
WRAPS = 545                             # turns of that yarn in one picture, a whole number so that it repeats


def surface(name, size_m, soft=1.1, strength=0.55):
    h = np.load(BAKE / f"{name}_height.npy")[..., 0].astype(np.float32)
    depth = {"strip": 0.0070, "rug": 0.0055}[name]
    m = size_m / h.shape[1]
    # Light sinks into pile, so slopes are taken from a slightly softened surface with the deep gaps filled.
    z = np.maximum(h, 0.45) * depth
    return h, normal(blur(z, soft), m, strength)


def streaks(n, much=1.0, seed=17):
    """Every lengthwise row of tufts is one yarn from one spool, a shade off its neighbours. The streaks run on without a break,
    so they hide the picture's repeat. The two halves mirror each other, because the finished ends lie turned round."""
    rng = np.random.default_rng(seed)
    k = 604
    t = sum(a * blur1(rng.normal(0, 1, k), s) for a, s in ((0.030, 0), (0.026, 1.5), (0.022, 6)))
    t = 1 + much * (t + t[::-1]) / 2 ** 0.5
    return np.interp((np.arange(n) + 0.5) / n * k - 0.5, np.arange(k), t).astype(np.float32)


def blur1(a, s):
    if not s:
        return a
    from scipy.ndimage import gaussian_filter1d
    b = gaussian_filter1d(a, s, mode="wrap")
    return b / b.std()


def soften(c, k):
    """From the side, tufts hide the gaps between them, so gaps seen from straight above are made shallower."""
    lum = np.maximum(c @ np.array([0.2126, 0.7152, 0.0722], np.float32), 1e-5)
    mean = blur(lum, 9)
    return c * ((lum / mean) ** (k - 1))[..., None]


def clumps():
    """Tufts lean together in little groups and part between them. Returns the lean (across, along) and where the pile parts, all
    about 1 in size. Everything repeats at the edges, and nothing stands out enough to be recognised when it comes round again."""
    lean, part = np.zeros((PX, PX, 2), np.float32), np.zeros((PX, PX), np.float32)
    # length along the runner and across it, in pictures' points of 0.9 mm
    for k, (along, across, much) in enumerate(((13, 9, 0.75), (34, 21, 1.0), (92, 50, 0.75))):
        p = noise((PX, PX), (along, across), 60 + k)
        gx, gy = np.roll(p, -1, 1) - np.roll(p, 1, 1), np.roll(p, -1, 0) - np.roll(p, 1, 0)
        lap = blur(p, 1) * 4 - sum(np.roll(blur(p, 1), d, ax) for d in (1, -1) for ax in (0, 1))
        lean += much * np.stack([gx / gx.std(), gy / gy.std()], -1)
        part += much * lap / lap.std()
    calm = lambda a: np.tanh(a / a.std() / 1.8) * 1.8
    return calm(lean), calm(part)


def sides(kind):
    """For every point of a picture: metres to the nearest real edge, position along that edge, and how much people walk there."""
    at = (np.arange(PX) + 0.5) / PX * WIDTH
    x, y = np.meshgrid(at, at)                              # y grows downwards in the picture, against V
    left, right, low = x, WIDTH - x, WIDTH - y
    d = {"strip": np.minimum(left, right), "corner": np.minimum(right, low), "end": np.minimum(np.minimum(left, right), low)}[kind]
    s = np.where(d == low, x, y) if kind != "strip" else y
    wob = 0.03 * noise((PX, PX), (700, 1200), 71)
    off = np.hypot(x, y) - WIDTH / 2 if kind == "corner" else x - WIDTH / 2
    lane = np.exp(-((off + wob) / 0.36) ** 2)
    return d.astype(np.float32), s.astype(np.float32), lane.astype(np.float32)


def whipped(d, s):
    """Yarn wound round the edge: its tone, and how much of each point it covers."""
    turn = s / WIDTH * WRAPS + 0.35 * np.minimum(d / CORD, 2)
    each = np.random.default_rng(8).normal(1, 0.07, WRAPS)[np.floor(turn).astype(int) % WRAPS]
    tone = (0.50 + 0.80 * np.abs(np.sin(np.pi * turn)) ** 0.7) * (0.70 + 0.45 * np.sin(np.pi * np.clip(d / CORD, 0, 1))) * each
    return tone.astype(np.float32), np.clip((CORD - d) / 0.0012 + 0.5, 0, 1).astype(np.float32)


def swept():
    """Vacuum cleaner's lanes, for the picture that has to do without the shader's own."""
    x = (np.arange(PX) + 0.5) / PX * WIDTH + 0.012 * noise((PX, 8), (520, 9999), 72)[:, :1] + 0.006 * noise((PX, PX), (260, 260), 73)
    t, edge = np.zeros((PX, PX), np.float32), -0.05
    for k, wide in enumerate((0.27, 0.30, 0.25, 0.29, 0.31, 0.26, 0.29)):
        t += (1 if k % 2 else -1) * np.clip((x - edge) / 0.04 + 0.5, 0, 1) * np.clip((edge + wide - x) / 0.04 + 0.5, 0, 1)
        edge += wide
    return t


def runner():
    h, n = surface("strip", WIDTH, 0.6, 0.22)
    lean, part = clumps()
    _, _, lane = sides("strip")
    for size, name in (((PX, PX), OUT), ((1024, 1024), GZ)):
        f = resize(lane, size)
        m = unpack_n(shrink_normals(n, size))
        m[..., :2] *= (1 - 0.30 * f)[..., None]                    # trodden pile is flatter
        m[..., :2] += resize(lean, size) * np.array([-0.045, 0.045], np.float32) * (1 - 0.30 * f)[..., None]
        m /= np.linalg.norm(m, axis=-1, keepdims=True)
        save(pack_n(m), "runner_normal.jpg", colour=False, q=92, folder=name)
    r = np.clip(0.97 - 0.09 * resize(blur(h, 2), (PX, PX)) - 0.055 * lane + 0.012 * part, 0.78, 1)
    rough_png(resize(r, (1024, 1024)), "runner_roughness.jpg")
    rough_png(resize(r, (512, 512)), "runner_roughness.jpg", GZ)

    s = np.load(BAKE / "strip_colour.npy")
    px = lambda d: int(d / WIDTH * s.shape[1])
    field = s[:, px(0.25):px(1.55)].reshape(-1, 3).mean(0, dtype=np.float64)
    band = s[:, px(LINE[0] + 0.004):px(LINE[1] - 0.004)].reshape(-1, 3).mean(0, dtype=np.float64)
    print("the pile as modelled: field", field.round(4), "border", band.round(4))
    lay = 0.90 * lean[..., 1] + 0.45 * lean[..., 0]
    lanes = swept()
    hue = np.stack([streaks(PX, 0.7, 18), np.ones(PX, np.float32), streaks(PX, 0.7, 19)], -1)
    for kind in ("strip", "corner", "end"):
        c = np.load(BAKE / f"{kind}_colour.npy")
        # how ochre is this point: red over green, soft, so each yarn keeps its own correction
        b = blur(c, 1.0)
        warm = np.clip((b[..., 0] / np.maximum(b[..., 1], 1e-5) - 0.7) / 0.9, 0, 1)[..., None]
        # each tuft a little more its own colour, because at a few steps only that much of the heather is left to see
        near, wide = blur(c, 3.5), blur(c, 60)
        tuft = np.clip(near / np.maximum(wide, 1e-5), 0.3, 3) ** 0.15 * np.clip(near[..., 1:2] / wide[..., 1:2], 0.3, 3) ** 0.40
        tuft = tuft ** (1 - warm)
        a = soften(c, 0.85) * tuft * (FIELD / field * (1 - warm) + OCHRE / band * warm)
        keep = (c * (1 - warm)).mean((0, 1)) / (soften(c, 0.85) * tuft * (1 - warm)).mean((0, 1))
        a = resize((a * (keep * (1 - warm) + warm)).astype(np.float32), (PX, PX))
        on = resize(warm[..., 0].astype(np.float32), (PX, PX))[..., None]
        i = np.arange(PX)
        rows = np.maximum(i[:, None], i[None]) if kind == "corner" else np.broadcast_to(i, (PX, PX))
        a *= streaks(PX)[rows][..., None] * hue[rows]
        d, along, lane = sides(kind)
        tone, cover = whipped(d, along)
        a *= (1 - 0.55 * np.exp(-((d - GROOVE + 0.0008) / 0.0014) ** 2))[..., None]
        for folder, clump, crease, sweep in ((OUT, 0.050, 0.055, 0.0), (GZ, 0.075, 0.075, 0.030)):
            k = (1 + (clump * lay - crease * part) * (1 - 0.35 * lane)) * (1 + 0.05 * lane)
            k = k * (1 + sweep * (lanes if kind != "corner" else 0) * (1 - 0.6 * lane))
            tint = PLAIN[0] * (1 - on) + PLAIN[1] * on if folder == GZ else 1
            out = a * tint * k[..., None] * (1 - cover[..., None]) + (1.25 * FIELD) * (tone * cover)[..., None]
            save(np.clip(out, 0, 1).astype(np.float32), f"runner_{kind}_albedo.jpg", q=93 if folder == OUT else 90, folder=folder)


def rug():
    h, n = surface("rug", 3.6)
    save(shrink_normals(n, (2048, 1480)), "rug_normal.jpg", colour=False, q=92)
    save(shrink_normals(n, (1024, 740)), "rug_normal.jpg", colour=False, q=92, folder=GZ)
    r = np.clip(0.95 - 0.09 * blur(h, 2), 0.8, 1)
    rough_png(resize(r, (1024, 740)), "rug_roughness.jpg")
    rough_png(resize(r, (512, 370)), "rug_roughness.jpg", GZ)
    from PIL import Image
    want = lin(np.asarray(Image.open(OUT / "rug_knots.png")).astype(np.float32) / 255)
    c = np.load(BAKE / "rug_colour.npy")
    got = resize(blur(c, 2.0), (1800, 1300))
    # one curve per channel from what the pile shows to what the drawing asked for
    w, g = blur(want, 1.2), blur(got, 1.2)
    out = np.empty_like(c)
    for k in range(3):
        p = np.polyfit(np.log(np.clip(g[..., k], 1e-3, 1)).ravel()[::97], np.log(np.clip(w[..., k], 1e-3, 1)).ravel()[::97], 2)
        out[..., k] = np.exp(np.polyval(p, np.log(np.clip(c[..., k], 1e-3, 1))))
        print("rug channel", k, "mean wanted", w[..., k].mean(dtype=np.float64).round(4), "measured", g[..., k].mean(dtype=np.float64).round(4),
              "after", out[..., k].mean(dtype=np.float64).round(4))
    a = resize(np.clip(out, 0, 0.8), (2048, 1480))
    save(a, "rug_albedo.jpg", q=94)
    save(a, "rug_albedo.jpg", q=91, folder=GZ)


if __name__ == "__main__":
    for job in sys.argv[1:] or ("runner", "rug"):
        dict(runner=runner, rug=rug)[job]()
