"""Writes light with values above 1 as a compressed .dds picture (BC6H, one byte per pixel) that Gazebo reads as a light map.

    write(path, rgb)      rgb: float array [height, width, 3], first row at the top, sides multiples of four

Gazebo shows surface colour x light map / pi. An ordinary 8-bit picture stops at 1 and so could light nothing to more
than a third of its own colour.
"""
import struct
from pathlib import Path

import numpy as np

WEIGHTS = np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64])
# Block layouts with one colour line: (bits of the first end, bits of the step to the second end, mode bits)
MODES = [(16, 4, 0b01111), (12, 8, 0b01011), (11, 9, 0b00111), (10, 10, 0b00011)]


def _unquantise(q, bits):
    if bits >= 15:
        return q
    top = (1 << bits) - 1
    return np.where(q == 0, 0, np.where(q == top, 0xFFFF, ((q << 16) + 0x8000) >> bits))


def _blocks(rgb):
    """[blocks, 16, 3] in the format's own scale, where equal steps look about equally large."""
    h, w = rgb.shape[:2]
    half = np.clip(rgb, 0, 65000).astype("f2").view("u2").astype("i8")
    v = np.minimum(half * 64 // 31 + 1, 0xFFFF) * (half > 0)
    return v.reshape(h // 4, 4, w // 4, 4, 3).swapaxes(1, 2).reshape(-1, 16, 3)


def encode(rgb):
    px = _blocks(np.asarray(rgb, "f4"))
    n = len(px)
    mean = px.mean(1, keepdims=True)
    d = px - mean
    axis = np.ones((n, 3)) / 3 ** .5
    cov = np.einsum("nki,nkj->nij", d, d)
    for _ in range(6):                                      # the line through the block's colours
        axis = np.einsum("nij,nj->ni", cov, axis) + 1e-6
        axis /= np.linalg.norm(axis, axis=1, keepdims=True)
    t = np.einsum("nki,ni->nk", d, axis)
    a, b = (np.clip(mean[:, 0] + t.min(1)[:, None] * axis, 0, 65535), np.clip(mean[:, 0] + t.max(1)[:, None] * axis, 0, 65535))
    best = np.full(n, np.inf)
    out = np.zeros((n, 2), "u8")
    for bits, step, code in MODES:
        shift = 16 - bits
        qa, qb = (np.clip(np.floor(e / (1 << shift)).astype("i8"), 0, (1 << bits) - 1) for e in (a, b))
        if step < bits:                                     # the second end is stored as a small step from the first
            lim = 1 << (step - 1)
            fits = (np.abs(qb - qa) < lim).all(1)
        else:
            fits = np.ones(n, bool)
        ua, ub = _unquantise(qa, bits), _unquantise(qb, bits)
        line = (ua[:, None] * (64 - WEIGHTS[None, :, None]) + ub[:, None] * WEIGHTS[None, :, None] + 32) >> 6
        err = ((px[:, :, None] - line[:, None]) ** 2).sum(-1).astype("f8")
        idx = err.argmin(2)
        cost = np.where(fits, np.take_along_axis(err, idx[..., None], 2).sum((1, 2)), np.inf)
        use = cost < best
        if not use.any():
            continue
        flip = idx[:, 0] > 7                                # the first index has one bit less, so it must be small
        qa, qb = np.where(flip[:, None], qb, qa), np.where(flip[:, None], qa, qb)
        idx = np.where(flip[:, None], 15 - idx, idx)
        second = ((qb - qa) & ((1 << step) - 1)) if step < bits else qb
        lo, hi, pos = np.zeros(n, "u8"), np.zeros(n, "u8"), 0

        def put(v, width):
            nonlocal lo, hi, pos
            v = v.astype("u8")
            if pos < 64:
                lo |= v << np.uint64(pos)
                if pos + width > 64:
                    hi |= v >> np.uint64(64 - pos)
            else:
                hi |= v << np.uint64(pos - 64)
            pos += width
        put(np.full(n, code), 5)
        for c in range(3):
            put(qa[:, c] & 1023, 10)
        for c in range(3):
            put(second[:, c], step)
            for k in range(bits - 1, 9, -1):                # the upper bits come highest first
                put(qa[:, c] >> k & 1, 1)
        put(idx[:, 0], 3)
        for k in range(1, 16):
            put(idx[:, k], 4)
        assert pos == 128
        out[use] = np.column_stack([lo, hi])[use]
        best = np.where(use, cost, best)
    return out.tobytes()


def _levels(im, most=99):
    """The picture and its smaller and smaller copies, packed one after the other."""
    body, levels = [], 0
    while True:
        levels += 1
        H, W = im.shape[:2]
        pad = np.pad(im, ((0, -H % 4), (0, -W % 4), (0, 0)), "edge")
        rows = max(4, 256)                                  # in strips, to keep memory low
        body += [encode(pad[y:y + rows]) for y in range(0, len(pad), rows)]
        if H == 1 and W == 1 or levels == most:
            break
        if H > 1:
            im = (im[0::2] + im[1::2]) / 2
        if W > 1:
            im = (im[:, 0::2] + im[:, 1::2]) / 2
    return b"".join(body), levels


def _save(path, h, w, levels, body, cube):
    head = struct.pack("<4s7I44x", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000, h, w, (h // 4) * (w // 4) * 16, 0, levels)
    head += struct.pack("<2I4s5I", 32, 0x4, b"DX10", 0, 0, 0, 0, 0) + struct.pack("<2I12x", 0x1000 | 0x8 | 0x400000, 0xFE00 * cube)
    head += struct.pack("<5I", 95, 3, 4 * cube, 1, 0)       # unsigned BC6H, flat or cube
    Path(path).write_bytes(head + body)


def write(path, rgb):
    """Only the first smaller copies are kept: in the others, light would run from one surface into its neighbour."""
    im = np.asarray(rgb, "f4")
    h, w = im.shape[:2]
    if h % 4 or w % 4:
        raise ValueError("sides must be multiples of four")
    body, levels = _levels(im, 3)
    _save(path, h, w, levels, body, 0)


# Slot order and turns as in tools/make_cubemap.py, which were measured against a mirror ball
FACES = (("east", 3), ("west", 1), ("north", 0), ("south", 2), ("down", 0), ("up", 2))


def write_cube(path, sides, size):
    """sides: east, west, north, south, up, down as float arrays, first row at the top, each a multiple of size."""
    body = []
    for name, turns in FACES:
        im = np.asarray(sides[name], "f4")
        k = im.shape[0] // size
        im = np.rot90(im.reshape(size, k, size, k, 3).mean((1, 3)), turns)
        packed, levels = _levels(im)
        body.append(packed)
    _save(path, size, size, levels, b"".join(body), 1)
