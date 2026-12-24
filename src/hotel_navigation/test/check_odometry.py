#!/usr/bin/env python3
"""How far does /odom drift over 10 m and over a full turn? Several times, against Gazebo's true position.

    tools/simrun odometry -- python3 src/hotel_navigation/test/check_odometry.py --out generated/odometry

Every start of the simulation gives the gyro another bias, so run it more than once.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from support import measure  # noqa: E402
from support.robot import Simulation  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--name", default="odometry")
    ap.add_argument("--rounds", type=int, default=3, help="each is 10 m out, a full turn left, 10 m back, a full turn right")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    sim = Simulation("plain").start(("robot",))
    r, legs = sim.recorder, []
    try:
        r.until(lambda: r._odoms, 60, "/odom")
        sim.hand_leave_dock()
        sim.hand_drive(2.6, 0.0)
        for i in range(args.rounds):
            for x, turn, speed in ((13.0, 2 * math.pi, 0.6), (2.6, -2 * math.pi, 0.4)):
                sim.hand_turn(math.atan2(0 - r.pose[1], x - r.pose[0]) - r.pose[2] if x > 5 else
                              math.remainder(math.pi - r.pose[2], 2 * math.pi))
                r.wait(0.5)
                a = r.now
                sim.hand_drive(x, 0.0, speed)
                b = r.now
                sim.hand_turn(turn, 0.6)
                c = r.now
                legs.append((a, b, c, speed))
        a = r.now
        r.wait(60)
        legs.append((a, r.now, None, 0.0))
        r.wait(0.3)
        run = r.run()
    finally:
        sim.stop()
    run.save(args.out / f"{args.name}.run.json.gz")

    rows, failed = [], 0
    for a, b, c, speed in legs:
        if c is None:
            felt = math.degrees(run.at(b, "odom")[2] - run.at(a, "odom")[2])
            rows.append({"what": "standing still", "seconds": b - a, "heading_drift_deg": felt})
            print(f"standing still for {b - a:.0f} s: heading drifts {felt:+.3f} deg")
            continue
        parts = (("10 m", measure.odometry(run, a, b, distance=10.0)), ("full turn", measure.odometry(run, b, c, turn=355)))
        for what, checks in parts:
            failed += sum(not k.ok for k in checks)
            rows.append({"what": what, "speed": speed, **{k.name: k.measured for k in checks}, "ok": all(k.ok for k in checks)})
            print(f"{what:<10} {'ok  ' if rows[-1]['ok'] else 'FAIL'} " + ", ".join(f"{k.name} {k.measured}" for k in checks))
    drive = [k for k in rows if k["what"] == "10 m"]
    turns = [k for k in rows if k["what"] == "full turn"]
    worst = {"position error over 10 m, %": max(k["position error"] for k in drive),
             "heading error over 10 m, deg": max(k["heading error"] for k in drive),
             "heading error over a full turn, deg": max(k["heading error"] for k in turns)}
    m = measure.motion(run)
    worst["speeding up, m/s2"] = float(m[:, 4].max())
    worst["top speed, m/s"] = float(np.abs(m[:, 1]).max())
    worst["turning, rad/s"] = float(np.abs(m[:, 3]).max())
    print("worst:", {k: round(v, 3) for k, v in worst.items()}, "| who sends /cmd_vel:", run.command_sources[-1][1])
    (args.out / f"{args.name}.json").write_text(json.dumps({"worst": worst, "legs": rows}, indent=1))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
