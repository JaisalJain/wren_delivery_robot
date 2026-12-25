"""Cuts the pictures to size and draws the board of the mounts and the worn gilding. Needs Pillow, numpy and scipy, no Blender.

    python3 blender/props/art_frames/make_textures.py

The museums' photographs go in assets/downloads/art_frames/SCAN/print.jpg; the pages they come from are in pieces.py and CREDITS.md.
"""
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

from pieces import FRAMES, LONGEST, PICTURES, SCANS, TEX

PAPER = np.array([.800, .712, .572])            # linear colour of old paper in this hotel; only its tint is used
rng = np.random.default_rng(7)


def linear(v):
    return np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4)


def save(name, a, quality=92):
    a = np.where(a <= .0031308, a * 12.92, 1.055 * np.maximum(a, 1e-9) ** (1 / 2.4) - .055) if name.endswith("albedo") or name.startswith("art_") else a
    Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype("u1")).save(TEX / f"{name}.jpg", quality=quality, subsampling=0)


def cut(name, p):
    im = Image.open(SCANS / p["scan"] / "print.jpg").convert("RGB")
    if "corners" in p:
        c = np.array(p["corners"], float)
        size = tuple(round(np.linalg.norm(c[i] - c[j]) / 2 + np.linalg.norm(c[k] - c[m]) / 2) for i, j, k, m in ((0, 1, 3, 2), (0, 3, 1, 2)))
        im = im.transform(size, Image.QUAD, c[[0, 3, 2, 1]].ravel().tolist(), Image.BICUBIC)
    w, h = im.size
    im = im.crop([round(s * k) for s, k in zip(p["crop"], (w, h, w, h))])
    k = LONGEST / max(im.size)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    a = linear(np.asarray(im, "f4") / 255)
    lum = a @ (.2126, .7152, .0722)
    paper = np.median(a[lum > np.quantile(lum, .60)], 0)            # the bare sheet
    gain = (PAPER / PAPER.sum()) / (paper / paper.sum())
    gain = (gain / (gain @ (.2126, .7152, .0722))) ** p["warm"]
    save(f"art_{name}", a * gain)
    print(f"{name:12s} {im.width} x {im.height} px, sheet {(paper * 1).round(2)}, tint {gain.round(2)}")


def noise(shape, *sizes):
    """Even noise that repeats, of several finenesses added up, mean 0, spread 1."""
    out = sum(k * (lambda g: g / g.std())(gaussian_filter(rng.normal(size=shape), s, mode="wrap")) for s, k in sizes)
    return out / out.std()


def bump(height, strength):
    """Normal picture (+Y up) of a height map."""
    gx, gy = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * strength, (np.roll(height, 1, 0) - np.roll(height, -1, 0)) * strength
    n = np.stack([-gx, -gy, np.ones_like(gx)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True) * .5 + .5


def mount():
    """Board: 0.52 m along the mount, tiling, by rows. From the bottom: plain, 0.12 m from the window outwards; the same with ruled
    lines; the white core that shows in the cut edge."""
    h, w = 512, 1024
    grain = noise((h, w), (.7, 1), (2.5, .8), (9, .6))
    a = np.array([.825, .716, .586]) * (1 + .012 * grain[..., None])
    v = (np.arange(h) + .5) / h
    for lo, ruled in ((.0, False), (.48, True)):
        d = (v - lo) / .46 * .120                       # metres from the window
        on = (v >= lo) & (v < lo + .47)
        a[on] *= (1 - .06 * np.exp(-np.maximum(d[on], 0) / .003))[:, None, None]        # tanned a little beside the cut
        if ruled:
            for at, wide, k in ((.0065, .0009, .60), (.0130, .0007, .45)):
                ink = np.exp(-((d - at) / wide) ** 2 * 2) * k * on
                a = a * (1 - ink[:, None, None] * np.array([.62, .75, .88]))
            wash = ((d > .0072) & (d < .0123)) * .10 * on
            a = a * (1 - wash[:, None, None] * np.array([.4, .8, 1.8]))
    a[v > .955] = np.array([.870, .782, .660])
    save("mount_albedo", a[::-1])
    save("mount_normal", bump(grain, .009)[::-1])
    save("mount_roughness", np.repeat((.88 + .02 * noise((h, w), (4, 1)))[::-1, :, None], 3, 2))


def gilt():
    """Leaf over red clay, 1.2 m along the frame (up the picture) by the girth of its section. Worn where a cloth has passed."""
    h, w = 2048, 256
    p = np.array([q[:2] for q in FRAMES["gilt"]])
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    u = (np.arange(w) + .5) / w * s[-1]
    out = np.interp(u, s, p[:, 1])
    hollow = gaussian_filter(out, 14, mode="nearest") - out             # above zero in hollows, below on crests
    crest = np.clip(-hollow / np.abs(hollow).max(), 0, 1)[None]
    dirt = np.clip(hollow / np.abs(hollow).max(), 0, 1)[None]
    worn = noise((h, w), (1.2, .5), (4, .8), (22, 1.0))
    streak = noise((h, w), (1.0, 1)) * .3 + gaussian_filter(rng.normal(size=(h, w)), (18, .8), mode="wrap") * 6
    clay = .72 * np.clip((crest * 1.30 + .42 * worn + .12 * streak - 1.42) / .45, 0, 1)
    laps = np.zeros(h)
    for k in range(15):                                                  # leaves of 80 mm, each laid over the last
        y = int((k + rng.uniform(-.06, .06)) * h / 15) % h
        laps[y:y + 3] = 1
    laps = laps[:, None] * (np.clip(noise((h, w), (6, 1)) * .5 + .5, 0, 1))
    tone = 1 + .05 * noise((h, w), (30, 1), (3, .4)) + .10 * laps
    gold = np.array([.60, .425, .185]) * tone[..., None]
    red = np.array([.150, .058, .030]) * (1 + .15 * noise((h, w), (2, 1)))[..., None]
    a = gold * (1 - clay[..., None]) + red * clay[..., None]
    shade = np.clip(dirt * .75 + .10 * noise((h, w), (12, 1)), 0, .8)
    a = a * (1 - shade[..., None] * np.array([.62, .68, .74]))
    save("gilt_albedo", a[::-1])
    save("gilt_metallic", np.repeat(((1 - clay) * (1 - .65 * shade))[::-1, :, None], 3, 2))
    save("gilt_roughness", np.repeat(np.clip(.33 + .30 * clay + .25 * shade + .035 * noise((h, w), (8, 1)), 0, 1)[::-1, :, None], 3, 2))
    save("gilt_normal", bump(gaussian_filter(-clay * 1.2 + laps * .5 + .10 * noise((h, w), (2.5, 1)), .8, mode="wrap"), .22)[::-1])


if __name__ == "__main__":
    TEX.mkdir(parents=True, exist_ok=True)
    for n, q in PICTURES.items():
        cut(n, q)
    mount()
    gilt()
