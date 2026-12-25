"""A moulding taken round a rectangle, with mitred corners. For picture frames and for the edge of a niche."""
import math

import numpy as np

import kit


def frame(w, h, section, seed, share=None):
    """w, h: outer size, centred on the origin in the XZ plane. section: (from the outer edge inwards, out from the wall, 1 for a narrow
    bevel). V runs along each length, U across the section, both in metres. share: metres of length that one picture covers, for a
    finish whose U takes in the whole section."""
    s, rng = kit.Shape(), np.random.default_rng(seed)
    inset, out = np.array([p[0] for p in section]), np.array([p[1] for p in section])
    girth = np.concatenate([[0], np.cumsum(np.hypot(np.diff(inset), np.diff(out)))])
    slot = [p[2] if len(p) > 2 else 0 for p in section]
    for k in range(4):
        along, half, far = (w, w / 2, h / 2) if k % 2 == 0 else (h, h / 2, w / 2)
        a = k * math.pi / 2
        x, z = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])          # along this side, and inwards
        start = rng.uniform(0, 5)
        pts, uv = [], []
        for t in (-1, 1):
            q = np.outer(t * (half - inset), x) + np.outer(inset - far, z)
            pts.append(np.stack([q[:, 0], -out, q[:, 1]], -1))
            v = t * (half - inset) + along / 2 + start
            uv.append(np.stack([girth / girth[-1], v / share] if share else [girth + .07 * k, v], -1))
        s.grid(np.stack(pts).transpose(1, 0, 2), np.stack(uv).transpose(1, 0, 2), slot)
    return s
