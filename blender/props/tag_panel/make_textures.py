"""Draws the print inside the tag panel: an ivory mount with ruled lines and a band of watercolour, the way drawings have been
mounted since the 1700s, in the green and ochre of the corridor runner. The window in the middle stays empty for the tag.

    python3 blender/props/tag_panel/make_textures.py

Writes assets/props/tag_panel/textures/tag_print_{albedo,normal,roughness}.jpg. The paper's grain is ambientCG Paper001 (CC0),
expected in assets/downloads/tag_panel/Paper001.
"""
import io
import sys
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.ndimage import gaussian_filter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sizes import COVER, PLATE_MARK, ROOT, SHEET, WINDOW  # noqa: E402

SCAN = ROOT / "assets/downloads/tag_panel/Paper001"
FONT = ROOT / "web/src/fonts/della-respira.woff2"
OUT = ROOT / "assets/props/tag_panel/textures"
PX, FINE = 2048, 2                              # size of the picture, and how much finer it is drawn
MM = PX * FINE / (2 * COVER * 1000)             # pixels in a millimetre while drawing
IVORY, PAPER, CORE = (233, 225, 211), (238, 231, 219), (241, 236, 226)
GREEN, OCHRE, WALNUT, WASH = (31, 58, 48), (176, 130, 58), (74, 47, 32), (122, 138, 114)
rng = np.random.default_rng(7)


def noise(size, blur):
    a = gaussian_filter(rng.normal(size=(size, size)), blur, mode="wrap")
    return a / a.std()


def grain():
    """Height of the paper's surface in millimetres, about 0.3 m of paper across the scan."""
    a = np.asarray(Image.open(SCAN / "Paper001_4K-JPG_Displacement.jpg").convert("L"), float)
    a = np.asarray(Image.fromarray(a).resize((2360, 2360), Image.LANCZOS))[:PX, :PX]
    a = a - gaussian_filter(a, 30)
    return a / a.std() * .0050


def square(half):
    """Pixel box of a square, given half its side in metres."""
    c, h = PX * FINE / 2, half * 1000 * MM
    return c - h, c - h, c + h, c + h


def band(outer, inner):
    m = Image.new("L", (PX * FINE,) * 2, 0)
    d = ImageDraw.Draw(m)
    d.rectangle(square(outer), fill=255)
    d.rectangle(square(inner), fill=0)
    return np.asarray(m.resize((PX, PX), Image.LANCZOS), float) / 255


def caption(text, size_mm, z):
    """A line of the hotel's own lettering. size_mm: height of a capital, z: its base line, metres from the middle."""
    f = TTFont(FONT)
    f.flavor = None
    raw = io.BytesIO()
    f.save(raw)
    capital = f["OS/2"].sCapHeight if getattr(f["OS/2"], "sCapHeight", 0) else 0.68 * f["head"].unitsPerEm
    px = size_mm * MM * f["head"].unitsPerEm / capital
    font = ImageFont.truetype(io.BytesIO(raw.getvalue()), round(px))
    m = Image.new("L", (PX * FINE,) * 2, 0)
    ImageDraw.Draw(m).text((PX * FINE / 2, PX * FINE / 2 - z * 1000 * MM), text, font=font, fill=255, anchor="ms")
    return np.asarray(m.resize((PX, PX), Image.LANCZOS), float) / 255


def lay(img, mask, colour):
    return img * (1 - mask[..., None]) + np.array(colour, float) * mask[..., None]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    h, soft, cloud = grain(), noise(PX, 90), noise(PX, 7)
    mm = np.linspace(-COVER, COVER, PX, endpoint=False) * 1000 + COVER * 1000 / PX
    far = np.maximum(*np.abs(np.meshgrid(mm, mm)))                      # distance from the middle, as squares

    # Mount, the cut edge of its window, and the sheet behind it
    img = np.ones((PX, PX, 3)) * np.array(IVORY, float)
    img = lay(img, (far < WINDOW * 1000).astype(float), CORE)
    img = lay(img, (far < SHEET * 1000).astype(float), PAPER)
    tone = 1 + .006 * soft + .010 * np.clip(h / .005, -3, 3) * .6
    fade = np.clip((far - 118) / 14, 0, 1) ** 2 * .035                 # paper goes a little darker beside the frame
    img *= (tone - fade)[..., None]

    # Watercolour: more colour where it dried at its edges, a little uneven between
    a, b = WINDOW * 1000 + 9.6, WINDOW * 1000 + 17.2
    wash = band(b / 1000, a / 1000)
    edge = np.exp(-np.minimum(abs(far - a), abs(far - b)) / .55)
    img = lay(img, wash * np.clip(.62 + .05 * soft + .045 * cloud - .5 * h / .15 + .22 * edge, 0, 1), WASH)

    # Ruled lines: ochre by the window, bottle green each side of the wash, a hairline outside
    for at, wide, colour, ink in ((4.6, .80, OCHRE, .95), (6.3, .22, WALNUT, .75), (9.6, .42, GREEN, .95), (17.2, .42, GREEN, .95), (18.6, .20, GREEN, .70)):
        at += WINDOW * 1000
        m = band((at + wide / 2) / 1000, (at - wide / 2) / 1000)
        img = lay(img, m * np.clip(ink + .05 * cloud * .6, 0, 1), colour)
    name = caption("The Solenne", 4.4, -.1206)
    img = lay(img, name * np.clip(.97 + .02 * cloud, 0, 1), WALNUT)
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(OUT / "tag_print_albedo.jpg", quality=94, subsampling=0)

    # Relief: grain, the mark the printing plate pressed into the sheet, lines sunk by a hair
    plate = PLATE_MARK * 1000
    h = h + .05 / (1 + np.exp((far - plate) / -.12)) * (far < SHEET * 1000)
    h = np.where((far > SHEET * 1000) & (far < WINDOW * 1000), h * .3, h) - .002 * name
    step = 2 * COVER * 1000 / PX
    dy, dx = np.gradient(h, step)
    n = np.stack([-dx, dy, np.ones_like(h)], -1)                        # rows run down, +Y runs up
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    Image.fromarray(((n * .5 + .5) * 255).round().astype(np.uint8)).save(OUT / "tag_print_normal.jpg", quality=93, subsampling=0)
    r = .90 + .02 * soft + .012 * cloud - .05 * wash - .05 * name
    Image.fromarray((np.clip(r, 0, 1) * 255).astype(np.uint8)).resize((1024, 1024), Image.LANCZOS).save(OUT / "tag_print_roughness.jpg", quality=90)
    for f in sorted(OUT.glob("tag_print_*")):
        print(f.name, f"{f.stat().st_size / 1e6:.2f} MB")


main()
