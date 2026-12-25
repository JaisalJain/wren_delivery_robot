"""Draws the two small pictures of glowing parts: the faces of the exit sign and the lens of the spot.

    python3 blender/props/recessed_spot/make_textures.py

The running figure is ISO 7010 E002 from Wikimedia Commons (public domain), expected in assets/downloads/recessed_spot/iso7010.
exit_glow.png holds two faces: upper half the front, arrow to the right; lower half the back, the same turned round, so that
both sides send people the same way.
"""
import re
import sys
from pathlib import Path

import numpy as np
from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib.path import parse_path
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sizes import FACE_H, FACE_W, ROOT  # noqa: E402

SIGN = ROOT / "assets/downloads/recessed_spot/iso7010/E002.svg"
OUT = ROOT / "assets/props/recessed_spot/textures"
GREEN, LIGHT = (20, 80, 47), (246, 239, 224)        # the sign's own green, a shade towards the carpet's; ivory instead of white
W, H, S = 1024, 512, 4


def outlines():
    """The white shape of the sign as lists of points, 0 to 1 across its green square, y down."""
    d = re.search(r'\sd="([^"]+)"', SIGN.read_text()).group(1)
    pen = RecordingPen()
    parse_path(d, pen)
    k, x0, y0 = 380 * .26458333, 65.616667 + 10 * .26458333, 71.966666 + 10 * .26458333
    loops, now = [], None
    for op, a in pen.value:
        if op == "moveTo":
            loops.append([a[0]])
        elif op == "lineTo":
            loops[-1].append(a[0])
        elif op == "curveTo":
            p, (b, c, e) = loops[-1][-1], a
            loops[-1] += [tuple((1 - t) ** 3 * p[i] + 3 * (1 - t) ** 2 * t * b[i] + 3 * (1 - t) * t * t * c[i] + t ** 3 * e[i] for i in (0, 1))
                          for t in np.linspace(.1, 1, 10)]
    return [[((x - x0) / k, (y - y0) / k) for x, y in lp] for lp in loops]


def face():
    mask = Image.new("L", (W * S, H * S), 0)
    d = ImageDraw.Draw(mask)
    mm = W * S / (FACE_W * 1000)                    # the picture is stretched on to the face, so x and y differ a little
    my = H * S / (FACE_H * 1000)
    side = FACE_H * 1000 * .94                      # height of the figure's square, millimetres
    left, top = FACE_W * 1000 * .30 - side / 2, FACE_H * 1000 * .03
    ink = np.zeros((H * S, W * S), bool)
    for lp in outlines():
        m = Image.new("L", mask.size, 0)
        ImageDraw.Draw(m).polygon([((left + x * side) * mm, (top + y * side) * my) for x, y in lp], fill=1)
        ink ^= np.asarray(m, bool)
    mask = Image.fromarray((ink * 255).astype(np.uint8))
    d = ImageDraw.Draw(mask)
    # Arrow of the same standard: a shaft and a head with its barbs cut square to the shaft
    cx, cy, a, t = FACE_W * 1000 * .755, FACE_H * 1000 / 2, 27.0, 11.5
    tip = cx + a
    arrow = [(cx - a, cy - t / 2), (tip - t * 1.35, cy - t / 2), (cx - 1, cy - a + 1), (cx + t * 1.25, cy - a + 1), (tip, cy),
             (cx + t * 1.25, cy + a - 1), (cx - 1, cy + a - 1), (tip - t * 1.35, cy + t / 2), (cx - a, cy + t / 2)]
    d.polygon([(x * mm, y * my) for x, y in arrow], fill=255)
    m = np.asarray(mask.resize((W, H), Image.LANCZOS), float)[..., None] / 255
    y, x = np.mgrid[0:H, 0:W]
    lit = 1 - .16 * np.abs(2 * x / W - 1) ** 3 - .10 * np.abs(2 * y / H - 1) ** 3        # lamps behind the face, a little weaker at its edges
    img = np.array(GREEN) * (1 - m) + np.array(LIGHT) * m
    return img * lit[..., None]


def lens():
    """The lens of the spot: bright in the middle, with the faint rings of its prisms."""
    n = 256
    y, x = np.mgrid[0:n, 0:n]
    r = np.hypot(x - n / 2 + .5, y - n / 2 + .5) / (n / 2)
    v = .50 + .50 * np.exp(-(r / .48) ** 2)
    v *= 1 - .07 * (.5 + .5 * np.cos(r * 2 * np.pi * 9)) * (r > .18)
    v = gaussian_filter(v, .7)
    return np.clip(v[..., None] ** np.array([.92, 1.0, 1.18]) * np.array([255, 247, 228]), 0, 255)


OUT.mkdir(parents=True, exist_ok=True)
f = face()
Image.fromarray(np.concatenate([f, f[:, ::-1]]).astype(np.uint8)).save(OUT / "exit_glow.png", optimize=True)
Image.fromarray(lens().astype(np.uint8)).save(OUT / "spot_lens_glow.png", optimize=True)
