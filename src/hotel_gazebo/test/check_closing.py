#!/usr/bin/env python3
"""Closes the terminal under the whole simulation, or presses Ctrl+C, and looks what is left. Then it starts again at once.

    tools/simrun --time 600 closing -- python3 src/hotel_gazebo/test/check_closing.py [--window] [-- more launch arguments]

--window opens Gazebo's window too, on whatever screen DISPLAY names.
"""
import argparse
import os
import pty
import select
import signal
import sys
import threading
import time
from pathlib import Path

import rclpy
from geometry_msgs.msg import PoseStamped
from rclpy.qos import qos_profile_sensor_data
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import LaserScan


def ours():
    """Programs in this run's own Gazebo partition, without this one and what started it."""
    mark, out, above, pid = f"GZ_PARTITION={os.environ['GZ_PARTITION']}".encode(), {}, set(), os.getpid()
    while pid > 1:
        above.add(pid)
        pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
    for p in Path("/proc").iterdir():
        try:
            if p.name.isdigit() and int(p.name) not in above and mark in (p / "environ").read_bytes().split(b"\0"):
                if words := (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip():
                    out[int(p.name)] = words[:110]
        except OSError:
            pass
    return out


class Terminal:
    def __init__(self, command):
        self.pid, self.end = pty.fork()
        if self.pid == 0:
            signal.signal(signal.SIGHUP, signal.SIG_DFL)            # as in any terminal, also when this program was started with nohup
            os.execvp("bash", ["bash", "--norc", "-ic", command + "; true"])
        self.open = True
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        """Takes what is written, or the programs would wait. Never blocks: a terminal that somebody still reads from does not close."""
        while self.open:
            if select.select([self.end], [], [], 0.1)[0]:
                try:
                    os.read(self.end, 65536)
                except OSError:
                    return

    def close(self):
        self.open = False
        self.reader.join()
        os.close(self.end)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--window", action="store_true")
    ap.add_argument("more", nargs="*")
    args = ap.parse_args()
    if "HOTEL_SIMRUN" not in os.environ:
        raise SystemExit("Start this through tools/simrun, or it could take somebody else's simulation for its own")
    command = " ".join(["ros2 launch hotel_bringup sim.launch.py world:=plain", f"gui:={str(args.window).lower()}", *args.more])
    rclpy.init()
    node = rclpy.create_node("closing")
    seen = {}
    node.create_subscription(Clock, "/clock", lambda m: seen.setdefault("clock", []).append(m.clock.sec + 1e-9 * m.clock.nanosec),
                             qos_profile_sensor_data)
    node.create_subscription(PoseStamped, "/ground_truth/pose", lambda m: seen.update(pose=(m.pose.position.x, m.pose.position.y)), 10)
    node.create_subscription(LaserScan, "/scan", lambda m: seen.update(scan=True), qos_profile_sensor_data)
    threading.Thread(target=rclpy.spin, args=(node,), daemon=True).start()
    bad, before = 0, set(ours())            # a screen for the window, for example
    ours_now = lambda: {pid: words for pid, words in ours().items() if pid not in before}

    def line(what, ok, detail):
        nonlocal bad
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {what:<46} {detail}", flush=True)

    for turn, how in enumerate(("the terminal is closed", "Ctrl+C", "the terminal is closed while it starts", "the end")):
        seen.clear()
        began, terminal = time.monotonic(), Terminal(command)
        if "while it starts" in how:
            time.sleep(4)
        else:
            while not {"clock", "pose", "scan"} <= set(seen) and time.monotonic() - began < 90:
                time.sleep(0.1)
            took = time.monotonic() - began
            time.sleep(12)
            running, clock = ours_now(), seen.get("clock", [])
            servers = [w for w in running.values() if w.startswith("gz sim") and " -g" not in w]
            line(f"start {turn + 1}: everything is there", {"clock", "pose", "scan"} <= set(seen), f"after {took:.0f} s, {len(running)} programs")
            line(f"start {turn + 1}: one Gazebo, one clock", len(servers) == 1 and all(b >= a for a, b in zip(clock, clock[1:])),
                 f"{len(servers)} servers, clock from {clock[0]:.1f} to {clock[-1]:.1f} s" if clock else "no clock")
        if how == "the end" or how == "Ctrl+C":
            os.write(terminal.end, b"\x03")
        else:
            terminal.close()
        asked = time.monotonic()
        while ours_now() and time.monotonic() - asked < 12:
            time.sleep(0.1)
        left = ours_now()
        line(f"{how}: nothing is left", not left, f"after {time.monotonic() - asked:.1f} s" if not left else f"{len(left)} left: {sorted(set(left.values()))}")
        for pid in left:
            os.kill(pid, signal.SIGKILL)
        time.sleep(0.5)
    sys.stdout.flush()
    os._exit(1 if bad else 0)


if __name__ == "__main__":
    main()
