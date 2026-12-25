#!/usr/bin/env python3
"""Draws how the runner's pile lies along the whole corridor and wing: the last vacuuming, and people since. 1 cm per pixel.

Red and green hold the direction in which the pile was last pushed, east and north, 0.5 meaning untouched. The shader makes pile
that leans away from the camera paler and pile that leans towards it darker, as real cut pile does, so the marks change with the
view. It covers the runner once, so nothing in it can repeat.
"""
import sys

import numpy as np

from texlib import OUT, ROOT, blur, noise

sys.path.insert(0, str(ROOT / "tools"))
import layout  # noqa: E402

CM = 0.01
SWEEP = 0.29                    # width of the vacuum cleaner's head


def plan():
    b = layout.load()["building"]
    cor, wing = b["corridor"], b["wing"]
    cy, cx = sum(cor["y"]) / 2, sum(wing["x"]) / 2
    return cor["x"][0] + 0.12, cx - 0.9, cx + 0.9, cy - 0.9, cy + 0.9, wing["y"][1] - 0.38


def soft(x, w):
    return np.clip(x / w * 0.5 + 0.5, 0, 1)


def main():
    rng = np.random.default_rng(21)
    x0, xw, x1, y0, yc, y1 = plan()
    w, h = round((x1 - x0) / CM), round((y1 - y0) / CM)
    x, y = np.meshgrid(x0 + (np.arange(w) + 0.5) * CM, y1 - (np.arange(h) + 0.5) * CM)
    n = lambda scale, seed, o=1: noise((h, w), scale, seed, o)
    lay = np.zeros((h, w, 2), np.float32)

    def sweep(across, along, seed):
        """Passes side by side, up and back, each a little crooked and pressed a little differently."""
        r = np.random.default_rng(seed)
        out = np.zeros((h, w), np.float32)
        edge, k = -0.05, 0
        while edge < 1.85:
            wide = SWEEP * r.uniform(0.80, 1.08)
            wob = 0.012 * n(260, seed + k) + 0.006 * n(70, seed + 40 + k)
            band = soft(across - edge - wob, 0.035) * soft(edge + wide + wob - across, 0.035)
            force = r.uniform(0.55, 1.0) * (0.72 + 0.28 * np.sin(along * r.uniform(0.5, 0.9) + r.uniform(0, 6)))
            out += (1 if k % 2 else -1) * band * force
            edge, k = edge + wide, k + 1
        return out

    # the corridor is swept along its length right through the turn, then the wing from there on
    turn = soft(y - yc + 0.10 * n(90, 5), 0.10) * (x > xw)
    lay[..., 0] += sweep(y - y0, x, 100) * (1 - turn)
    lay[..., 1] += sweep(x - xw, y, 200) * turn
    # walked over since: the marks fade, most of all along the middle
    middle = np.where(turn < 0.5, np.exp(-((y - (y0 + yc) / 2) / 0.42) ** 2), np.exp(-((x - (xw + x1) / 2) / 0.42) ** 2))
    kept = np.clip(0.80 - 0.42 * middle + 0.24 * n(75, 6, 2), 0.12, 1)
    lay *= kept[..., None]
    lay += np.stack([n(16, 7, 2), n(16, 8, 2)], -1) * 0.13 + np.stack([n(60, 9, 2), n(60, 10, 2)], -1) * 0.12

    def step(px, py, ang, left, force):
        """One footfall: heel and ball press the pile the way the walker went."""
        c, s = np.cos(ang), np.sin(ang)
        px, py = px - s * 0.085 * (1 if left else -1), py + c * 0.085 * (1 if left else -1)
        i0, i1 = int((y1 - py) / CM) - 22, int((y1 - py) / CM) + 22
        j0, j1 = int((px - x0) / CM) - 22, int((px - x0) / CM) + 22
        if i0 < 0 or j0 < 0 or i1 > h or j1 > w:
            return
        X, Y = x[i0:i1, j0:j1] - px, y[i0:i1, j0:j1] - py
        u, v = X * c + Y * s, -X * s + Y * c
        ball = np.exp(-((u - 0.055) / 0.062) ** 2 - (v / 0.040) ** 2)
        heel = np.exp(-((u + 0.095) / 0.036) ** 2 - (v / 0.030) ** 2)
        m = np.clip(ball + 0.9 * heel, 0, 1)[..., None] * force
        p = lay[i0:i1, j0:j1]
        p[:] = p * (1 - m) + m * np.array([c, s]) * 0.85

    def walk(pts, force):
        pts = [np.array(p, float) for p in pts]
        left = rng.random() < 0.5
        for p, q in zip(pts, pts[1:]):
            d = q - p
            ln, ang = np.hypot(*d), np.arctan2(d[1], d[0])
            for t in np.arange(0, ln, 0.68):
                at = p + d / ln * t + rng.normal(0, 0.018, 2)
                step(*at, ang + rng.normal(0, 0.07) + (0.09 if left else -0.09), left, force * rng.uniform(0.6, 1.0))
                left = not left

    c, d = (y0 + yc) / 2, (xw + x1) / 2
    walk([(x0 + 0.3, c - 0.16), (x0 + 6, c + 0.10), (xw, c - 0.05), (d - 0.1, yc + 0.4), (d + 0.12, y1 - 1.2)], 0.50)
    walk([(d - 0.22, y1 - 0.8), (d - 0.2, yc + 0.5), (xw - 0.3, c + 0.28), (x0 + 5, c + 0.24), (x0 + 0.4, c + 0.12)], 0.42)
    walk([(x0 + 0.3, c + 0.34), (x0 + 5.6, c + 0.38), (x0 + 6.4, yc - 0.1)], 0.45)
    walk([(x0 + 8.4, y0 + 0.1), (x0 + 7.6, c - 0.35), (x0 + 0.4, c - 0.42)], 0.42)
    lay = blur(np.clip(lay, -1, 1), 0.8)
    on = ((y < yc) | (x > xw))[..., None]
    lay = np.where(on, lay, 0)
    img = np.concatenate([lay * 0.5 + 0.5, np.full((h, w, 1), 0.5, np.float32)], -1)
    from PIL import Image
    p = OUT / "runner_lay.jpg"
    Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)).save(p, quality=94, subsampling=0)
    print(p.name, w, "x", h, f"{p.stat().st_size / 1e6:.2f} MB, spread {lay[..., 0][on[..., 0]].std():.3f}")


if __name__ == "__main__":
    main()
