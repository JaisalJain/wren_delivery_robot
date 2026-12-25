#!/usr/bin/env python3
"""A guest stands at the tag panel, where the robot has to go. Does it drive up, keep its distance, and go on when they leave?

    tools/simrun --time 1200 at_door -- python3 src/hotel_navigation/test/check_guest_at_door.py --out generated/at_door
    ... --rooms 101,107 --leave 8        the guest goes 8 s after the robot has stopped; without --leave they stay
    ... --steps-out 5                    they come out of their door only when the robot is 5 m from its stop

The drive to the room must not end well while the robot stands before the guest. If they stay, it ends as a blocked way does.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from support import geometry as geo  # noqa: E402
from support import measure  # noqa: E402
from support.plan import CONFIG, DOCK, LAYOUT  # noqa: E402
from support.robot import Simulation  # noqa: E402
from support.scene import Scene  # noqa: E402

LEAST, MOST = 1.2, 2.0          # m of free floor, from the safety rules
NEEDED = 0.9                    # m of floor before a door


def door_floor(k):
    """What people need to come out of a door, from its doorway in the plan."""
    zone, building = dict(k), CONFIG["building"]
    if k["x0"] >= building["wing"]["x"][1] - 1e-6:
        zone["x0"] -= NEEDED
    elif k["y0"] > 0:
        zone["y0"] -= NEEDED
    else:
        zone["y1"] += NEEDED
    return zone


def encounter(sim, scene, room, leave, steps_out):
    r, stop, tag, door = sim.recorder, *(LAYOUT["rooms"][room][k] for k in ("stop", "tag", "door"))
    home = DOCK["staging"]
    assert sim.go(home["x"], home["y"], 0.0)().ok, "could not get to the start"
    r.wait(1)
    r.clear()
    out = 0.45 * math.cos(tag["facing"]), 0.45 * math.sin(tag["facing"])
    at = tag["x"] + out[0], tag["y"] + out[1]
    if not steps_out:
        scene.walk("guest", [(at[0] - 0.02 * out[1], at[1] + 0.02 * out[0]), at])
    began, wait = r.now, sim.go(stop["x"], stop["y"], stop["yaw"])
    if steps_out:
        r.until(lambda: math.dist(r.pose[:2], (stop["x"], stop["y"])) < steps_out, 120, "the robot to come near")
        scene.walk("guest", [(door["x"], door["y"]), (door["x"] + out[0], door["y"] + out[1]), at])
    since = {}

    def stands():
        moving = r.speed > 0.02 or math.dist(r.pose[:2], (home["x"], home["y"])) < 1.0
        since["t"] = r.now if moving else since.get("t", r.now)
        return r.now - since["t"] > 1
    r.until(stands, 120, "the robot to stop")
    stopped, left = since["t"], None
    if leave is not None:
        r.wait(max(leave - (r.now - stopped), 0))
        left = r.now
        scene.remove("guest")
    result = wait(200)
    r.wait(1)
    run = r.run()
    m, p = measure.motion(run), measure._samples(run)
    gap = measure.thing_distance(run, "guest", p)
    until = left if left is not None else result.ended
    waiting = (p[:, 0] > stopped + 0.2) & (p[:, 0] < until - 0.1)
    moving = np.interp(p[:, 0], m[:, 0], np.hypot(m[:, 1], m[:, 2])) > 0.02
    body = geo.body(p[waiting][-1:])
    doors = {k["name"]: float(geo.polygon_distance(body, geo.box_corners(door_floor(k))[None])[0]) for k in LAYOUT["keepouts"] if k["name"].startswith("doorway_")}
    nearest = min(doors, key=doors.get)
    before = m[(m[:, 0] > began + 2) & (m[:, 0] < stopped)]
    speed = np.hypot(before[:, 1], before[:, 2])
    rolling = np.flatnonzero(speed > 0.05)
    halts = int(np.diff((speed[rolling[0]:rolling[-1]] < 0.02).astype(int)).clip(0).sum())
    onward = m[(m[:, 0] > until) & (np.hypot(m[:, 1], m[:, 2]) > 0.03)]
    distance, angle = measure.pose_error(r.pose, stop)
    row = {"room": room, "leaves": leave, "drive": str(result), "stood at": [round(float(v), 3) for v in p[waiting][-1, 1:]],
           "free while waiting, least": float(gap[waiting].min()), "free while waiting, most": float(gap[waiting].max()),
           "closest while moving": float(gap[moving].min()), "nearest door floor": nearest, "m from it": doors[nearest],
           "halts on the way up": halts, "way driven while waiting, m": float(np.hypot(*np.diff(p[waiting][:, 1:3], axis=0).T).sum()),
           "seconds until it drove on": float(onward[0, 0] - left) if left is not None and len(onward) else None,
           "seconds standing until the drive ended": None if left is not None else result.ended - stopped,
           "arrival, mm": 1000 * distance, "arrival, deg": angle,
           "rules broken": [f"{c.name}: {c.measured} ({c.limit}) {c.note}".strip() for c in measure.everything(run) if not c.ok]}
    ends = row["drive"] == "succeeded" and distance < 0.05 and angle < 3 if left is not None else row["drive"] != "succeeded"
    row["ok"] = bool(ends and LEAST <= row["free while waiting, least"] and row["free while waiting, most"] <= MOST and doors[nearest] > 0
                     and row["closest while moving"] >= 0.30 and not halts and not row["rules broken"])
    return row, run, (began, stopped, until)


def picture(run, row, times, path):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot
    room, p, m = LAYOUT["rooms"][row["room"]], run.pose, measure.motion(run)
    figure, (plan, speed) = pyplot.subplots(2, 1, figsize=(13, 9), height_ratios=[1.5, 1], constrained_layout=True)
    for b in geo.fixed_boxes():
        plan.fill([b["x0"], b["x1"], b["x1"], b["x0"]], [b["y0"], b["y0"], b["y1"], b["y1"]], color="#cfcfcf", lw=0)
    for k in LAYOUT["keepouts"]:
        if k["name"].startswith("doorway_"):
            z = door_floor(k)
            plan.fill([z["x0"], z["x1"], z["x1"], z["x0"]], [z["y0"], z["y0"], z["y1"], z["y1"]], color="#f7dfcf", lw=0)
    plan.plot(p[:, 1], p[:, 2], color="#257de0", lw=1.2, label="the robot's centre")
    stood = np.array([[0.0, *row["stood at"]]])
    for pose, colour in ((stood, "#257de0"), (np.array([[0.0, room["stop"]["x"], room["stop"]["y"], room["stop"]["yaw"]]]), "#2f9e58")):
        plan.fill(*geo.body(pose)[0].T, fill=False, color=colour, lw=1.4)
    guest = run.things["guest"]["track"][-1]
    plan.add_patch(pyplot.Circle(guest[1:3], run.things["guest"]["radius"], color="#d6404a"))
    x, y = room["stop"]["x"], room["stop"]["y"]
    plan.set(xlim=(x - 5.5, x + 2.5), ylim=(y - 3.4, y + 1.7), aspect="equal", title=f"Room {row['room']}: where the robot waits (blue) for a guest (red) who stands at the panel; "
             "its stop (green); floor that doors need (orange)")
    began, stopped, until = times
    speed.plot(m[:, 0] - began, np.hypot(m[:, 1], m[:, 2]), color="#257de0", label="speed, m/s")
    q = measure._samples(run)
    speed.plot(q[:, 0] - began, measure.thing_distance(run, "guest", q) / 10, color="#d6404a", label="free distance to the guest, 10 m")
    for t, word in ((stopped, "stopped"), (until, "guest leaves" if row["leaves"] is not None else "drive ends")):
        speed.axvline(t - began, color="#888888", lw=0.8)
        speed.annotate(word, (t - began, 0.62), fontsize=9)
    speed.set(xlabel="seconds", ylim=(0, 0.7))
    speed.legend(loc="upper left")
    figure.savefig(path, dpi=90)
    pyplot.close(figure)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("generated/at_door"))
    ap.add_argument("--rooms", default="101,107")
    ap.add_argument("--leave", type=float)
    ap.add_argument("--steps-out", type=float)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sim, rows = Simulation("plain").start(), []
    try:
        scene = Scene(sim.recorder)
        assert sim.undock().ok
        for room in map(int, args.rooms.split(",")):
            row, run, times = encounter(sim, scene, room, args.leave, args.steps_out)
            scene.clear()
            rows.append(row)
            name = f"{room}_{'steps_out_and_' if args.steps_out else ''}{'stays' if args.leave is None else 'leaves'}"
            run.save(args.out / f"{name}.run.json.gz")
            (args.out / f"{name}.json").write_text(json.dumps(row, indent=1))
            picture(run, row, times, args.out / f"{name}.png")
            print("ok  " if row["ok"] else "FAIL", json.dumps({k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()}), flush=True)
    finally:
        sim.stop()
    print(f"{sum(k['ok'] for k in rows)} of {len(rows)} passed")
    return 0 if all(k["ok"] for k in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
