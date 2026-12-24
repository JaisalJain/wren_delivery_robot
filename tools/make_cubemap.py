#!/usr/bin/env python3
"""Packs six square pictures into the .dds cube map that Gazebo uses for reflections on brass and polished stone.

    python3 tools/make_cubemap.py FOLDER OUTPUT.dds [--size 512]

FOLDER holds east.png, west.png, north.png, south.png, up.png and down.png, rendered in Blender from one point with a
90 degree square camera. east is +X, north is +Y, up is +Z. Camera rotations in Blender (degrees, XYZ):
    east 90,0,-90   west 90,0,90   north 90,0,0   south 90,0,180   up 180,0,0   down 0,0,0
Smaller copies are added so rough metal gets blurred reflections.
"""
import argparse
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

# Slot order in the file and how each picture is turned. Measured against a Blender mirror ball; do not "tidy up".
FACES = [("east", Image.Transpose.ROTATE_270), ("west", Image.Transpose.ROTATE_90), ("north", None),
         ("south", Image.Transpose.ROTATE_180), ("down", None), ("up", Image.Transpose.ROTATE_180)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--size", type=int, default=512)
    a = ap.parse_args()
    n = a.size
    if n & (n - 1):
        sys.exit("--size must be a power of two")
    missing = [f for f, _ in FACES if not (a.folder / f"{f}.png").exists()]
    if missing:
        sys.exit("missing pictures: " + ", ".join(f + ".png" for f in missing))
    levels = n.bit_length()
    body = b""
    for name, turn in FACES:
        im = Image.open(a.folder / f"{name}.png").convert("RGBA").resize((n, n), Image.LANCZOS)
        if turn is not None:
            im = im.transpose(turn)
        px = np.asarray(im).astype("f4")
        while True:
            body += np.clip(px[..., [2, 1, 0, 3]] + 0.5, 0, 255).astype("u1").tobytes()
            if len(px) == 1:
                break
            px = (px[0::2, 0::2] + px[1::2, 0::2] + px[0::2, 1::2] + px[1::2, 1::2]) / 4
    flags = 0x1 | 0x2 | 0x4 | 0x8 | 0x1000 | 0x20000
    header = struct.pack("<4s7I44x", b"DDS ", 124, flags, n, n, n * 4, 0, levels)
    header += struct.pack("<2I4x5I", 32, 0x41, 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000)
    header += struct.pack("<2I12x", 0x1000 | 0x8 | 0x400000, 0xFE00)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_bytes(header + body)
    print(f"wrote {a.output}  ({n} px, {levels} levels)")


if __name__ == "__main__":
    main()
