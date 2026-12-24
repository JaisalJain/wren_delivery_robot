#!/usr/bin/env python3
"""Tries to fool the tag detector with bad pictures: noise, blur, faint light, glare, and things in front of the tag.

    python3 stress_tags.py [--trials 200000] [--out FOLDER]

Pictures are made up, not simulated, so many thousands can be tried with far more dirt and noise than the simulator
gives. They go through the same detector library, with the settings in config/apriltag.yaml, and through the same rules
that decide whether a reading counts. Prints and saves how often the right tag was read, and every wrong reading.
"""
import argparse
import json
import math
from multiprocessing import Pool
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import yaml
from apriltag import apriltag

from hotel_layout import ROOT, config, layout
from hotel_perception.room_check import RoomCheck, Rules
from hotel_perception.tags import Camera, read

SIZE = 400                                      # pixels, a cut-out of the camera's picture around the tag
PLAN = layout()
IDS = sorted([PLAN["dock"]["tag_id"], *(r["tag_id"] for r in PLAN["rooms"].values())])
LENS = config()["robot"]["camera_resolution"][0] / 2 / math.tan(math.radians(config()["robot"]["camera_hfov"]) / 2)
CAMERA = Camera(LENS, LENS, SIZE / 2, SIZE / 2, SIZE, SIZE)
HERE = Path(__file__).resolve().parent
DETECTOR = yaml.safe_load((HERE.parent / "config" / "apriltag.yaml").read_text())["apriltag"]["ros__parameters"]["detector"]
CHECK = yaml.safe_load((HERE.parent / "config" / "room_check.yaml").read_text())["verify_room"]["ros__parameters"]
RULES = Rules(**{k: v for k, v in CHECK.items() if k in Rules.__dataclass_fields__})
KINDS = ("faint", "noisy", "blurred", "covered", "washed_out", "everything", "no_tag", "false_tag")
_pictures = {}


def tag_picture(tag_id):
    if tag_id not in _pictures:
        whole = cv2.imread(str(ROOT / "assets" / "tags" / f"tag36h11_{tag_id}.png"), cv2.IMREAD_GRAYSCALE)
        _pictures[tag_id] = cv2.resize(whole, (400, 400), interpolation=cv2.INTER_AREA)
    return _pictures[tag_id]


def scene(rng, printed, distance, turn, lift, roll):
    """The printed square on a grey wall, seen from `distance`, turned by the given angles. Linear light, 0 to 1."""
    half = PLAN["tag_size"] * 10 / 8 / 2
    r = cv2.Rodrigues(np.array([lift, turn, roll]))[0]
    corners = (r @ np.array([[-half, -half, 0], [half, -half, 0], [half, half, 0], [-half, half, 0]], float).T).T + [0, 0, distance]
    seen = np.float32(corners[:, :2] / corners[:, 2:] * LENS + SIZE / 2 + rng.uniform(-30, 30, 2))
    n = printed.shape[0]
    m = cv2.getPerspectiveTransform(np.float32([[0, 0], [n, 0], [n, n], [0, n]]), seen)
    big = np.diag([2.0, 2, 1]) @ m      # drawn twice too large and shrunk, for smooth edges
    wall = rng.uniform(0.3, 0.9)
    picture = cv2.warpPerspective(printed.astype(np.float32) / 255, big, (SIZE * 2, SIZE * 2), flags=cv2.INTER_LINEAR, borderValue=wall)
    return cv2.resize(picture, (SIZE, SIZE), interpolation=cv2.INTER_AREA), seen


def cover(rng, picture, seen):
    centre, width = seen.mean(axis=0), np.linalg.norm(seen[0] - seen[1])
    layer = picture.copy()
    for _ in range(rng.integers(1, 4)):
        at = tuple(int(v) for v in centre + rng.uniform(-0.6, 0.6, 2) * width)
        size = tuple(int(v) for v in rng.uniform(0.03, 0.6, 2) * width)
        shade = float(rng.choice([rng.uniform(0, 1), 0.0, 1.0]))
        cv2.ellipse(layer, at, size, float(rng.uniform(0, 180)), 0, 360, shade, -1) if rng.random() < 0.5 else \
            cv2.rectangle(layer, at, (at[0] + size[0], at[1] + size[1]), shade, -1)
    a = rng.choice([1.0, rng.uniform(0.3, 1.0)])
    return a * layer + (1 - a) * picture


def clutter(rng):
    """Black and white blocks and shapes, with no tag among them."""
    cells = int(rng.integers(5, 60))
    picture = cv2.resize(rng.random((cells, cells)).round().astype(np.float32), (SIZE, SIZE), interpolation=cv2.INTER_NEAREST)
    return cover(rng, picture, np.float32([[50, 50], [350, 50], [350, 350], [50, 350]]))


def false_tag(rng):
    """Looks just like a tag, with a black square and white margin, but random squares inside."""
    cells = np.ones((10, 10), np.uint8) * 255
    cells[1:9, 1:9] = 0
    cells[2:8, 2:8] = rng.integers(0, 2, (6, 6)) * 255
    return cv2.resize(cells, (400, 400), interpolation=cv2.INTER_NEAREST)


def make(rng, kind):
    """One picture, and the tag that is really in it (None if there is none)."""
    tag_id = int(rng.choice(IDS))
    printed = false_tag(rng) if kind == "false_tag" else tag_picture(tag_id)
    distance, turn, lift, roll = rng.uniform(0.5, 1.6), rng.uniform(-0.6, 0.6), rng.uniform(-0.1, 0.1), rng.choice(4) * math.pi / 2 + rng.uniform(-0.05, 0.05)
    if kind == "no_tag":
        picture, seen, tag_id = clutter(rng), None, None
    else:
        picture, seen = scene(rng, printed, distance, turn, lift, roll)
        tag_id = None if kind == "false_tag" else tag_id
    light, haze, noise, blur = rng.uniform(0.3, 1.0), 0.0, rng.uniform(0, 3), 0.0
    everything = kind == "everything"
    if kind == "faint" or everything:
        light = 10 ** rng.uniform(-1.3 if everything else -2, -0.3)
    if kind == "noisy" or everything:
        noise = rng.uniform(1, 10 if everything else 30)
    if (kind == "covered" or everything) and seen is not None:
        picture = cover(rng, picture, seen)
    if kind == "washed_out" or everything:
        haze = rng.uniform(0, 0.5) if everything else rng.uniform(0.3, 0.95)
    if kind == "blurred" or everything:
        blur = rng.uniform(0.3, 1.5 if everything else 5.0)
        length = int(rng.integers(1, 5 if everything else 15)) | 1       # a moving camera smears sideways
        picture = cv2.blur(cv2.GaussianBlur(picture, (0, 0), blur), (length, 1))
    slope = 1 + rng.uniform(-0.6, 0.6) * np.linspace(-1, 1, SIZE)[None, :]
    shown = 255 * light * (picture * slope * (1 - haze) + haze) + rng.normal(0, noise, picture.shape)
    return np.clip(shown, 0, 255).astype(np.uint8), tag_id


def work(job):
    seed, trials, kind = job
    cv2.setNumThreads(1)
    rng = np.random.default_rng(seed)
    detector = apriltag(config()["tags"]["family"], threads=1, decimate=DETECTOR["decimate"], refine_edges=DETECTOR["refine"])
    rules = RoomCheck(None, 0.0, RULES)
    rows, wrong_pictures = [], []
    for _ in range(trials):
        picture, truth = make(rng, kind)
        for d in detector.detect(picture):
            if d["id"] not in IDS:
                rows.append((truth, -d["id"] - 1, d["hamming"], d["margin"], False))
                continue
            corners = [SimpleNamespace(x=p[0], y=p[1]) for p in d["lb-rb-rt-lt"]]
            r = read(SimpleNamespace(id=d["id"], hamming=d["hamming"], decision_margin=d["margin"], corners=corners), CAMERA, PLAN["tag_size"])
            counts = r is not None and rules.clear(r)
            rows.append((truth, d["id"], d["hamming"], d["margin"], counts))
            if d["id"] != truth and len(wrong_pictures) < 3:
                wrong_pictures.append((picture, truth, d["id"], d["hamming"], d["margin"]))
    return kind, trials, rows, wrong_pictures


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--trials", type=int, default=200000)
    ap.add_argument("--out", default=str(ROOT / "generated" / "perception"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    each, step = a.trials // len(KINDS), 500
    jobs = [(1000 * k + i, step, kind) for k, kind in enumerate(KINDS) for i in range(max(1, each // step))]
    summary = {k: {"pictures": 0, "right_any": 0, "right_counted": 0, "wrong_with_errors": 0, "wrong_exact": 0, "wrong_counted": 0,
                   "other_family_member": 0, "margins_right": [], "margins_wrong": []} for k in KINDS}
    with Pool(12) as pool:
        for kind, trials, rows, wrong in pool.imap_unordered(work, jobs):
            s = summary[kind]
            s["pictures"] += trials
            for truth, got, hamming, margin, counts in rows:
                if got < 0:
                    s["other_family_member"] += 1
                elif got == truth:
                    s["right_any"] += hamming == 0
                    s["right_counted"] += counts
                    if hamming == 0:
                        s["margins_right"].append(margin)
                else:
                    s["wrong_with_errors"] += hamming > 0
                    s["wrong_exact"] += hamming == 0
                    s["wrong_counted"] += counts
                    s["margins_wrong"].append(margin)
            for i, (picture, truth, got, hamming, margin) in enumerate(wrong):
                cv2.imwrite(str(out / f"wrong_{kind}_{truth}_read_as_{got}_h{hamming}_m{margin:.0f}_{i}.png"), picture)
    for kind, s in summary.items():
        right, wrong = s.pop("margins_right"), s.pop("margins_wrong")
        s["margin_right_1st_percentile"] = round(float(np.percentile(right, 1)), 1) if right else None
        s["margin_wrong_max"] = round(max(wrong), 1) if wrong else None
        print(f"{kind:11s}", s)
    total = sum(s["wrong_counted"] for s in summary.values())
    exact = sum(s["wrong_exact"] for s in summary.values())
    print(f"pictures {sum(s['pictures'] for s in summary.values())}, wrong readings that would count: {total}, wrong but undamaged: {exact}")
    (out / "stress_tags.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
