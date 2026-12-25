#!/usr/bin/env python3
"""Drives to rooms and measures how: does it arrive, does it touch anything, and does the motion look calm?

    tools/simrun --time 1500 trips -- python3 src/hotel_navigation/test/check_trips.py --out generated/trips
    ... --rooms 24               three trips to every room in mixed order
    ... --judge RUN.json.gz      look at an earlier recording again

Everything is measured on Gazebo's true position.
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from support import measure  # noqa: E402
from support import geometry as geo  # noqa: E402
from support.plan import LAYOUT, ROOMS  # noqa: E402
from support.recording import Run  # noqa: E402

TOUR = [103, 107, 108, 101, 106, 102, 105, 104]


def mixed(times, seed):
    order, dice = ROOMS * times, random.Random(seed)
    while True:
        dice.shuffle(order)
        if all(a != b for a, b in zip(order, order[1:])):
            return order


def drive(args):
    from support.robot import Simulation
    rooms = TOUR if args.rooms <= 8 else mixed(args.rooms // 8, args.seed)
    rooms = [int(r) for r in args.only.split(",")] if args.only else rooms[: args.rooms]
    sim = Simulation("plain")
    sim.start()
    r = sim.recorder
    try:
        out = sim.undock()
        print("undock:", out, flush=True)
        for number, room in enumerate(rooms, 1):
            started = r.now
            out = sim.go_to_room(room)
            t = r.now
            r.mark("trip", [started, t, room, str(out), out.ended])
            distance, angle = measure.pose_error(r.pose, LAYOUT["rooms"][room]["stop"])
            print(f"{number:2} to {room}: {out}, {out.ended - started:.0f} s, {1000 * distance:.0f} mm and {angle:.2f} deg off", flush=True)
    finally:
        run = r.run()
        sim.stop()
        run.save(args.out / f"{args.name}.run.json.gz")
    return run


def shape(run, start, end):
    """What a guest would see, for one trip."""
    m = measure.motion(run)
    m = m[(m[:, 0] >= start) & (m[:, 0] <= end)]
    t, v, w = m[:, 0], m[:, 1], m[:, 3]
    rolling = v > 0.15
    # Swings: the turning changes sides, and goes at least 0.04 rad/s to each
    side, swings = 0, 0
    for k in np.flatnonzero(rolling):
        now = 1 if w[k] > 0.04 else -1 if w[k] < -0.04 else 0
        if now and now != side:
            swings += side != 0
            side = now
    way = float(np.abs(v).sum() * measure.STEP)
    going = np.flatnonzero(np.abs(v) > 0.05)
    stops, still = 0, 0
    if len(going):
        for x in (np.hypot(v, m[:, 2]) < 0.02)[going[0]:going[-1]] & (np.abs(w) < 0.05)[going[0]:going[-1]]:
            still = still + 1 if x else 0
            stops += still == 15
    dv = np.diff(v[rolling]) / measure.STEP if rolling.sum() > 5 else np.zeros(1)
    return {"way": way, "swings": int(swings), "stops": int(stops), "turning while rolling, rms": float(np.sqrt((w[rolling] ** 2).mean())) if rolling.any() else 0.0,
            "change of speed, rms": float(np.sqrt((dv ** 2).mean()))}


def judge(run, out, name):
    rows = []
    for _, _, (start, t, room, status, ended) in run.marked("trip"):
        distance, angle = measure.pose_error(run.at(t - 0.2), LAYOUT["rooms"][room]["stop"])
        x, y, yaw = run.at(t - 0.2)
        bx, by, byaw = run.at(t - 0.2, "belief")
        rows.append({"room": room, "status": status, "seconds": ended - start, "distance_mm": 1000 * distance, "angle_deg": angle,
                     "belief_x_mm": 1000 * (bx - x), "belief_y_mm": 1000 * (by - y), "belief_deg": math.degrees(math.remainder(byaw - yaw, math.tau)),
                     **shape(run, start, ended)})
    m = measure.motion(run)
    p = run.pose
    b = run.belief[run.belief[:, 0] < p[-1, 0]]
    off = np.stack([b[:, 1] - np.interp(b[:, 0], p[:, 0], p[:, 1]), b[:, 2] - np.interp(b[:, 0], p[:, 0], p[:, 2])], 1)
    fixed, where = measure.fixed_distance(run)
    way = sum(k["way"] for k in rows)
    checks = measure.everything(run)
    total = {
        "trips": len(rows), "arrived": sum(k["status"] == "succeeded" for k in rows),
        "worst distance, mm": max(k["distance_mm"] for k in rows), "mean distance, mm": float(np.mean([k["distance_mm"] for k in rows])),
        "worst angle, deg": max(k["angle_deg"] for k in rows), "seconds": sum(k["seconds"] for k in rows), "metres": way,
        "swings per 10 m": 10 * sum(k["swings"] for k in rows) / way, "stops on the way": sum(k["stops"] for k in rows),
        "turning while rolling, rms": float(np.mean([k["turning while rolling, rms"] for k in rows])),
        "change of speed, rms": float(np.mean([k["change of speed, rms"] for k in rows])),
        "closest to anything, m": float(fixed.min()), "closest to what": where,
        "belief off, mean x mm": 1000 * float(off[:, 0].mean()), "belief off, mean y mm": 1000 * float(off[:, 1].mean()),
        "belief off, 95 % mm": 1000 * float(np.percentile(np.hypot(*off.T), 95)), "belief off, worst mm": 1000 * float(np.hypot(*off.T).max()),
        "top turning, rad/s": float(np.abs(m[:, 3]).max()),
        "rules broken": [f"{c.name}: {c.measured} ({c.limit}) {c.note}".strip() for c in checks if not c.ok]}
    (out / f"{name}.json").write_text(json.dumps({"total": total, "trips": rows}, indent=1))
    print(json.dumps({k: round(v, 3) if isinstance(v, float) else v for k, v in total.items()}, indent=1))
    picture(run, rows, out / f"{name}.png", name)
    return total


def picture(run, rows, path, title):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot
    trips = run.marked("trip")
    figure, axes = pyplot.subplots(3, 1, figsize=(16, 15), height_ratios=[2.1, 1, 1], constrained_layout=True)
    plan = axes[0]
    for b in geo.fixed_boxes():
        plan.fill([b["x0"], b["x1"], b["x1"], b["x0"]], [b["y0"], b["y0"], b["y1"], b["y1"]], color="#cfcfcf", lw=0)
    p = run.pose
    plan.plot(p[:, 1], p[:, 2], color="#257de0", lw=0.9)
    for n, room in LAYOUT["rooms"].items():
        s = room["stop"]
        plan.plot(s["x"], s["y"], "o", ms=4, color="#f47230")
        plan.annotate(str(n), (s["x"], s["y"]), textcoords="offset points", xytext=(5, 5), fontsize=9)
    plan.set(xlim=(-0.3, 23.8), ylim=(-3.7, 11.2), aspect="equal", title=f"{title}: true path of the robot's centre")
    m = measure.motion(run)
    longest = sorted(range(len(rows)), key=lambda k: -rows[k]["way"])[:2]
    for ax, k in zip(axes[1:], longest):
        start, t, room, status, ended = trips[k][2]
        part = m[(m[:, 0] >= start) & (m[:, 0] <= t)]
        ax.plot(part[:, 0] - start, part[:, 1], color="#257de0", label="forward, m/s")
        ax.plot(part[:, 0] - start, part[:, 3], color="#f47230", label="turning, rad/s")
        ax.axhline(0, color="#999999", lw=0.6)
        ax.set(ylim=(-0.75, 0.75), xlabel="s", title=f"trip {k + 1}, to {room}: {rows[k]['way']:.1f} m, {rows[k]['swings']} swings")
        ax.legend(loc="lower left")
    figure.savefig(path, dpi=75)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("generated/trips"))
    ap.add_argument("--name", default="trips")
    ap.add_argument("--rooms", type=int, default=8)
    ap.add_argument("--only", help="room numbers with commas, instead of the usual tour")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--judge", type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    total = judge(Run.read(args.judge) if args.judge else drive(args), args.out, args.name)
    good = total["arrived"] == total["trips"] and total["worst distance, mm"] <= 50 and total["worst angle, deg"] <= 3 and not total["rules broken"]
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
