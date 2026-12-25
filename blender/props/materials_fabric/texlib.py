"""Shared helpers for drawing tileable fabric textures with numpy. All colours inside are linear light."""
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "assets" / "downloads" / "materials_fabric"
OUT = ROOT / "assets" / "props" / "materials_fabric" / "textures"
GZ = OUT / "gazebo"
TILE = 0.5          # metres covered by one UV unit of every repeating fabric

Image.MAX_IMAGE_PIXELS = None

# The palette in docs/DESIGN.md
PALETTE = dict(ivory="#E9E1D3", travertine="#CFC2AC", walnut="#4A2F20", green="#1F3A30", ochre="#B98A3E", rust="#9A4B2F",
               brass="#A88452")


def lin(c):
    """'#RRGGBB' or an sRGB array 0..1 to linear light."""
    if isinstance(c, str):
        c = np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)]) / 255.0
    c = np.asarray(c, dtype=np.float32)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def load(path, size=None, gray=False):
    im = Image.open(path)
    if gray or im.mode in ("I", "I;16", "F"):
        a = np.asarray(im).astype(np.float32)
        a = a if a.ndim == 2 else a[..., :3].mean(-1)
        a /= 65535.0 if a.max() > 255 else 255.0
    else:
        a = np.asarray(im.convert("RGB")).astype(np.float32) / 255.0
    return resize(a, size) if size else a


def resize(a, size):
    """size = (width, height). Area-correct both ways."""
    if a.ndim == 2:
        return np.asarray(Image.fromarray(a.astype(np.float32), "F").resize(size, Image.LANCZOS))
    return np.stack([resize(a[..., k], size) for k in range(a.shape[-1])], -1)


def save(a, name, colour=True, q=94, folder=OUT):
    folder.mkdir(parents=True, exist_ok=True)
    a = srgb(a) if colour else np.clip(a, 0, 1)
    im = Image.fromarray((a * 255 + 0.5).astype(np.uint8))
    p = folder / name
    im.save(p, **({"quality": q, "subsampling": 0} if p.suffix == ".jpg" else {"optimize": True}))
    print(f"{p.relative_to(ROOT)}  {im.size[0]}x{im.size[1]}  {p.stat().st_size / 1e6:.2f} MB  mean {a.reshape(-1, a.shape[-1] if a.ndim == 3 else 1).mean(0, dtype=np.float64).round(3)}")
    return p


def noise(shape, scale, seed, octaves=1, falloff=0.5, wrap=(True, True)):
    """Smooth random field, zero mean and unit variance, repeating at the edges. scale = feature size in pixels, or (sy, sx)."""
    rng = np.random.default_rng(seed)
    sy, sx = scale if isinstance(scale, (tuple, list)) else (scale, scale)
    total = np.zeros(shape, np.float32)
    amp = 1.0
    fy, fx = np.fft.fftfreq(shape[0])[:, None], np.fft.rfftfreq(shape[1])[None]
    for _ in range(octaves):
        w = np.fft.rfft2(rng.standard_normal(shape).astype(np.float32))
        w *= np.exp(-2 * (np.pi ** 2) * ((fy * sy * 0.4) ** 2 + (fx * sx * 0.4) ** 2))
        w[0, 0] = 0
        n = np.fft.irfft2(w, s=shape).astype(np.float32)
        total += amp * n / (n.std() + 1e-9)
        amp *= falloff
        sy, sx = sy / 2, sx / 2
    return total / total.std()


def blur(a, s):
    return ndi.gaussian_filter(a, s if a.ndim == 2 else (s, s, 0), mode="wrap")


def normal(h, metres_per_px, strength=1.0):
    """Tangent-space normal map (OpenGL, green up) from a height field in metres that repeats at the edges."""
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / (2 * metres_per_px) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / (2 * metres_per_px) * strength
    n = np.stack([-dx, dy, np.ones_like(h)], -1)          # row 0 is the top of the picture, so +V is up
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n


def pack_n(n):
    return n * 0.5 + 0.5


def unpack_n(t):
    n = t * 2 - 1
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def add_normals(a, b):
    """Lay detail normals b over base normals a."""
    n = np.stack([a[..., 0] * b[..., 2] + b[..., 0] * a[..., 2], a[..., 1] * b[..., 2] + b[..., 1] * a[..., 2], a[..., 2] * b[..., 2]], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def shrink_normals(n, size):
    return pack_n(unpack_n(resize(pack_n(n), size)))


def flatten(a, sigma):
    """Take out slow light and dark areas from a scan, leaving detail around 1."""
    lum = a if a.ndim == 2 else a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    m = blur(lum, sigma)
    return lum / np.maximum(m, 1e-4)


def ao_from_height(h, metres_per_px, radii=(0.0004, 0.001, 0.003), depth=1.0):
    """Cheap shading of hollows: how far a point lies under its surroundings."""
    out = np.ones_like(h)
    for r in radii:
        d = (blur(h, max(r / metres_per_px, 0.6)) - h) / r
        out *= 1 - np.clip(d * 0.35 * depth, 0, 0.6)
    return out


def rough_png(r, name, folder=OUT):
    """Roughness goes in the green channel (glTF layout, blue = metal = 0)."""
    z = np.zeros_like(r)
    return save(np.stack([np.ones_like(r), r, z], -1), name, colour=False, folder=folder)
