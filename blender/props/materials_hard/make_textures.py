#!/usr/bin/env python3
"""Makes the picture set for every hard material: colour, roughness and normal, at true size, seamless.

    python3 blender/props/materials_hard/make_textures.py [NAME...]

Starts from CC0 scans in assets/downloads/materials_hard (see CREDITS.md), adds the detail they lack, and matches the
house palette. Normals are worked out from heights in metres, so a normal strength of 1 is the real relief.
"""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surfaces import JOINT, SLAB, SOURCES, SURFACES, TEXTURES, linear  # noqa: E402

cv2.setNumThreads(12)
F = np.float32


# ---------------------------------------------------------------- helpers
def noise(shape, scale, beta=2.0, seed=0):
    """Seamless noise, mean 0, spread 1. scale: feature size in pixels, one number or (along rows, along columns)."""
    h, w = shape
    sy, sx = (scale, scale) if np.isscalar(scale) else scale
    rng = np.random.default_rng(seed)
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None]
    amp = (1 + (fy * sy * 2) ** 2 + (fx * sx * 2) ** 2) ** (-beta / 2 - 0.5)
    amp[0, 0] = 0
    n = np.fft.irfft2(np.fft.rfft2(rng.standard_normal((h, w))) * amp, s=(h, w))
    return ((n - n.mean()) / n.std()).astype(F)


def warp(img, dx, dy):
    """Shift every pixel by dx, dy (pixels), wrapping at the edges."""
    h, w = img.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(F)
    return cv2.remap(img, np.mod(x + dx, w).astype(F), np.mod(y + dy, h).astype(F), cv2.INTER_CUBIC,
                     borderMode=cv2.BORDER_WRAP)


def blur(img, sy, sx=None):
    """Gaussian blur that wraps."""
    sx = sy if sx is None else sx
    h, w = img.shape[:2]
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None]
    g = np.exp(-2 * np.pi ** 2 * ((fy * sy) ** 2 + (fx * sx) ** 2))
    if img.ndim == 3:
        return np.dstack([blur(img[..., i], sy, sx) for i in range(img.shape[2])])
    return np.fft.irfft2(np.fft.rfft2(img) * g, s=(h, w)).astype(F)


def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def scan(name, kind, grey=True):
    """A source picture as 0..1. kind: colour, rough or height."""
    folder = SOURCES / name
    pat = {"colour": ("*_diff_4k.*", "*_Color.*"), "rough": ("*_rough_4k.*", "*_Roughness.*"),
           "height": ("*_disp_4k.*", "*_Displacement.*")}[kind]
    f = next(iter([p for q in pat for p in sorted(folder.glob(q))]))
    im = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE if grey else cv2.IMREAD_COLOR).astype(F) / 255
    return im if grey else im[..., ::-1]


def norm(x):
    return ((x - x.mean()) / (x.std() + 1e-9)).astype(F)


def ramp(t, stops):
    """Colour from a list of (position, hex) in linear light."""
    p = [s[0] for s in stops]
    c = np.array([linear(s[1]) for s in stops])
    return np.dstack([np.interp(t, p, c[:, i]) for i in range(3)]).astype(F)


def match(rgb, hexcode, amount=1.0):
    """Scale each channel so the average lands on the palette colour."""
    k = np.array(linear(hexcode)) / rgb.reshape(-1, 3).mean(0)
    return np.clip(rgb * (1 + amount * (k - 1)), 0, 1)


def normal(height, tile, px):
    """Normal map (OpenGL, +Y up) from a height in metres."""
    dx, dy = tile[0] / px[0], tile[1] / px[1]
    gx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) / (2 * dx)
    gy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) / (2 * dy)
    n = np.dstack([-gx, gy, np.ones_like(gx)])      # rows run down, V runs up
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return n * 0.5 + 0.5


def save(name, rgb, rough, height, alpha=None):
    s = SURFACES[name]
    TEXTURES.mkdir(parents=True, exist_ok=True)
    srgb = np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * np.power(np.maximum(rgb, 1e-6), 1 / 2.4) - 0.055)
    dither = np.random.default_rng(1).uniform(-0.5, 0.5, srgb.shape)

    def put(kind, x, q):
        x8 = np.clip(x * 255 + (dither if x.ndim == 3 else dither[..., 0]), 0, 255).round().astype(np.uint8)
        Image.fromarray(x8).save(TEXTURES / f"{name}_{kind}.jpg", quality=q, subsampling=0, optimize=True)

    put("albedo", srgb, 92)
    put("roughness", np.clip(rough, 0.02, 1), 90)
    put("normal", normal(height.astype(np.float64), s["tile"], s["px"]), 94)
    m = srgb.reshape(-1, 3).mean(0) * 255
    print(f"{name:24s} mean #{int(m[0]):02X}{int(m[1]):02X}{int(m[2]):02X} target {s['colour']}  "
          f"roughness {rough.mean():.2f} ({np.percentile(rough, 2):.2f} to {np.percentile(rough, 98):.2f})", flush=True)


# ---------------------------------------------------------------- walnut
def grain(name, w_m, l_m, px_m, stretch, seed, shift, across=None):
    """A piece of a veneer scan, grain upright: broad figure drawn out along the length, pores kept at true size.
    px_m: pixels per metre (across, along). across: where in the scan the left edge is, in metres. Returns figure and pores, both mean 0 spread 1."""
    g = np.rot90(scan(name, "colour"))               # the scans are 1 m square with the grain sideways
    g = np.roll(g, (int(shift * 4096), int(seed * 577) % 4096 if across is None else -round(across * 4096)), (0, 1))
    low = blur(g, 14, 3)
    high = g - low
    w, l = round(w_m * px_m[0]), round(l_m * px_m[1])
    M = lambda k: np.float32([[4096 / px_m[0], 0, 0], [0, 4096 / px_m[1] / k, 0]])
    f = cv2.warpAffine(low, M(stretch), (w, l), flags=cv2.INTER_AREA | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_WRAP)
    hs = cv2.GaussianBlur(high, (0, 0), sigmaX=4096 / px_m[0] * .35, sigmaY=4096 / px_m[1] * .35, borderType=cv2.BORDER_REFLECT)
    p = cv2.warpAffine(hs, M(1), (w, l), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_WRAP)
    return norm(f), norm(p)


# Heartwood is a plain chocolate brown, sapwood tan
WOOD = [(0.0, "#281B14"), (0.22, "#432F22"), (0.5, "#634835"), (0.78, "#83644A"), (1.0, "#A27F5B")]


def bands(fig, ppm, fine=0.42):
    """Real walnut is banded softly, a centimetre or more at a time, with only faint hairlines. Split the scan and weigh it so."""
    b = blur(fig, .012 * ppm[1], .0035 * ppm[0])
    return norm(norm(b) + fine * norm(fig - b))


def finish_wood(name, fig, pores, streak, joints=None, contrast=0.125, pore_depth=5e-5, sap=0.11):
    s = SURFACES[name]
    w, h = s["px"]
    ppm = w / s["tile"][0], h / s["tile"][1]
    fig = np.clip(bands(fig, ppm), -2.6, 2.8)
    t = 0.5 + contrast * fig + 0.03 * np.clip(pores, -3, 3) + 0.05 * streak
    # Sapwood: long pale streaks, 5 to 25 mm wide, that follow the grain and have one edge crisper than the other
    s1 = noise((h, w), (2.4 * ppm[1], 0.022 * ppm[0]), 2.0, 61 + len(name)) + 0.14 * fig
    t = t + sap * smooth(s1, 1.25, 2.1) * (0.8 + 0.2 * np.clip(fig, -1, 1))
    rgb = ramp(np.clip(t, 0, 1), WOOD)
    # Colour wanders between a warmer and a slightly purple brown, as real walnut does
    hue = norm(noise((h, w), (0.9 * ppm[1], 0.05 * ppm[0]), 2.2, 41))[..., None]
    rgb = rgb * (1 + 0.035 * hue * np.array([1.0, 0.1, -0.9], F))
    dark = smooth(-pores, 0.9, 2.6)
    rgb = rgb * (1 - 0.36 * dark[..., None])
    # Medullary fleck and fibre: very fine, only visible close up
    fibre = noise((h, w), (0.012 * ppm[1], 0.0007 * ppm[0]), 1.5, 43)
    rgb = rgb * (1 + 0.05 * fibre[..., None])
    rough = 0.40 + 0.035 * noise((h, w), (0.25 * ppm[1], 0.08 * ppm[0]), 2, 44) + 0.018 * fibre + 0.16 * dark - 0.03 * np.clip(fig, -2, 2)
    height = -pore_depth * dark + 6e-6 * fibre + 4e-6 * fig
    if joints is not None:
        rgb = rgb * (1 - 0.45 * joints[..., None])
        rough = rough + 0.1 * joints
        height = height - 3e-5 * joints
    save(name, match(rgb, s["colour"]), rough, height)


def joint_lines(w, h, every_px, width_px):
    x = np.arange(w)
    d = np.minimum(x % every_px, every_px - x % every_px)
    return np.repeat(np.clip(1 - d / width_px, 0, 1)[None].astype(F), h, 0)


def walnut_veneer():
    s = SURFACES["walnut_veneer"]
    w, h = s["px"]
    ppm = w / s["tile"][0], h / s["tile"][1]
    lw = w // 4
    fig, por, tone = np.zeros((h, w), F), np.zeros((h, w), F), np.zeros((h, w), F)
    # Two pairs of leaves; the second of each pair is turned over, like the pages of a book
    for pair, (src, shift, seed) in enumerate([("american_walnut_veneer", 0.10, 3), ("american_walnut_veneer", 0.62, 8)]):
        f, p = grain(src, 0.30, 2.4, ppm, 2.4, seed, shift)
        f2, _ = grain("black_walnut_veneer_02", 0.30, 2.4, ppm, 2.4, seed + 4, shift + .2)
        # Crown-cut leaves with a cathedral up the middle: the figure people know walnut by
        f3, _ = grain("smoked_walnut_veneer", 0.30, 2.4, ppm, 2.4, 0, shift, across=(-.01, .57)[pair])
        f = norm(0.45 * f + 0.30 * f2 + (0.75, 0.65)[pair] * f3)
        f, p = f[:h, :lw], p[:h, :lw]
        for k in (0, 1):
            x = (2 * pair + k) * lw
            fig[:, x:x + lw] = f[:, ::-1] if k else f
            por[:, x:x + lw] = p[:, ::-1] if k else p
            tone[:, x:x + lw] = [0.25, -0.3, 0.1, -0.05][2 * pair + k]
    drift = noise((h, w), (0.8 * ppm[1], 0.10 * ppm[0]), 2.2, 11)
    fig = warp(fig, 0.004 * ppm[0] * noise((h, w), (0.5 * ppm[1], 0.3 * ppm[0]), 2.5, 12), 0)
    finish_wood("walnut_veneer", fig, por, 0.8 * drift + tone * 2, joint_lines(w, h, lw, 1.0) * 0.6)


def walnut_flute():
    s = SURFACES["walnut_flute"]
    w, h = s["px"]
    ppm = w / s["tile"][0], h / s["tile"][1]
    sw = w // 8
    fig, por, tone = np.zeros((h, w), F), np.zeros((h, w), F), np.zeros((h, w), F)
    rng = np.random.default_rng(5)
    for i in range(8):
        a, p = grain("european_walnut_veneer_05", 0.15, 2.4, ppm, 2.4, 3 + i, 0.13 * i)
        b, p2 = grain("black_walnut_veneer_02", 0.15, 2.4, ppm, 2.4, 20 + i, 0.09 * i + .05)
        c, p3 = grain("black_walnut_veneer_03", 0.15, 2.4, ppm, 2.4, 9 + i, 0.17 * i)
        x = i * sw
        fig[:, x:x + sw] = norm(0.6 * a + 0.6 * b + 0.3 * c)[:h, :sw]
        por[:, x:x + sw] = norm(p + 0.8 * p3)[:h, :sw]
        tone[:, x:x + sw] = rng.uniform(-0.9, 0.9)
    drift = noise((h, w), (1.2 * ppm[1], 0.03 * ppm[0]), 2.2, 13)
    fig = warp(fig, 0.003 * ppm[0] * noise((h, w), (0.7 * ppm[1], 0.4 * ppm[0]), 2.5, 14), 0)
    finish_wood("walnut_flute", fig, por, 0.8 * drift + tone, joint_lines(w, h, sw, 0.8) * 0.4, contrast=0.13)


def walnut_solid():
    s = SURFACES["walnut_solid"]
    w, h = s["px"]
    ppm = w / s["tile"][0], h / s["tile"][1]
    # 0.6 m cut out of a 1 m scan is not seamless across, so the first and last 60 mm are faded together
    fade = round(0.06 * ppm[0])
    def strip(src, seed, shift):
        f, p = grain(src, 0.66, 1.2, ppm, 1.2, seed, shift)
        out = []
        for g in (f, p):
            g = g[:h, :w + fade].copy()
            k = smooth(np.arange(fade, dtype=F), 0, fade)[None]
            g[:, :fade] = g[:, :fade] * k + g[:, w:w + fade] * (1 - k)
            out.append(g[:, :w])
        return out
    a, p = strip("european_walnut_veneer_05", 31, 0.3)
    b, _ = strip("black_walnut_veneer_02", 35, 0.55)
    c, p3 = strip("american_walnut_veneer", 37, 0.2)
    drift = noise((h, w), (0.9 * ppm[1], 0.05 * ppm[0]), 2.2, 15)
    finish_wood("walnut_solid", norm(0.5 * a + 0.6 * b + 0.4 * c), norm(p + p3), drift, contrast=0.115)


def walnut_end():
    s = SURFACES["walnut_end"]
    w, h = s["px"]
    y, x = np.mgrid[0:h, 0:w].astype(F)
    m = 0.3 / w                                     # metres per pixel
    # Rings of a tree whose centre is 0.35 m below the piece, bent by noise; made seamless by fading a shifted copy
    def rings(seed):
        wob = noise((h, w), 260, 2.4, seed) * 0.004 + noise((h, w), 60, 2, seed + 1) * 0.0006
        r = np.hypot((x - w / 2) * m, (h - y) * m + 0.35) + wob
        ph = r / 0.0055 + 0.8 * np.sin(r / 0.031) + 0.5 * np.sin(r / 0.0123)
        saw = ph % 1.0
        a = np.arctan2((x - w / 2) * m, (h - y) * m + 0.35)
        rays = noise((1, 4096), 3, 1.5, seed + 2)[0][((a + 1) * 1600).astype(int) % 4096]
        return smooth(saw, 0.55, 0.97) * (1 - smooth(saw, 0.97, 1.0)), rays, saw
    late, rays, saw = rings(50)
    late2, rays2, saw2 = [np.roll(q, (h // 2, w // 2), (0, 1)) for q in rings(60)]
    e = np.minimum(np.minimum(x, w - 1 - x), np.minimum(y, h - 1 - y)) / w
    k = smooth(e + 0.02 * noise((h, w), 40, 2, 70), 0.02, 0.10)
    late, rays, saw = (late * k + late2 * (1 - k), rays * k + rays2 * (1 - k), saw * k + saw2 * (1 - k))
    # Vessels: tiny round holes, more of them in the early part of each ring
    n = noise((h, w), 3.0, 3.0, 71)
    vess = smooth(n + 0.5 * (1 - saw), 1.9, 2.4)
    t = 0.36 - 0.14 * late + 0.02 * rays + 0.05 * noise((h, w), 200, 2.4, 72) + 0.03 * noise((h, w), 2, 1, 73)
    rgb = ramp(np.clip(t, 0, 1), WOOD) * (1 - 0.6 * vess[..., None])
    rgb = match(rgb, s["colour"]) * 0.8             # cut ends drink more oil and end up darker
    rough = 0.50 + 0.03 * noise((h, w), 120, 2, 74) + 0.2 * vess
    save("walnut_end", rgb, rough, -4e-5 * vess + 5e-6 * late)


# ---------------------------------------------------------------- brass and steel
def brass(name, polish):
    """Unlacquered brass that is wiped but never polished: olive gold where cloths reach, with brown patches whose edges are
    fairly crisp. Colours measured from a photograph of an eighty-year-old door handle."""
    s = SURFACES[name]
    w, h = s["px"]
    ppm = w / s["tile"][0]
    n = lambda sc, b, k: noise((h, w), sc * ppm, b, k)
    old = cv2.resize(scan("Metal007", "rough"), (w, h), interpolation=cv2.INTER_AREA)      # hairline scratches, any direction
    old = np.clip(norm(old - blur(old, .004 * ppm)), -3, 3)
    broad, mid, small = n(.080, 2.2, 80), n(.018, 1.9, 81), n(.0045, 1.6, 82)
    bend = .0025 * ppm * n(.012, 2.2, 87)
    fine = n(.0014, 1.4, 89)
    # Three depths of brown laid over each other, so no patch has one flat colour
    patch = smooth(.85 * broad + .55 * mid + .30 * small + .12 * fine, -.9, 1.9)
    stain = warp(smooth(.50 * broad + .80 * mid + .45 * small + .15 * fine, .5, 1.5), bend, bend) * np.clip(.6 + .3 * n(.03, 2, 90), .1, 1)
    fleck = smooth(.5 * mid + small + .25 * fine, 1.2, 2.4)
    tarn = np.clip(.50 * patch + .34 * stain + .30 * fleck, 0, 1) * (1 - polish)
    t = .60 + .05 * n(.05, 2, 85) + .025 * small + .30 * polish
    bright = ramp(np.clip(t, 0, 1), [(0, "#80673C"), (.35, "#9A7F4C"), (.62, "#B2955C"), (.85, "#C3A76D"), (1, "#D2B97F")])
    brown = np.array(linear("#7A6241"), F) * (1 + .10 * small + .08 * mid)[..., None]
    rgb = bright * (1 - .80 * tarn[..., None]) + brown * .80 * tarn[..., None]
    pink = smooth(n(.035, 2.2, 86), .8, 2.4) * tarn                         # where the zinc has gone, a little red shows
    rgb = rgb * (1 + (.10 * pink)[..., None] * np.array([1.0, -.5, -.3], F))
    spots = smooth(n(.0022, 2.4, 83), 2.9, 3.7) * (1 - polish)
    rgb = rgb * (1 - .55 * spots[..., None])
    scratch = smooth(old, 1.0, 2.8)
    rgb = rgb * (1 + .06 * scratch[..., None])
    brush = noise((h, w), (.06 * ppm, .0006 * ppm), 1.2, 84)
    rough = .30 - .07 * polish + .025 * broad + .14 * tarn + .012 * brush + .02 * small + .12 * spots - .05 * scratch
    height = 6e-7 * brush + 2.0e-6 * small - 8e-6 * spots - 1.5e-6 * scratch + 1.4e-5 * n(.045, 2.6, 88) - 1.5e-6 * tarn
    save(name, match(rgb, s["colour"]), rough, height)


def brass_aged():
    brass("brass_aged", 0.0)


def brass_edge():
    brass("brass_edge", 0.85)


def steel_dark():
    s = SURFACES["steel_dark"]
    w, h = s["px"]
    ppm = w / s["tile"][0]
    scan9 = np.rot90(norm(cv2.resize(scan("Metal009", "colour"), (w, h), interpolation=cv2.INTER_AREA)))
    brush = norm(0.7 * noise((h, w), (0.16 * ppm, 0.0007 * ppm), 1.1, 90) + 0.5 * scan9)
    cloud = noise((h, w), 0.12 * ppm, 2, 91)
    rgb = np.array(linear(s["colour"]), F) * (1 + 0.10 * brush + 0.05 * cloud)[..., None]
    rough = 0.42 + 0.03 * cloud + 0.035 * brush
    save("steel_dark", match(np.clip(rgb, 0, 1), s["colour"]), rough, 2.2e-6 * brush)


# ---------------------------------------------------------------- plaster
def plaster_ivory():
    """Fine lime plaster, laid and pressed with a steel trowel in overlapping sweeps. Flat to the eye, never flat to the light."""
    s = SURFACES["plaster_ivory"]
    w, h = s["px"]
    ppm = w / s["tile"][0]
    rng = np.random.default_rng(100)
    height, tone, gloss = (np.zeros((h, w), F) for _ in range(3))
    big = 480                                       # working patch, pixels
    yy, xx = np.mgrid[-big:big, -big:big].astype(F) / ppm
    ragged = noise((2 * big, 2 * big), .035 * ppm, 2.0, 99) * .008      # edges of a sweep are never ruled lines
    for i in range(1700):
        L, W = rng.uniform(0.30, 0.80), rng.uniform(0.09, 0.22)
        ang = rng.normal(rng.choice([0.5, 2.5, 1.2]), 0.45)
        bend = rng.normal(0, 0.8)
        u = xx * np.cos(ang) + yy * np.sin(ang)
        v = -xx * np.sin(ang) + yy * np.cos(ang) + bend * u * u + np.roll(ragged, rng.integers(0, 900, 2), (0, 1))
        m = smooth(L / 2 - np.abs(u), 0, 0.20) * smooth(W / 2 - np.abs(v), 0, 0.010 + 0.07 * rng.random())
        # A press of the trowel flattens the middle and leaves a low lap along one edge
        lap = np.exp(-((v - W / 2 * rng.choice([-1, 1])) / 0.0050) ** 2) * smooth(L / 2 - np.abs(u), 0, 0.16) * rng.uniform(0, 1) ** 2
        tilt = v / W * rng.normal(0, 1)
        cx, cy = rng.integers(0, w), rng.integers(0, h)
        ix, iy = np.arange(cx - big, cx + big) % w, np.arange(cy - big, cy + big) % h
        sel = np.ix_(iy, ix)
        # Plaster drags: one side of a sweep is laid thicker, and it thins out along the way
        a = m * rng.uniform(0.25, 0.65) * (0.65 + 0.35 * np.clip(v / W * rng.choice([-2, 2]), -1, 1)) * (0.7 + 0.3 * np.clip(u / L * 2, -1, 1))
        height[sel] = height[sel] * (1 - a) + a * (rng.normal(0, 0.5) + 0.7 * tilt) + 0.22 * lap
        tone[sel] = tone[sel] * (1 - a) + a * rng.normal(0, 1)
        gloss[sel] = gloss[sel] * (1 - a) + a * rng.normal(0, 1)
    height, tone, gloss = (g - blur(g, 0.45 * ppm) for g in (height, tone, gloss))   # nothing broad enough to be seen repeating
    tone, gloss = norm(tone), norm(gloss)
    real = norm(cv2.resize(scan("Plaster002", "height"), (w // 2, h // 2), interpolation=cv2.INTER_AREA))
    real = np.tile(real, (2, 2))
    real = norm(real - blur(real, 0.04 * ppm))
    sand = noise((h, w), 0.004 * ppm, 1.2, 101)
    speck = smooth(noise((h, w), 0.005 * ppm, 2.2, 102), 3.0, 3.9)
    cloud = noise((h, w), 0.22 * ppm, 1.8, 103)
    cloud = norm(cloud - blur(cloud, 0.5 * ppm))
    wave = noise((h, w), 0.17 * ppm, 2.8, 104)
    wave = norm(wave - blur(wave, 0.5 * ppm))
    lum = 1 + 0.026 * np.clip(tone, -2.5, 2.5) + 0.020 * cloud + 0.006 * sand + 0.006 * np.clip(real, -2, 2) - 0.06 * speck
    warm = (0.010 * cloud - 0.010 * np.clip(tone, -2.5, 2.5))[..., None] * np.array([0.4, 0, -1.2], F)
    rgb = np.array(linear(s["colour"]), F) * (lum[..., None] + warm)
    rough = 0.60 + 0.060 * np.clip(gloss, -2.2, 2.2) + 0.015 * sand + 0.03 * np.clip(real, -2, 2) + 0.1 * speck
    hgt = 5.5e-4 * height + 3.2e-4 * wave + 2.0e-5 * real + 0.8e-5 * sand - 8e-5 * speck
    gx = (np.roll(hgt, -1, 1) - np.roll(hgt, 1, 1)) * ppm / 2
    print(f"plaster slope: typical {gx.std():.4f}, steepest one in a hundred {np.percentile(np.abs(gx), 99):.4f}; relief {np.ptp(hgt) * 1000:.2f} mm")
    save("plaster_ivory", match(np.clip(rgb, 0, 1), s["colour"]), rough, hgt)


# ---------------------------------------------------------------- travertine
def bed(w, h, ppm, seed, src=None):
    """One piece of vein-cut travertine, bedding along U. Returns linear colour, roughness, height (metres).
    Seamless, so a piece can be cropped or repeated."""
    n = lambda sy, sx, b, k: noise((h, w), (sy * ppm, sx * ppm), b, seed * 100 + k)
    rng = np.random.default_rng(seed)
    y = np.repeat(np.arange(h, dtype=F)[:, None], w, 1)
    x = np.repeat(np.arange(w, dtype=F)[None], h, 0)
    # Beds are layers of slightly different colour, gently folded
    fold = 0.022 * ppm * n(0.25, 0.9, 2.6, 1) + 0.0055 * ppm * n(0.05, 0.16, 2.2, 2) + 0.0014 * ppm * n(0.012, 0.03, 1.8, 3)
    line = lambda sc, b, k: noise((h, 1), (sc * ppm, 1), b, seed * 100 + k)
    prof = norm(0.9 * line(0.06, 2.0, 4) + 0.7 * line(0.016, 1.8, 5) + 0.35 * line(0.004, 1.4, 6))
    beds = cv2.remap(np.repeat(prof, 4, 1), np.ones_like(x), np.mod(y + fold, h).astype(F), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    # They fade in and out along their length
    beds = beds * (0.75 + 0.35 * n(0.04, 0.35, 2, 7))
    if src is not None:
        g = scan(src, "colour")
        k = 4096 / 1.2 / ppm
        M = np.float32([[k, 0, rng.integers(4096)], [0, k, rng.integers(4096)]])
        g = cv2.GaussianBlur(g, (0, 0), k * .4)
        g = cv2.warpAffine(g, M, (round(1.2 * ppm), round(1.2 * ppm)), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_WRAP)
        g = np.tile(g, (int(np.ceil(h / g.shape[0])), int(np.ceil(w / g.shape[1]))))[:h, :w]
        beds = 0.8 * beds + 0.45 * norm(g - blur(g, 0.15 * ppm))
    cloud = n(0.05, 0.12, 1.9, 8)
    mott = n(0.006, 0.013, 1.5, 9)
    crystal = n(0.0015, 0.002, 1.2, 10)
    # Holes: small, drawn out along the bedding, gathered in some beds. Most are filled and rubbed flat, a few pinholes stay open
    crowd = smooth(-beds + 0.9 * n(0.03, 0.22, 2, 11), 0.35, 2.4)
    a = n(0.0028, 0.0085, 2.2, 12) + 1.05 * crowd
    b = n(0.0065, 0.022, 2.4, 13) + 0.9 * crowd
    fill = np.maximum(smooth(a, 2.05, 2.35), smooth(b, 2.45, 2.65))
    pin = smooth(n(0.0016, 0.003, 2.0, 14) + 0.9 * crowd, 2.85, 3.25)
    rim = np.clip(blur(fill, 0.0012 * ppm) * 2, 0, 1) * (1 - fill)
    t = np.clip(0.55 + 0.115 * beds + 0.05 * cloud + 0.035 * mott + 0.02 * crystal, 0, 1)
    rgb = ramp(t, [(0, "#9C8363"), (0.3, "#BBA685"), (0.55, "#CFC2AC"), (0.8, "#DFD5C3"), (1, "#EBE4D6")])
    warm = (0.03 * n(0.08, 0.3, 2.2, 15) + 0.02 * beds)[..., None] * np.array([0.3, 0, -1], F)
    rgb = rgb * (1 + warm)
    fillc = np.array(linear("#C3B296"), F) * (1 + 0.05 * mott[..., None])
    rgb = rgb * (1 - 0.20 * rim[..., None])
    rgb = rgb * (1 - 0.72 * fill[..., None]) + fillc * 0.72 * fill[..., None]
    rgb = rgb * (1 - 0.72 * pin[..., None])
    rough = 0.40 + 0.025 * cloud + 0.02 * mott - 0.02 * beds + 0.13 * fill + 0.3 * pin
    hgt = -2.5e-5 * fill - 3.5e-4 * pin - 2e-5 * rim + 5e-6 * mott + 3e-6 * crystal
    return rgb, rough, hgt


def travertine_slabs():
    s = SURFACES["travertine_slabs"]
    w, h = s["px"]
    ppm = w / s["tile"][0]
    sw, sh = round(SLAB[0] * ppm), round(SLAB[1] * ppm)
    rgb, rough, hgt = np.zeros((h, w, 3), F), np.zeros((h, w), F), np.zeros((h, w), F)
    rng = np.random.default_rng(7)
    srcs = ["Travertine009", "Travertine007", "Travertine004", "Travertine009"]
    k = 0
    for j in range(h // sh):
        for i in range(w // sw):
            c, r, z = bed(w, sh * 2, ppm, 200 + k, srcs[k % 4])
            ox, oy = rng.integers(w - sw), rng.integers(sh)
            c, r, z = c[oy:oy + sh, ox:ox + sw], r[oy:oy + sh, ox:ox + sw], z[oy:oy + sh, ox:ox + sw]
            if rng.random() < 0.5:
                c, r, z = c[:, ::-1], r[:, ::-1], z[:, ::-1]
            tone = 1 + rng.normal(0, 0.035) + rng.normal(0, 0.012, 3)
            a = np.s_[j * sh:(j + 1) * sh, i * sw:(i + 1) * sw]
            c = match(c, s["colour"], 0.75)
            rgb[a], rough[a], hgt[a] = c * tone, r + rng.normal(0, 0.012), z
            k += 1
    y, x = np.mgrid[0:h, 0:w].astype(F) + 0.5
    d = np.minimum(np.minimum(x % sw, sw - x % sw), np.minimum(y % sh, sh - y % sh)) / ppm    # metres to the nearest slab edge
    px_m = 1 / ppm
    j = np.clip((JOINT / 2 - d) / px_m + 0.5, 0, 1)
    arris = np.clip(1 - (d - JOINT / 2) / 0.0015, 0, 1) * (1 - j)
    grout = np.array(linear("#9F8F78"), F) * (1 + 0.08 * noise((h, w), 0.01 * ppm, 1.5, 230)[..., None])
    rgb = match(rgb, s["colour"])
    rgb = rgb * (1 - j[..., None]) + grout * j[..., None]
    rough = rough * (1 - j) + 0.75 * j
    hgt = hgt * (1 - j) - 5e-4 * j - 1.5e-4 * arris
    save("travertine_slabs", rgb, rough, hgt)


def travertine_plain():
    s = SURFACES["travertine_plain"]
    w, h = s["px"]
    c, r, z = bed(w, h, w / s["tile"][0], 260, "Travertine009")
    save("travertine_plain", match(c, s["colour"]), r, z)


# ---------------------------------------------------------------- marble
def quilt(src, shape, radius, seed, extra=1.0):
    """A new seamless picture from a seamless scan, with no repeats: round patches from other places in the scan are laid
    over it, each cut along the line where the two agree best. src: h x w x channels, already at the final size per pixel."""
    rng = np.random.default_rng(seed)
    h, w = shape
    sh, sw = src.shape[:2]
    out = src[np.ix_(np.arange(h) % sh, np.arange(w) % sw)].copy()
    lo, hi = int(radius * .55), int(radius)
    step = lo * 1.15
    spots = [(0, x) for x in np.arange(0, w, step)] + [(y, 0) for y in np.arange(0, h, step)]      # over the seams first
    if sh < h: spots += [(sh, x) for x in np.arange(step / 2, w, step)]
    if sw < w: spots += [(y, sw) for y in np.arange(step / 2, h, step)]
    n = int(extra * h * w / (np.pi * (radius * .75) ** 2))
    spots += [(rng.uniform(0, h), rng.uniform(0, w)) for _ in range(n)]
    d = np.arange(-hi - 4, hi + 5)
    yy, xx = np.meshgrid(d, d, indexing="ij")
    rr = np.hypot(yy, xx).astype(F)
    th = (np.arctan2(yy, xx) % (2 * np.pi)).astype(F)
    ring = np.argwhere((rr > lo) & (rr < hi))[::97] - hi - 4
    T, R = 720, hi - lo
    ta = np.arange(T) * 2 * np.pi / T
    pr = lo + np.arange(R)
    mx, my = (hi + 4 + np.outer(np.cos(ta), pr)).astype(F), (hi + 4 + np.outer(np.sin(ta), pr)).astype(F)
    for cy, cx in spots:
        cy, cx = int(cy), int(cx)
        old = out[np.ix_((d + cy) % h, (d + cx) % w)]
        o = out[(ring[:, 0] + cy) % h, (ring[:, 1] + cx) % w]
        tries = np.stack([rng.integers(0, sh, 220), rng.integers(0, sw, 220)], 1)
        cost = [((src[(ring[:, 0] + a) % sh, (ring[:, 1] + b) % sw] - o) ** 2).mean() for a, b in tries]
        # never the piece that is there already
        order = np.argsort(cost)
        a, b = tries[order[0 if cost[order[0]] > 1e-4 else 1]]
        new = src[np.ix_((d + a) % sh, (d + b) % sw)]
        e = cv2.GaussianBlur(((new - old) ** 2).sum(2), (0, 0), 1.0)
        p = cv2.remap(e, mx, my, cv2.INTER_LINEAR)                 # rows: angle, columns: radius
        def path(cost0):
            c, back = cost0, np.zeros((T, R), np.int32)
            for t in range(1, T):
                k = np.stack([np.r_[np.inf, c[:-1]], c, np.r_[c[1:], np.inf]])
                m = k.argmin(0)
                back[t] = np.arange(R) + m - 1
                c = k[m, np.arange(R)] + p[t]
            return c, back
        c, back = path(p[0])
        s = int(c.argmin())
        c, back = path(np.where(np.arange(R) == s, 0, 1e9).astype(F))     # close the loop where it started
        r = np.zeros(T, F)
        q = s
        for t in range(T - 1, -1, -1):
            r[t] = lo + q
            q = back[t][q]
        edge = np.interp(th.ravel(), np.r_[ta, 2 * np.pi], np.r_[r, r[0]]).reshape(th.shape).astype(F)
        m = cv2.GaussianBlur((rr < edge).astype(F), (0, 0), 1.0)[..., None]
        out[np.ix_((d + cy) % h, (d + cx) % w)] = old * (1 - m) + new * m
    return out


GROUND = "#1E342B"      # with its veins the stone comes out at the bottle green of the house


def green(w, h, ppm, seed):
    """Dark green serpentine marble. The ground is a scan of the real stone. Foliation and calcite veins all follow the same
    folds, as they do in rock, and run at 45 degrees. Seamless when w = h, and nothing in it repeats."""
    n = lambda sy, sx, b, k: noise((h, w), (sy * ppm, sx * ppm), b, seed * 100 + k)
    rng = np.random.default_rng(seed)
    p = round(1.15 * ppm)
    g = np.power(scan("Marble009", "colour", grey=False), 2.2).astype(F)
    g = quilt(np.sqrt(cv2.resize(g, (p, p), interpolation=cv2.INTER_AREA)), (h, w), .20 * ppm, seed)

    # The folds: everything below is laid out in level bands, then pushed up and down by this
    fold = ppm * (.050 * n(.40, .40, 3.0, 1) + .011 * n(.09, .13, 2.8, 2) + .0028 * n(.018, .026, 2.4, 3) + .0007 * n(.004, .005, 2, 4))
    g = warp(g, 0, fold * .6)
    y = np.mod(np.mgrid[0:h, 0:w][0].astype(F) + fold, h)

    # Ground: rank the scan's brightness, which is nearly black, and spread it over the greens of the house
    lum = g @ np.array([.30, .59, .11], F)
    lum = lum / (blur(lum, .30 * ppm) / lum.mean()) ** .6
    lum = .72 * lum + .28 * blur(lum, .0022 * ppm)
    some = np.sort(lum.ravel()[::16])
    t = np.interp(lum, some, np.linspace(0, 1, some.size)).astype(F)
    leaf = warp(noise((h, w), (.0022 * ppm, .050 * ppm), 1.5, seed * 100 + 20), 0, fold)
    leaf2 = warp(noise((h, w), (.0100 * ppm, .180 * ppm), 1.8, seed * 100 + 21), 0, fold)
    where = smooth(n(.16, .30, 2.4, 22), -.8, 1.0)
    t = .10 + .60 * t ** 1.5 + .045 * leaf * where + .055 * leaf2 + .035 * n(.22, .22, 2.4, 5)
    rgb = ramp(np.clip(t, 0, 1), [(0, "#0A110E"), (.15, "#111E18"), (.35, "#1C3229"), (.58, "#2E4B3F"), (.80, "#4B6859"), (1, "#738B7B")])
    lean = np.clip(.05 * n(.12, .20, 2.4, 7) + .02 * leaf2 + .02, -.05, .12)[..., None] * np.array([1.0, 0, -1.0], F)      # some olive, some cooler
    rgb = rgb * (1 + lean)
    grey = (rgb @ np.array([.2126, .7152, .0722], F))[..., None]
    rgb = rgb + (grey - rgb) * (.42 * smooth(t, .20, .75))[..., None]                 # the lighter mesh is greyer, as serpentine is
    rgb = match(rgb, GROUND)                     # the ground is matched, not the veins, which stay a warm white

    # Calcite. A few veins as wide as a finger that swell and pinch, many thin ones, and threads in swarms beside the wide ones
    def lines(count, width, spread, k, reach):
        """Level lines of their own widths. Returns the calcite and a soft halo round it."""
        m, halo = np.zeros((h, w), F), np.zeros((h, w), F)
        at = (np.arange(count) + rng.uniform(-.38, .38, count)) * h / count
        for i, a in enumerate(at):
            nx = noise((h, w), (.5 * ppm, .035 * ppm), 2.0, seed * 100 + k + 3 * i)
            slow = noise((h, w), (.8 * ppm, .22 * ppm), 2.4, seed * 100 + k + 3 * i + 1)
            wd = width * ppm * np.exp(rng.normal(0, .35) + spread * nx) * smooth(slow, -reach, .9)
            d = np.abs(np.mod(y - a + .5 * h, h) - .5 * h) * (1 + .25 * leaf)
            m = np.maximum(m, smooth(wd - d, -.8, max(.25 * width * ppm, 1.2)))
            halo = np.maximum(halo, np.exp(-d / (.022 * ppm)) * smooth(slow, -reach, .9))
        return m, halo
    big, halo = lines(max(round(h / ppm / .42), 2), .0036, .62, 100, .75)
    thin, _ = lines(round(h / ppm / .11), .0008, .70, 200, .2)
    thread = smooth(leaf + 1.1 * halo + .3 * n(.03, .06, 2, 23), 2.1, 3.0) * smooth(halo, .05, .5)
    cross = np.exp(-(np.abs(warp(n(.10, .10, 2.8, 24), 0, fold * .5)) / .010)) * smooth(n(.16, .16, 2.2, 25), .5, 1.6)      # healed cracks across the grain
    grit = np.clip(.86 + .16 * n(.0018, .0030, 1.3, 26), 0, 1)
    cloud = np.clip(.90 + .10 * n(.010, .020, 1.8, 27), 0, 1)
    pale, sage = np.array(linear("#D3D5C8"), F), np.array(linear("#8FA695"), F)
    vein = np.zeros((h, w), F)
    for m, c in ((.45 * cross, sage), (.62 * thread * grit, sage * .5 + pale * .5), (.55 * thin * grit, sage * .6 + pale * .4), (.93 * big * grit, pale)):
        rgb = rgb * (1 - m[..., None]) + c * cloud[..., None] * m[..., None]
        vein = np.maximum(vein, m)
    rough = .115 + .018 * n(.06, .10, 1.8, 9) + .05 * vein + .010 * n(.004, .004, 1.2, 10)
    hgt = -2e-6 * vein + 1.5e-5 * n(.10, .10, 2.5, 11)
    # Turn level bands into slanting ones: each column slides one step further, which keeps the picture seamless
    slide = (np.arange(w) * h // w)[None]
    rows = (np.arange(h)[:, None] + slide) % h
    turn = lambda q: q[rows, np.arange(w)[None]]
    return turn(rgb).astype(F), turn(np.clip(rough, .05, 1)), turn(hgt)


def marble_green():
    s = SURFACES["marble_green"]
    c, r, z = green(*s["px"], s["px"][0] / s["tile"][0], 300)
    save("marble_green", c, r, z)


def marble_green_bookmatch():
    """Two leaves cut from one block and opened like a book. U = 0 is the seam, so the picture is mirrored about its edge."""
    s = SURFACES["marble_green_bookmatch"]
    w, h = s["px"]
    c, r, z = green(w // 2, h, w / s["tile"][0], 340)
    c, r, z = (np.concatenate([q, q[:, ::-1]], 1) for q in (c, r, z))
    save("marble_green_bookmatch", c, r, z)


# ---------------------------------------------------------------- lacquer, glass, rubber
def lacquer_ivory():
    s = SURFACES["lacquer_ivory"]
    w, h = s["px"]
    ppm = w / s["tile"][0]
    cloud = noise((h, w), 0.10 * ppm, 2.2, 400)
    rgb = np.array(linear(s["colour"]), F) * (1 + 0.006 * cloud + 0.004 * noise((h, w), 0.002 * ppm, 1, 401))[..., None]
    swirl = noise((h, w), (0.05 * ppm, 0.02 * ppm), 1.8, 402)
    rough = 0.16 + 0.018 * swirl + 0.012 * cloud
    ripple = noise((h, w), 0.006 * ppm, 3.5, 403)
    save("lacquer_ivory", match(np.clip(rgb, 0, 1), s["colour"]), rough, 1.6e-6 * ripple + 8e-6 * noise((h, w), 0.08 * ppm, 3, 404))


def glass_smoked():
    s = SURFACES["glass_smoked"]
    w, h = s["px"]
    ppm = w / s["tile"][0]
    rgb = np.ones((h, w, 3), F) * np.array(linear(s["colour"]), F)
    smear = noise((h, w), (0.04 * ppm, 0.09 * ppm), 1.8, 410)
    save("glass_smoked", rgb, 0.06 + 0.012 * smear, 4e-6 * noise((h, w), 0.12 * ppm, 3, 411))


def rubber_black():
    s = SURFACES["rubber_black"]
    w, h = s["px"]
    ppm = w / s["tile"][0]
    grain_ = noise((h, w), 0.0012 * ppm, 2.0, 420)
    cloud = noise((h, w), 0.05 * ppm, 2, 421)
    dust = smooth(noise((h, w), 0.03 * ppm, 1.6, 422), 0.2, 2.6)
    rgb = np.array(linear(s["colour"]), F) * (1 + 0.10 * grain_ + 0.08 * cloud)[..., None]
    rgb = rgb + 0.010 * dust[..., None] * np.array([1.0, 0.93, 0.82], F)
    rough = 0.68 + 0.04 * cloud + 0.04 * grain_ + 0.06 * dust
    save("rubber_black", match(np.clip(rgb, 0, 1), s["colour"]), rough, 1.3e-5 * grain_)


if __name__ == "__main__":
    for name in sys.argv[1:] or SURFACES:
        globals()[name]()
