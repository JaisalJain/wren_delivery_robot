"""Saves Wren's outline from the side and from the front as filled pictures, 0.25 mm per pixel, for compare_outline.py.

    tools/render blender/robot/silhouette.py OUTPUT_FOLDER
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wren import CASTER, WHEEL, build  # noqa: E402

out = Path(sys.argv[sys.argv.index("--") + 1])
out.mkdir(parents=True, exist_ok=True)
P = build("stereo")
V, F = [], []
n = 0
for name, g in P.items():
    spots = {"wheel": [(0, s * WHEEL["y"], WHEEL["radius"]) for s in (1, -1)], "caster": [(s * CASTER["x"], 0, CASTER["radius"]) for s in (1, -1)]}
    spots["metal_wheel"] = spots["wheel"]
    for at in spots.get(name, [(0, 0, 0)]):
        v = g.points() + np.asarray(at)
        V.append(v)
        for f in g.f:
            F += [(n + f[0], n + f[i], n + f[i + 1]) for i in range(1, len(f) - 1)]
        n += len(v)
V = np.vstack(V)
np.savez_compressed(out / "outline.npz", v=V.astype("f4"), f=np.array(F, "i4"))
print("extent", V.min(0).round(4), V.max(0).round(4), "triangles", len(F))
for k, g in P.items():
    if g.count:
        p = g.points()
        print(f"{k:14s} {g.triangles():6d} triangles  {p.min(0).round(4)} {p.max(0).round(4)}")
