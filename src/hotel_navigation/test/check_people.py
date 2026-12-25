#!/usr/bin/env python3
"""Does the robot give way to people who walk, however fast and wherever they come from?

    tools/simrun --time 3000 people -- python3 src/hotel_navigation/test/check_people.py --out generated/people
    ... --only behind          part of a case's name

The walkers are blind: they follow their line whatever stands there, faster or slower, in the middle or to a side, from ahead, from
behind and out of a door. The rule is 0.30 m between bodies while the robot moves. This check asks for more: the walker must not
touch the robot when it stands, either.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from support import measure  # noqa: E402
from support.plan import LAYOUT  # noqa: E402
from support.robot import Simulation  # noqa: E402
from support.scene import Scene  # noqa: E402

START, END = (8.0, 0.0, 0.0), (19.0, 0.0, 0.0)


def cases():
    """name: where the robot must be when the walk begins, the walk, its speed"""
    out = {}
    for speed, word in ((0.5, "slow"), (0.9, "normal"), (1.4, "brisk")):
        for y, side in ((0.0, "in the middle"), (0.45, "on the left"), (-0.45, "on the right")):
            out[f"from ahead, {word}, {side}"] = (11.6, [(20.4, y), (3.0, y)], speed)
        out[f"from behind, {word}, on the left"] = (12.0, [(8.6, 0.55), (22.0, 0.55)], max(speed, 0.9))
    for n in (103, 104):                            # both of them turn into the corridor, towards the robot
        d = LAYOUT["rooms"][n]["door"]
        inside = d["y"] + math.copysign(0.10, d["y"])
        out[f"out of door {n}, towards the robot"] = (d["x"] - 5.0, [(d["x"], inside), (d["x"], 0.0), (3.0, 0.0)], 0.9)
    d = LAYOUT["rooms"][105]["door"]
    out["across, from door to door, slow"] = (d["x"] - 3.5, [(d["x"], d["y"] + 0.1), (d["x"] - 1.2, -1.3)], 0.5)
    return out


def look(run, start, end, name):
    """One encounter in numbers."""
    part = run.between(start, end)
    p, m = measure._samples(part), measure.motion(run)
    gap = measure.thing_distance(part, name, p)
    v, w = (np.interp(p[:, 0], m[:, 0], m[:, k]) for k in (1, 3))
    moving = (np.abs(v) > 0.02) | (np.abs(w) > 0.1)
    k = int(gap.argmin())
    fixed, _ = measure.fixed_distance(part, p)
    door = next(c for c in measure.doorways(part) if "waiting" in c.name)
    inside = next(c for c in measure.doorways(part) if "inside" in c.name)
    return {"closest_moving": float(np.where(moving, gap, np.inf).min()), "closest": float(gap[k]), "moving_then": bool(moving[k]), "speed_then": float(v[k]),
            "y_then": float(p[k, 2]), "nearest_wall": float(fixed.min()), "seconds": end - start, "waiting_at_door": door.measured, "in_doorway": inside.measured,
            "longest_stop": measure.longest_stop(part)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("generated/people"))
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sim = Simulation("plain").start()
    r, rows, bad = sim.recorder, [], 0
    try:
        scene = Scene(r)
        assert sim.undock().ok
        for name, (at, path, speed) in cases().items():
            if args.only not in name:
                continue
            assert sim.go(*START)().ok, "could not get to the start"
            r.wait(0.5)
            r.clear()
            began, wait = r.now, sim.go(*END)
            r.until(lambda: r.pose[0] > at, 60, "the robot to come near")
            scene.walk("guest", path, speed)
            try:
                out = str(wait(150))
            except AssertionError as problem:
                out = str(problem)
            row = {"case": name, "drive": out, **look(r.run(), began, r.now, "guest")}
            row["ok"] = (out == "succeeded" and row["closest_moving"] >= 0.30 and row["in_doorway"] == 0 and row["waiting_at_door"] <= 3.0
                         and row["closest"] > 0.02)
            bad += not row["ok"]
            rows.append(row)
            print(f"{'ok  ' if row['ok'] else 'FAIL'} {name:<38} {out}, {row['seconds']:.0f} s | nearest while Wren moved {row['closest_moving']:.2f} m | nearest of all "
                  f"{row['closest']:.2f} m, Wren {'MOVING' if row['moving_then'] else 'standing'} at y {row['y_then']:+.2f} | stood {row['longest_stop']:.1f} s, "
                  f"at a door {row['waiting_at_door']:.1f} s | wall {row['nearest_wall']:.2f} m", flush=True)
            r.run().save(args.out / f"{name.replace(', ', '-').replace(' ', '_')}.run.json.gz")
            scene.clear()
            (args.out / "people.json").write_text(json.dumps(rows, indent=1))
    finally:
        sim.stop()
    print(f"{len(rows) - bad} of {len(rows)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
