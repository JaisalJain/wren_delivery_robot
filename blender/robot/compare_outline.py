#!/usr/bin/env python3
"""Lays Wren's outline over the owner's drawing and measures the difference in millimetres.

    tools/render blender/robot/silhouette.py FOLDER
    python3 blender/robot/compare_outline.py FOLDER OUTPUT_FOLDER

Side view: one scale for both axes, taken from the drawing's own 178 mm and 192 mm dimension lines, times three.
Front view: heights as in the side view. Widths are fitted to the 138 mm label, because the front view is drawn narrower
than it is labelled.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as nd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from layout import derive, load  # noqa: E402

robot = derive(load())["robot"]
src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
cad = cv2.imread(str(ROOT / "assets/reference/robot_cad.png"), cv2.IMREAD_GRAYSCALE)
ink = 255.0 - cad


def line_x(x0, x1, y0, y1):
    p = ink[y0:y1, x0:x1].mean(0)
    p[p < 0.5 * p.max()] = 0
    return x0 + float((p * np.arange(len(p))).sum() / p.sum())


def line_y(y0, y1, x0, x1):
    p = ink[y0:y1, x0:x1].mean(1)
    p[p < 0.5 * p.max()] = 0
    return y0 + float((p * np.arange(len(p))).sum() / p.sum())


xa, xb = line_x(486, 500, 160, 340), line_x(722, 736, 160, 340)
ya, yb = line_y(115, 128, 715, 755), line_y(370, 383, 715, 755)
sx, sz = 0.178 * 3 / (xb - xa), 0.192 * 3 / (yb - ya)
print(f"side view: dimension lines at x {xa:.1f} and {xb:.1f}, y {ya:.1f} and {yb:.1f} px")
print(f"three times size: {sx * 1000:.3f} mm per px across, {sz * 1000:.3f} mm per px up")


def drawn(x0, x1, y0, y1, up=8):
    """Filled outline of one view of the drawing: a mask, and the pixel size of its grid."""
    a = nd.zoom(cad[y0:y1, x0:x1].astype(float), up, order=3) < 150
    lab, _ = nd.label(a, np.ones((3, 3)))
    k = np.argmax(np.bincount(lab.ravel())[1:]) + 1
    m = nd.binary_fill_holes(nd.binary_closing(lab == k, iterations=6))
    m = nd.binary_erosion(m, iterations=up // 2)                    # to the middle of the drawn line
    ys, xs = np.where(m)
    return m, x0, y0, up, (xs.min() / up + x0, xs.max() / up + x0)


PX = 0.00025
W, HT = int(0.62 / PX), int(0.70 / PX)
to_px = lambda a, z: (((a + 0.31) / PX), ((0.665 - z) / PX))


def warp(view, ax, az):
    """Brings a drawn view onto the common grid. ax maps pixel x to metres, az pixel y to metres."""
    m, x0, y0, up, _ = view
    gx, gy = np.meshgrid(np.arange(W), np.arange(HT))
    a, z = gx * PX - 0.31, 0.665 - gy * PX
    px, py = (a - ax[1]) / ax[0], (z - az[1]) / az[0]
    return cv2.remap(m.astype("u1") * 255, ((px - x0) * up).astype("f4"), ((py - y0) * up).astype("f4"), cv2.INTER_LINEAR) > 127


mesh = np.load(src / "outline.npz")


def cast(axis):
    img = np.zeros((HT, W), "u1")
    x, y = to_px(mesh["v"][:, axis], mesh["v"][:, 2])
    p = np.stack([x, y], 1)[mesh["f"]]
    for t in np.round(p * 16).astype("i4"):
        cv2.fillConvexPoly(img, t, 255, cv2.LINE_8, 4)
    return nd.binary_fill_holes(cv2.morphologyEx(img, cv2.MORPH_CLOSE, np.ones((3, 3), "u1")) > 0)


def edge(m):
    c, _ = cv2.findContours(m.astype("u1"), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    big = [k for k in c if cv2.contourArea(k) > 40]
    if len(big) != 1:
        raise SystemExit(f"The outline is in {len(big)} pieces, so one can see through Wren between them. Close the gap first.")
    return big[0][:, 0, :]


def compare(name, ref, wren, regions, mirrored=False):
    """Distance from every point of the drawn outline to Wren's; positive where Wren stands further out."""
    e = edge(wren)
    canvas = np.ones_like(ref, "u1"); canvas[e[:, 1], e[:, 0]] = 0
    dist = cv2.distanceTransform(canvas, cv2.DIST_L2, 5) * PX * 1000
    r = edge(ref)
    d = dist[r[:, 1], r[:, 0]] * np.where(wren[r[:, 1], r[:, 0]], 1, -1)
    a, z = r[:, 0] * PX - 0.31, 0.665 - r[:, 1] * PX
    rows = {}
    left = np.ones(len(r), bool)
    for label, test in regions:
        k = left & test(a, z)
        left &= ~k
        if k.any():
            v = d[k]
            worst = int(np.argmax(np.abs(v)))
            rows[label] = dict(mean_abs_mm=round(float(np.abs(v).mean()), 1), p95_mm=round(float(np.percentile(np.abs(v), 95)), 1),
                               worst_mm=round(float(v[worst]), 1), worst_at=[round(float(a[k][worst]), 3), round(float(z[k][worst]), 3)])
            print(f"  {label:34s} mean {rows[label]['mean_abs_mm']:5.1f}   95 % within {rows[label]['p95_mm']:5.1f}   worst {rows[label]['worst_mm']:+6.1f} mm at {rows[label]['worst_at']}")
    return rows


def picture(name, ref, wren, view, ax, az, notes, flip):
    gx, gy = np.meshgrid(np.arange(W), np.arange(HT))
    a, z = gx * PX - 0.31, 0.665 - gy * PX
    lines = cv2.remap(cad, ((a - ax[1]) / ax[0]).astype("f4"), ((z - az[1]) / az[0]).astype("f4"), cv2.INTER_CUBIC, borderValue=255)
    img = cv2.cvtColor(np.clip(lines.astype(float) * 0.5 + 127, 0, 255).astype("u1"), cv2.COLOR_GRAY2BGR)
    tint = img.copy(); tint[wren] = (150, 190, 235)
    img = cv2.addWeighted(img, 0.72, tint, 0.28, 0)
    cv2.polylines(img, [edge(ref).reshape(-1, 1, 2)], True, (60, 60, 60), 3, cv2.LINE_AA)
    cv2.polylines(img, [edge(wren).reshape(-1, 1, 2)], True, (40, 60, 200), 5, cv2.LINE_AA)
    if flip:
        img = img[:, ::-1].copy()
    pad = np.full((70 + 52 * len(notes), W, 3), 255, "u1")
    for i, t in enumerate(notes):
        cv2.putText(pad, t, (40, 70 + 52 * i), cv2.FONT_HERSHEY_SIMPLEX, 1.15, (50, 50, 50), 2, cv2.LINE_AA)
    img = np.vstack([img, pad])
    cv2.imwrite(str(out / f"outline_{name}.png"), cv2.resize(img, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA))


result = dict(scale_mm_per_px=[round(sx * 1000, 4), round(sz * 1000, 4)])
az = (-sz, yb * sz)
# side: x forward is to the left in the drawing
view = drawn(496, 724, 90, 385)
ax = (-sx, 0.267 + xa * sx)
ref, wren = warp(view, ax, az), cast(0)
H, TOP = robot["body_height"], robot["total_height"]
print("SIDE")
result["side"] = compare("side", ref, wren, [
    ("turret", lambda a, z: z > H + 0.003),
    ("front, screen and roof", lambda a, z: (z > 0.205) & (a > -0.17)),
    ("back wall and roof overhang", lambda a, z: z > 0.205),
    ("base above the bumper, front", lambda a, z: (z > 0.078) & (a > 0)),
    ("base above the bumper, back", lambda a, z: z > 0.078),
    ("bumper and below", lambda a, z: z > -1)])
picture("side", ref, wren, view, ax, az, [
    "Grey: the drawing at 3 x, one scale for both axes. Red: Wren.",
    "On purpose: the base and the back are longer than drawn, because the drawing's outline",
    f"measures {(view[4][1] - view[4][0]) * sx * 1000:.0f} mm at this scale but is labelled 534 mm, the length in the layout.",
    "On purpose: two driven wheels in the middle instead of four, under a skirt."], True)
# front
view = drawn(145, 302, 90, 385)
wx = robot["width"] / (view[4][1] - view[4][0])
ax = (wx, -wx * (view[4][0] + view[4][1]) / 2)
ref, wren = warp(view, ax, az), cast(1)
print("FRONT")
result["front"] = compare("front", ref, wren, [
    ("turret", lambda a, z: z > H + 0.003),
    ("roof edge and body sides", lambda a, z: z > 0.205),
    ("base above the bumper", lambda a, z: z > 0.078),
    ("bumper and below", lambda a, z: z > -1)])
picture("front", ref, wren, view, ax, az, [
    "Grey: the drawing. Red: Wren. Heights at 3 x, as in the side view.",
    f"Widths fitted to the 138 mm label: the front view is drawn {(view[4][1] - view[4][0]) * sx * 1000 / 3:.0f} mm wide at the drawing's own scale.",
    "The turret is round, so it keeps the side view's diameter and looks narrower here."], False)
v = mesh["v"]
result["size_mm"] = [round(float(x), 1) for x in (v.max(0) - v.min(0)) * 1000]
result["triangles"] = int(len(mesh["f"]))
print("Wren measures", result["size_mm"], "mm; layout:", [robot["length"] * 1000, robot["width"] * 1000, robot["total_height"] * 1000])
(out / "outline.json").write_text(json.dumps(result, indent=1))
