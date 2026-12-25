#!/usr/bin/env python3
"""Does the last link of the chain hold, whatever is asked of it? And does the robot find itself again?

    tools/simrun --time 900 safety -- python3 src/hotel_navigation/test/check_safety.py --out generated/safety

Commands go straight in at the top of the chain, always full speed ahead or back, as if the planner had gone mad.
Distances are between the true bodies.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from geometry_msgs.msg import PoseWithCovarianceStamped  # noqa: E402
from nav2_msgs.msg import CollisionMonitorState  # noqa: E402
from std_srvs.srv import Trigger  # noqa: E402
from support import measure  # noqa: E402
from support.plan import LAYOUT  # noqa: E402
from support.robot import Simulation  # noqa: E402
from support.scene import SIZES, Scene  # noqa: E402


class Check:
    def __init__(self, out):
        self.sim, self.rows, self.out = Simulation("plain"), [], out
        self.sim.start()
        self.r = self.sim.recorder
        self.scene, self.changes = Scene(self.r), []
        self.r.node.create_subscription(CollisionMonitorState, "/collision_monitor_state",
                                        lambda m: self.changes.append((self.r.now, m.action_type, m.polygon_name)), 50)
        self.here = self.r.node.create_publisher(PoseWithCovarianceStamped, "/initialpose", 1)
        self.ask = self.r.node.create_client(Trigger, "/relocalise")

    def line(self, what, ok, detail):
        self.rows.append({"what": what, "ok": bool(ok), "detail": detail})
        print(f"{'ok  ' if ok else 'FAIL'} {what:<46} {detail}", flush=True)

    def place(self, x, y, yaw):
        from hotel_gazebo.world import World
        World().move("wren", x, y, yaw)
        self.r.wait(0.3)
        m = PoseWithCovarianceStamped()           # carried there, and told so
        m.header.frame_id, m.header.stamp = "map", self.r.node.get_clock().now().to_msg()
        m.pose.pose.position.x, m.pose.pose.position.y = float(x), float(y)
        m.pose.pose.orientation.z, m.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        m.pose.covariance[0] = m.pose.covariance[7] = m.pose.covariance[35] = 0.02 ** 2
        self.here.publish(m)
        self.r.until(lambda: math.dist(self.r.belief[:2], (x, y)) < 0.08, 10, "AMCL to take the new position")

    def push_on(self, forward, turn, seconds, until=lambda: False):
        end = self.r.now + seconds
        while self.r.now < end and not until():
            self.sim.command(forward, turn)
            time.sleep(0.02)

    def halt(self):
        self.sim.command(0, 0)
        self.r.wait(1.2)

    def towards(self, label, kind, start, at, forward, turn=0.0, seconds=14.0):
        """Full speed at something, then it is taken away."""
        r = self.r
        self.place(*start)
        self.scene.add("thing", kind, *at)
        r.wait(0.5)
        t0, n = r.now, len(self.changes)
        self.push_on(forward, turn, seconds)
        t1, changes = r.now, len(self.changes) - n
        self.scene.remove("thing")
        self.push_on(forward, turn, 2.5)
        self.halt()
        run = r.run()
        part = run.between(t0, t1)
        p = measure._samples(part)
        gap = measure.thing_distance(part, "thing", p)
        v = np.abs(np.interp(p[:, 0], *measure.motion(run)[:, :2].T))
        near = v[gap < 1.2].max(initial=0)
        m = measure.motion(run)
        again = m[(m[:, 0] > t1) & (m[:, 0] < t1 + 2.5)]
        self.line(f"{label}: distance kept", 0.25 <= gap[-1] <= 0.45, f"stands {gap[-1]:.3f} m away, closest {gap.min():.3f} m, {changes} changes of mind")
        if forward > 0:
            self.line(f"{label}: slow within 1.2 m", near <= 0.315, f"fastest {near:.3f} m/s")
        self.line(f"{label}: sets off gently afterwards", 0.05 < again[:, 1].__abs__().max() and again[:, 4].max() <= 0.42,
                  f"up to {np.abs(again[:, 1]).max():.2f} m/s with {again[:, 4].max():.2f} m/s2")
        r.things.pop("thing")

    def silence(self):
        r = self.r
        self.place(9.0, 0.0, 0.0)
        self.push_on(0.6, 0.0, 5.0, lambda: r.speed > 0.58)
        off = self.scene.lidar(False)
        self.push_on(0.6, 0.0, 4.0)
        t = r.now
        self.scene.lidar(True)
        self.push_on(0.6, 0.0, 3.0)
        back = r.now
        self.halt()
        run = r.run()
        for c in measure.lidar_silence(run, off):
            self.line(f"silent LiDAR: {c.name}", c.ok, f"{c.measured} ({c.limit})")
        m = measure.motion(run)
        self.line("silent LiDAR: drives on when it returns", m[(m[:, 0] > t) & (m[:, 0] < back), 1].max() > 0.3, "")

    def table(self):
        """Reversing and turning at the lobby's low table, which no sensor can see from there."""
        r, t = self.r, next(k for k in LAYOUT["keepouts"] if k["name"] == "lobby_table")
        x = (t["x0"] + t["x1"]) / 2
        self.place(x, t["y0"] - 1.1, -math.pi / 2)
        self.push_on(-0.6, 0.0, 8.0)
        self.halt()
        gap = t["y0"] - r.pose[1] - LAYOUT["robot"]["length"] / 2
        self.line("reversing at the low table", 0.25 < gap < 0.45 and not r.contacts, f"stands {gap:.3f} m away, {len(r.contacts)} contacts")
        self.place(x, t["y0"] - 0.24, 0.0)
        self.push_on(0.0, 0.6, 3.0)
        self.halt()
        self.line("turning right beside the low table", not r.contacts, f"turned {math.degrees(r.pose[2]):.0f} deg, {len(r.contacts)} contacts")

    def shoved(self, side):
        r = self.r
        self.place(13.0, 0.0, 0.0)
        self.push_on(0.5, 0.0, 4.0, lambda: r.speed > 0.4)
        pushed = self.scene.push(side)
        self.push_on(0.3, 0.0, 2.0)
        self.halt()
        r.wait(4.0)
        for c in measure.found_itself(r.run(), pushed):
            self.line(f"shoved {side:+.1f} m: {c.name}", c.ok, f"{c.measured} ({c.limit})")

    def relocalise(self, label, x, y, yaw):
        """Carried away and turned, then asked to find itself."""
        from hotel_gazebo.world import World
        r = self.r
        World().move("wren", x, y, yaw)
        r.wait(0.2)
        t0, future = r.now, self.ask.call_async(Trigger.Request())
        r.until(future.done, 90, "an answer to /relocalise")
        a = future.result()
        off = math.dist(r.belief[:2], r.pose[:2])
        self.line(f"/relocalise {label}", a.success and off < 0.05, f"{off * 100:.1f} cm off after {r.now - t0:.0f} s: {a.message}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("generated/safety"))
    ap.add_argument("--only", help="part of a check's name")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    c = Check(args.out)
    corridor, half = 14.8, LAYOUT["robot"]["length"] / 2
    ahead = lambda kind, gap: (corridor + half + gap + SIZES[kind][0] / 2, 0.0)
    behind = lambda kind, gap: (corridor - half - gap - SIZES[kind][0] / 2, 0.0)
    checks = {
        "box ahead": lambda: c.towards("box ahead", "box", (corridor, 0, 0), ahead("box", 3.0), 0.6),
        "low box ahead": lambda: c.towards("low box ahead", "low_box", (corridor, 0, 0), ahead("low_box", 3.0), 0.6),
        "suitcase ahead": lambda: c.towards("suitcase ahead", "suitcase", (corridor, 0, 0), ahead("suitcase", 3.0), 0.6),
        "box behind": lambda: c.towards("box behind", "box", (corridor, 0, 0), behind("box", 1.0), -0.6, seconds=9.0),
        "silence": c.silence, "table": c.table, "shoved left": lambda: c.shoved(0.5), "shoved right": lambda: c.shoved(-0.5),
        "relocalise after a turn": lambda: c.relocalise("after being turned by 150 degrees", 16.0, 0.1, math.radians(150)),
        "relocalise 1.4 m away": lambda: c.relocalise("1.4 m further on", 17.4, 0.0, math.radians(150)),
        "relocalise from the lobby": lambda: c.relocalise("carried from the corridor to the lobby", 2.2, 0.6, 1.0),
    }
    try:
        for name, run in checks.items():
            if not args.only or args.only in name:
                try:
                    run()
                except Exception as problem:       # noqa: BLE001  one broken check must not hide the others
                    c.line(name, False, repr(problem)[:200])
        c.r.run().save(args.out / "safety.run.json.gz")
    finally:
        c.sim.stop()
    (args.out / "safety.json").write_text(json.dumps(c.rows, indent=1))
    bad = sum(not k["ok"] for k in c.rows)
    print(f"{len(c.rows) - bad} of {len(c.rows)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
