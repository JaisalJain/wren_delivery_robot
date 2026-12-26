#!/usr/bin/env python3
"""Does the robot turn on the spot only where there is room for it, and still get everywhere?

    tools/simrun --time 1800 turning -- python3 src/hotel_navigation/test/check_turning.py --out generated/turning
    ... --only trolley         part of a case's name

Distances are between the true bodies, at every moment that the robot moves; turning is moving. A picture of every case is drawn
beside the numbers: the way driven, and the distance over time.
"""
import argparse
import json
import math
import os
import sys
import threading
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped  # noqa: E402
from rclpy.qos import DurabilityPolicy, QoSProfile  # noqa: E402
from std_srvs.srv import Trigger  # noqa: E402
from support import measure  # noqa: E402
from support.plan import LAYOUT  # noqa: E402
from support.robot import Simulation  # noqa: E402
from support.scene import Scene, ahead  # noqa: E402

LEAST = 0.30                    # m, body to body while the robot moves
DOOR, STAGING, DOCKED = LAYOUT["rooms"][103]["stop"], LAYOUT["dock"]["staging"], LAYOUT["dock"]["docked"]
HOME = STAGING["x"], STAGING["y"], STAGING["yaw"]
AT_DOOR = DOOR["x"], DOOR["y"], DOOR["yaw"]
BLOCKED = 90                    # s after which a drive that somebody blocks must have ended by itself


class Check:
    def __init__(self, out, world="plain"):
        self.out, self.rows, self.pictures = out, [], []
        self.sim = Simulation(world)
        self.sim.start()
        self.r = self.sim.recorder
        self.scene = Scene(self.r)
        self.here = self.r.node.create_publisher(PoseWithCovarianceStamped, "/initialpose", 1)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.goal = self.r.node.create_publisher(PoseStamped, "/drive_goal", latched)        # as if it had driven where it was carried
        self.ask = self.r.node.create_client(Trigger, "/relocalise")

    def line(self, case, what, ok, detail):
        self.rows.append({"case": case, "what": what, "ok": bool(ok), "detail": detail})
        print(f"{'ok  ' if ok else 'FAIL'} {case:<44} {what:<34} {detail}", flush=True)

    def place(self, x, y, yaw):
        """Carried there, and told so."""
        from hotel_gazebo.world import World
        r = self.r
        self.scene.clear()
        World().move("wren", x, y, yaw)
        r.wait(0.3)
        for _ in range(5):
            m = PoseWithCovarianceStamped()
            m.header.frame_id, m.header.stamp = "map", r.node.get_clock().now().to_msg()
            m.pose.pose.position.x, m.pose.pose.position.y = float(x), float(y)
            m.pose.pose.orientation.z, m.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
            m.pose.covariance[0] = m.pose.covariance[7] = m.pose.covariance[35] = 0.02 ** 2
            self.here.publish(m)
            r.wait(1.0)
            if math.dist(r.belief[:2], r.pose[:2]) < 0.05 and abs(math.remainder(r.belief[2] - yaw, math.tau)) < 0.05:
                break
        r.wait(1.0)
        r.clear()

    def person(self, x, y, name="guest"):
        """Somebody who takes the last step to that place and stays."""
        self.scene.walk(name, [(x - 0.01, y), (x, y)], 0.5)

    def distance(self, case, name="guest", since=0.0, person=True):
        """How near they came while the robot moved, and a picture of it."""
        run = self.r.run()
        p = measure._samples(run)
        gap, moving = measure.thing_distance(run, name, p), measure._moving(run, p) & (p[:, 0] >= since)
        near = float(np.where(moving, gap, math.inf).min(initial=math.inf))
        self.line(case, "nearest while moving", near >= LEAST or not person, f"{near:.3f} m" + ("" if person else ", a thing, noted"))
        self.pictures.append((case, p, gap, moving, np.asarray(run.things[name]["track"])[:, 1:3]))
        return near

    def turned(self, since=0.0):
        a = np.array([k for k in self.r._poses if k[0] >= since])
        return float(np.abs(np.diff(np.unwrap(a[:, 3]))).sum()) if len(a) > 1 else 0.0

    def arrived(self, case, outcome, goal):
        self.r.wait(1.0)
        d, a = measure.pose_error(self.r.pose, dict(zip(("x", "y", "yaw"), goal)))
        self.line(case, "arrives", outcome.ok and d <= 0.05 and a <= 3.0, f"{outcome}, {100 * d:.1f} cm, {a:.2f} degrees off")

    # ---- /relocalise
    def relocalise(self, case, leaves_after=None, gap=0.15, at_goal=True):
        r = self.r
        self.place(*AT_DOOR)
        g = PoseStamped()
        g.pose.position.x, g.pose.position.y = AT_DOOR[:2] if at_goal else HOME[:2]
        self.goal.publish(g)
        self.person(DOOR["x"], DOOR["y"] + LAYOUT["robot"]["length"] / 2 + gap + 0.25)
        r.wait(1.0)
        if leaves_after is not None:
            threading.Timer(leaves_after, lambda: self.scene.remove("guest")).start()
        t0, future = r.now, self.ask.call_async(Trigger.Request())
        r.until(future.done, 60, "an answer to /relocalise")
        a, turned = future.result(), math.degrees(self.turned(t0))
        self.distance(case, since=t0)
        if not at_goal:
            self.line(case, "makes room and turns", turned > 350 and a.success, f"turned {turned:.0f} degrees, after {r.now - t0:.0f} s: {a.message}")
        elif leaves_after is None:
            self.line(case, "no turn, and an answer", turned < 3 and not a.success, f"turned {turned:.0f} degrees, after {r.now - t0:.0f} s: {a.message}")
        else:
            self.line(case, "turns once they have gone", turned > 350 and a.success, f"turned {turned:.0f} degrees, after {r.now - t0:.0f} s: {a.message}")

    def nobody_there(self, case):
        self.place(*AT_DOOR)
        t0, future = self.r.now, self.ask.call_async(Trigger.Request())
        self.r.until(future.done, 60, "an answer to /relocalise")
        a = future.result()
        self.line(case, "turns once round", a.success and math.degrees(self.turned(t0)) > 350, f"{math.degrees(self.turned(t0)):.0f} degrees in {self.r.now - t0:.0f} s")

    # ---- setting off
    def leave_door(self, case, leaves_after=None, kind=None, at=(0.79, 0.0), or_waits=False):
        """or_waits: they stand where the planner may or may not see a way out, so the drive may also end as blocked, without a move."""
        r = self.r
        self.place(*AT_DOOR)
        if kind:
            self.scene.add("guest", kind, DOOR["x"] + at[0], DOOR["y"] + at[1])
        else:
            self.person(DOOR["x"] + at[0], DOOR["y"] + at[1])
        r.wait(1.5)
        t0, gone = r.now, []
        if leaves_after is not None:
            threading.Timer(leaves_after, lambda: (gone.append(r.now), self.scene.remove("guest"))).start()
        outcome = self.sim.go(*HOME)(240)
        self.distance(case, since=t0, person=kind is None)
        if or_waits and not outcome.ok:
            moved = math.dist(r.pose[:2], AT_DOOR[:2])
            self.line(case, "ends as blocked, and stood still", moved < 0.02 and r.now - t0 < BLOCKED, f"{outcome}, moved {100 * moved:.1f} cm in {r.now - t0:.0f} s")
        else:
            self.arrived(case, outcome, HOME)
        if gone:
            m = measure.motion(r.run())
            off = m[(m[:, 0] > gone[0]) & (np.abs(m[:, 3]) > 0.1), 0]
            self.line(case, "goes on once they have gone", len(off) and off[0] - gone[0] < 2.5, f"after {off[0] - gone[0]:.1f} s" if len(off) else "never")

    # ---- turning at the goal
    def step_up(self, case, start, goal, spot, leaves_after):
        """Somebody steps up to the robot while it turns at its goal."""
        r = self.r
        self.place(*start)
        wait = self.sim.go(*goal)
        r.until(lambda: math.dist(r.pose[:2], goal[:2]) < 0.12 and r.speed < 0.03, 90, "the robot to be there")
        t0 = self.scene.walk("guest", [(spot[0] * 2 - goal[0], spot[1] * 2 - goal[1]), spot], 0.8)
        done = []
        threading.Thread(target=lambda: done.append(wait(120)), daemon=True).start()
        r.wait(leaves_after)
        askew = abs(math.remainder(r.pose[2] - goal[2], math.tau))
        self.distance(case, since=t0 if isinstance(t0, float) else 0.0)
        self.scene.remove("guest")
        r.until(lambda: done, 130, "the end of the drive")
        if not done[0].ok:
            self.line(case, "ended as blocked, tried again", True, str(done[0]))
            done = [self.sim.go(*goal)(120)]
        self.line(case, "it was held in its turn", askew > 0.1, f"{math.degrees(askew):.0f} degrees were left")
        self.arrived(case, done[0], goal)

    # ---- something beside or before it
    def turn_back(self, case):
        """Beside a trolley it hears that it is to go back."""
        r = self.r
        self.place(12.6, -0.45, 0.0)
        self.scene.add("guest", "trolley", 15.6, 0.36, math.pi / 2)
        wait = self.sim.go(19.0, 0.0, 0.0)
        r.until(lambda: r.pose[0] > 15.45, 60, "the robot to be beside the trolley")
        wait.handle.cancel_goal_async()
        r.wait(2.0)
        t0, goal = r.now, (12.0, 0.0, math.pi)
        outcome = self.sim.go(*goal)(120)
        self.distance(case, since=t0)
        self.arrived(case, outcome, goal)
        self.line(case, "how long it took", r.now - t0 < 60, f"{r.now - t0:.0f} s for 3.5 m")

    def appears(self, case, y=0.0):
        """One metre ahead at full speed, and it stays there."""
        r, goal = self.r, (19.0, 0.0, 0.0)
        self.place(11.8, 0.0, 0.0)
        wait = self.sim.go(*goal)
        r.until(lambda: r.pose[0] > 14.0 and r.speed > 0.55, 60, "full speed")
        t0 = r.now
        x, at = ahead(r.pose, 1.0 + 0.2 + 0.05)
        self.scene.add("guest", "box", x, at + y)
        outcome = wait(120)
        self.distance(case, since=t0, person=False)
        self.arrived(case, outcome, goal)
        self.line(case, "how long it took", r.now - t0 < 45, f"{r.now - t0:.0f} s for 5 m")

    # ---- the ordinary
    def trip(self, case, room=105):
        r = self.r
        self.scene.clear()
        r.clear()
        if not self.sim.is_docked:
            self.place(*HOME)
            self.sim.dock(drive=False)
        r.clear()
        t0, out = r.now, self.sim.undock()
        self.line(case, "leaves the dock", out.ok, str(out))
        stop = LAYOUT["rooms"][room]["stop"]
        self.arrived(case, self.sim.go(stop["x"], stop["y"], stop["yaw"])(240), (stop["x"], stop["y"], stop["yaw"]))
        out = self.sim.dock()
        self.docked(case, out)
        run = r.run()
        self.line(case, "longest stop on the way, contacts", not run.contacts, f"{measure.longest_stop(run, t0, r.now):.1f} s at the door, {len(run.contacts)} contacts, {r.now - t0:.0f} s in all")

    def docked(self, case, out):
        self.r.wait(1.0)
        c, s = math.cos(DOCKED["yaw"]), math.sin(DOCKED["yaw"])
        dx, dy = self.r.pose[0] - DOCKED["x"], self.r.pose[1] - DOCKED["y"]
        along, aside = dx * c + dy * s, -dx * s + dy * c
        self.line(case, "docked", out.ok and math.hypot(along, aside) <= 0.02, f"{out}, {1000 * along:+.0f} mm deep, {1000 * aside:+.0f} mm aside")

    def dockings(self, case):
        """From three slightly wrong places, with somebody from the staff beside the dock."""
        for x, y, turn in ((0.0, 0.0, 0.0), (0.05, 0.05, 4.0), (-0.03, -0.06, -4.0)):
            self.place(HOME[0] + x, HOME[1] + y, HOME[2] + math.radians(turn))
            self.person(DOCKED["x"] + 0.2, DOCKED["y"] + 0.85)
            self.docked(case, self.sim.dock(drive=False))
            out = self.sim.undock()
            d = math.dist(self.r.pose[:2], HOME[:2])
            self.line(case, "leaves the dock", out.ok, f"{out}, {100 * d:.0f} cm from the staging position")
        self.scene.clear()

    def draw(self):
        for k in range(0, len(self.pictures), 4):
            some = self.pictures[k:k + 4]
            fig, axes = plt.subplots(len(some), 2, figsize=(13, 3.6 * len(some)), squeeze=False)
            for (case, p, gap, moving, track), (left, right) in zip(some, axes):
                near = np.hypot(p[:, 1] - track[-1, 0], p[:, 2] - track[-1, 1]) < 3.5
                left.plot(p[near, 1], p[near, 2], color="0.6", lw=1)
                left.scatter(p[near & moving, 1], p[near & moving, 2], s=4, color="#2a6f97", label="Wren's middle, moving")
                left.plot(*track.T, color="#b5502f", lw=1)
                left.add_patch(plt.Circle(track[-1], 0.25, fill=False, color="#b5502f"))
                left.set_aspect("equal")
                left.set_title(case, fontsize=9)
                shown = np.where(gap < 3, gap, np.nan)
                right.plot(p[:, 0] - p[0, 0], shown, color="0.6", lw=1, label="distance, standing")
                right.plot(p[:, 0] - p[0, 0], np.where(moving, shown, np.nan), color="#2a6f97", lw=2, label="distance, moving")
                right.axhline(LEAST, color="#b5502f", lw=1, ls="--", label="0.30 m")
                right.set_ylim(0, 3)
                right.set_xlabel("s")
                right.set_ylabel("m between bodies")
                right.legend(fontsize=7)
            fig.tight_layout()
            fig.savefig(self.out / f"turning_{k // 4 + 1}.png", dpi=80)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("generated/turning"))
    ap.add_argument("--world", default="plain", choices=["plain", "hotel"])
    ap.add_argument("--only", nargs="*", help="parts of cases' names")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    c = Check(args.out, args.world)
    beside_door, beside_dock = (DOOR["x"] + 0.72, DOOR["y"] - 0.1), (HOME[0], HOME[1] + 0.75)
    cases = {
        "relocalise, nobody there": c.nobody_there,
        "relocalise, guest before the tag, stays": c.relocalise,
        "relocalise, guest before the tag, leaves": lambda k: c.relocalise(k, 6.0),
        "relocalise, guest at 0.33 m, stays": lambda k: c.relocalise(k, gap=0.33),
        "relocalise, not at its goal, guest at 0.33 m": lambda k: c.relocalise(k, gap=0.33, at_goal=False),
        "leaving the door, person beside, stays": lambda k: c.leave_door(k, or_waits=True),
        "leaving the door, person 0.61 m off, stays": lambda k: c.leave_door(k, at=(0.86, 0.0)),
        "leaving the door, person beside, leaves": lambda k: c.leave_door(k, 3.0, at=(0.60, 0.0)),
        "leaving the door, trolley beside": lambda k: c.leave_door(k, kind="trolley", at=(0.56 + 0.30, -0.2)),
        "turning at the door, somebody steps up": lambda k: c.step_up(k, (13.6, 0.0, 0.0), AT_DOOR, beside_door, 7.0),
        "turning before the dock, somebody steps up": lambda k: c.step_up(k, (4.2, -1.0, math.pi / 2), HOME, beside_dock, 7.0),
        "turning back beside a trolley": c.turn_back,
        "a box appears ahead and stays": c.appears,
        "a box appears to one side and stays": lambda k: c.appears(k, 0.25),
        "docking and undocking": c.dockings,
        "one trip out and home": c.trip,
    }
    try:
        for name, run in cases.items():
            if not args.only or any(part in name for part in args.only):
                try:
                    run(name)
                except Exception as problem:       # noqa: BLE001  one broken case must not hide the others
                    c.line(name, "ran to its end", False, repr(problem)[:200])
        c.draw()
    finally:
        c.sim.stop()
    (args.out / "turning.json").write_text(json.dumps(c.rows, indent=1))
    bad = sum(not k["ok"] for k in c.rows)
    print(f"{len(c.rows) - bad} of {len(c.rows)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)              # a thread still in ROS when Python ends would abort the program
