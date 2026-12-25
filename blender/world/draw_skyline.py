"""Draws the evening behind the windows from a CC0 rooftop panorama: later dusk, lamps lit in the buildings, a little haze.

    python3 blender/world/draw_skyline.py PANORAMA.jpg       (source: polyhaven.com/a/sunset_jhbcentral, see assets/CREDITS.md)

Writes assets/world/textures/skyline.jpg: 180 degrees wide, from 14 degrees below the horizon to 46 above it.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

Image.MAX_IMAGE_PIXELS = None
OUT = Path(__file__).resolve().parents[2] / "assets/world/textures/skyline.jpg"
WIDE, HIGH = 4096, 1366
MIDDLE, BELOW, ABOVE = 175, -14, 46           # degrees


def lin(c):
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055)


def main():
    src = Image.open(sys.argv[1]).convert("RGB")
    W, H = src.size
    x0, x1 = (MIDDLE - 90) / 360 * W, (MIDDLE + 90) / 360 * W
    im = src.crop((int(x0), int((90 - ABOVE) / 180 * H), int(x1), int((90 - BELOW) / 180 * H))).resize((WIDE, HIGH), Image.LANCZOS)
    c = lin(np.asarray(im).astype("f4") / 255)
    el = np.linspace(ABOVE, BELOW, HIGH)[:, None, None]
    grey = c @ np.array([.2126, .7152, .0722])
    # Later in the evening: the sky sinks to deep blue from the top, the glow stays at the horizon
    night = np.array([.055, .105, .235])
    k = np.clip((el - 2) / 34, 0, 1) ** .7
    sky = c * (1 - .55 * k) * .50 * np.array([.74, .92, 1.42]) + night * k * .40 * (.6 + grey[..., None])
    # What is built: darker than the sky just above it, and below the skyline of its own column
    blur = np.asarray(Image.fromarray((np.clip(srgb(grey), 0, 1) * 255).astype("u1")).filter(ImageFilter.GaussianBlur(2))).astype("f4") / 255
    dark = blur < np.where(el[..., 0] > 12, .40, .47)
    up = np.cumsum(dark[::-1], 0) / np.arange(1, HIGH + 1)[:, None]          # standing on the ground, so not a cloud
    built = dark & (up[::-1] > .80) & (el[..., 0] < 40)
    built = np.asarray(Image.fromarray((built * 255).astype("u1")).filter(ImageFilter.MedianFilter(7))) > 127
    out = np.where(built[..., None], c * .20 * np.array([.80, .92, 1.25]), sky)
    # Lamps behind some of the windows, in rows as floors are
    rng = np.random.default_rng(7)
    glow = np.zeros_like(c)
    floors = np.arange(int(HIGH * .50), int(HIGH * .985), 9)
    office = rng.random((len(floors), WIDE // 60 + 1))
    for i, y in enumerate(floors):
        for x in range(0, WIDE - 6, 8):
            if built[max(y - 6, 0):y + 8, x:x + 7].all() and rng.random() < (.30 if office[i, x // 60] > .90 else .022):
                tone = np.array([1.0, .66, .30]) if rng.random() < .92 else np.array([.75, .86, 1.0])
                glow[y:y + 4, x:x + 4] = tone * rng.uniform(.25, .95)
    soft = np.asarray(Image.fromarray((glow * 255).astype("u1")).filter(ImageFilter.GaussianBlur(5))).astype("f4") / 255
    out = out + glow * .8 + soft * 1.1
    haze = np.exp(-((el - 1.5) / 5.0) ** 2) * .10
    out = out * (1 - haze) + np.array([.30, .22, .20]) * haze
    res = Image.fromarray((srgb(out) * 255).astype("u1")).filter(ImageFilter.GaussianBlur(.8))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    res.save(OUT, quality=90)
    print("wrote", OUT, res.size, f"{OUT.stat().st_size / 1e6:.1f} MB")


main()
