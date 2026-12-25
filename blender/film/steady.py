"""Quietens the last noise of path tracing, which would otherwise shimmer on the panelling from picture to picture.

Each picture is averaged with its neighbours in the same shot, after every point has been followed to where it stood in them. Where a
neighbour shows something else (behind a moving robot, for instance) it is left out, so nothing smears.
"""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

REACH = 3                       # neighbours on each side
ALIKE = 7.0                     # a difference this large, of 255, already counts for little


def _follow(flow, a, b):
    """Where each point of picture a is found in picture b."""
    f = flow.calc(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), None)
    return cv2.GaussianBlur(f, (0, 0), 2)


def _one(job):
    here, others, out = job
    cv2.setNumThreads(1)
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    mine = cv2.imread(str(here))
    base = mine.astype(np.float32)
    total, weight = base.copy(), np.ones(base.shape[:2], np.float32)
    y, x = np.mgrid[0:base.shape[0], 0:base.shape[1]].astype(np.float32)
    for p in others:
        theirs = cv2.imread(str(p))
        f = _follow(flow, mine, theirs)
        moved = cv2.remap(theirs.astype(np.float32), x + f[..., 0], y + f[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        gap = np.abs(cv2.GaussianBlur(moved - base, (0, 0), 1.6)).max(axis=2)
        w = np.exp(-(gap / ALIKE) ** 2)
        total += moved * w[..., None]
        weight += w
    cv2.imwrite(str(out), np.clip(total / weight[..., None] + .5, 0, 255).astype(np.uint8))


def steady(pictures, folder):
    """Writes the quieter pictures into the folder as 000000.png and so on."""
    shot = [p.name[0] for p in pictures]
    jobs = [(p, [pictures[j] for j in range(max(0, i - REACH), min(len(pictures), i + REACH + 1)) if j != i and shot[j] == shot[i]],
             Path(folder) / f"{i:06d}.png") for i, p in enumerate(pictures)]
    with ProcessPoolExecutor(max_workers=8) as pool:
        list(pool.map(_one, jobs))
