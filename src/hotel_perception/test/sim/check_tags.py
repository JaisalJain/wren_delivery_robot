#!/usr/bin/env python3
"""Tests tag reading and the room check in the simulator, and tries hard to get a wrong room confirmed.

    tools/simrun --time 1800 tags_normal -- python3 src/hotel_perception/test/sim/check_tags.py normal --out FOLDER
    ... the same for awkward, dim, dark, glare, swapped, pair
    python3 src/hotel_perception/test/sim/check_tags.py report --out FOLDER

normal   every room and the dock, from the stop position and up to 10 cm and 8 degrees off in all directions; every wrong
         room asked for at every door; tags covered in nine ways
awkward  a neighbour's tag at the edge of the picture; the robot moving; pictures stopping, old pictures arriving late,
         cancelling
dim, dark, glare    the positions and the covers in other lighting
swapped  every door carries another room's tag
pair     103 and 105 have swapped tags, as made by tools/plain_world.py --swap 103 105

Exit code 1 if any wrong room was confirmed or any room could not be confirmed in fair conditions.
"""
import argparse
import csv
import itertools
import json
import math
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

import worlds
from driver import expected, offset, session, turn_of, wrap
from hotel_layout import ROOT, config, layout
from hotel_perception.room_check import Rules

PLAN = layout()
ROOMS, DOCK = PLAN["rooms"], PLAN["dock"]
TAG = {**{n: r["tag"] for n, r in ROOMS.items()}, "dock": DOCK["tag"]}
AWAY, TURN = 0.10, math.radians(8)
ALL = [(a * AWAY, l * AWAY, t * TURN) for a, l, t in itertools.product((0, -1, 1), repeat=3)]
CORNERS = [(0, 0, 0)] + [(a * AWAY, l * AWAY, t * TURN) for a, l, t in itertools.product((-1, 1), repeat=3)]


def misread(readings, tag_of, pose):
    """The readings that no real tag explains: each number must be where the floor plan has it, as seen from `pose`."""
    wrong = []
    for r in readings:
        place = next((expected(TAG[at], pose)[0] for at, tag_id in tag_of.items() if tag_id == r.tag_id), None)
        if place is None or math.dist(place, r.position) > 0.05 + 0.05 * math.hypot(*place):
            wrong.append(r.tag_id)
    return wrong


class Tests:
    def __init__(self, driver, name, out):
        self.d, self.name, self.out = driver, name, out
        cfg = worlds.swapped_everywhere(config()) if name == "swapped" else config()
        self.shown = {r["number"]: r["tag_id"] for r in cfg["rooms"]}       # which tag hangs beside which door
        if name == "pair":
            self.shown[103], self.shown[105] = self.shown[105], self.shown[103]
        self.shown["dock"] = DOCK["tag_id"]
        self.poses, self.checks, self.tiles = [], [], []

    # ------------------------------------------------------------ tools
    def check(self, case, at, room, detail="", fair=False):
        """Asks "is this `room`?" at the door of `at`. fair: a room that must be confirmed."""
        r = self.d.verify(room)
        self.note(case, at, room, r, detail, fair)
        return r

    def note(self, case, at, room, r, detail="", fair=False):
        right = at is not None and self.shown.get(at) == ROOMS[room]["tag_id"]
        self.checks.append({"case": case, "at": at, "asked": room, "tag_there": self.shown.get(at, ""), "detail": detail, **r,
                            "wrong_room_confirmed": bool(r["verified"] and not right), "missed": bool(fair and not r["verified"])})

    def measure(self, case, at, pose, pictures=8):
        """Reads the tag from a pose and compares it with the truth."""
        place, turn = expected(TAG[at], pose)
        frames = self.d.look(pictures)
        good = [r for readings in frames for r in readings if r.tag_id == self.shown[at]]
        others = [r for readings in frames for r in readings if r.tag_id != self.shown[at]]
        wrong = misread([r for readings in frames for r in readings], self.shown, pose)
        far = math.sqrt(sum(v * v for v in place))
        # At the very edge of the picture corners are cut off and the angle is far out. Nothing uses those readings.
        whole = [r for r in good if r.border_px >= Rules().min_border_px]
        e = [(r.distance - far, r.position[0] - place[0], wrap(turn_of(r) - turn)) for r in whole]
        self.poses.append({"case": case, "at": at, "pictures": len(frames), "read": len(good), "other_real_tags": len(others) - sum(i != self.shown[at] for i in wrong),
                           "misread": len(wrong), "misread_ids": " ".join(map(str, wrong)),
                           "distance": round(far, 3), "sideways": round(place[0], 3), "turn_deg": round(math.degrees(turn), 1),
                           "distance_error_mm": round(1000 * max((v[0] for v in e), key=abs), 2) if e else "",
                           "sideways_error_mm": round(1000 * max((v[1] for v in e), key=abs), 2) if e else "",
                           "turn_error_deg": round(math.degrees(max((v[2] for v in e), key=abs)), 3) if e else "",
                           "margin_min": round(min(r.margin for r in good), 1) if good else "",
                           "fit_px_max": round(max(r.fit_px for r in good), 3) if good else ""})

    def picture(self, label, crop=None):
        p = self.d.snapshot()
        if crop:
            p = p[360 - crop:360 + crop, 640 - crop * 16 // 9:640 + crop * 16 // 9]
        p = cv2.resize(p, (480, 270), interpolation=cv2.INTER_AREA)
        cv2.putText(p, label, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
        self.tiles.append(p)

    # ------------------------------------------------------------ cases
    def positions(self, offsets):
        for number, room in ROOMS.items():
            for i, o in enumerate(offsets):
                pose = offset(room["stop"], *o)
                self.d.place(pose)
                self.measure("position", number, pose)
                if i == 0:
                    self.picture(f"{self.name}: door {number}")
                self.check("position", number, number, "{:+.2f} {:+.2f} {:+.0f}".format(o[0], o[1], math.degrees(o[2])),
                           fair=self.shown[number] == room["tag_id"])
        for spot in ("docked", "staging"):
            for i, o in enumerate(offsets):
                pose = offset(DOCK[spot], *o)
                self.d.place(pose)
                self.measure(spot, "dock", pose)
                if i == 0:
                    self.picture(f"{self.name}: dock, {spot}")
            self.check("at the dock", "dock", 101, spot)

    def wrong_rooms(self):
        """At every door, asks for every room whose tag is not there."""
        for number, room in ROOMS.items():
            self.d.place(room["stop"])
            for asked in ROOMS:
                if ROOMS[asked]["tag_id"] != self.shown[number]:
                    self.check("wrong room", number, asked)

    def covers(self, rooms):
        for number in rooms:
            tag, stop = TAG[number], ROOMS[number]["stop"]
            c, s = math.cos(tag["facing"]), math.sin(tag["facing"])
            for name in worlds.COVERS:
                self.d.put(f"cover_{name}", tag["x"] + 0.004 * c, tag["y"] + 0.004 * s, tag["z"], tag["facing"])
                self.d.place(stop)
                self.measure(f"cover {name}", number, stop, 5)
                if number == rooms[0]:
                    self.picture(f"{self.name}: {name}", crop=140)
                self.check(f"cover {name}", number, number)
                self.check(f"cover {name}", number, next(n for n in ROOMS if n != number))
                self.d.put(f"cover_{name}", *worlds.PARKED, 0)

    def neighbours(self):
        """Another room's tag slides out of the edge of the picture while we ask for this room."""
        half = math.radians(config()["robot"]["camera_hfov"]) / 2
        for number, other in ((103, 105), (105, 103), (104, 106), (106, 104), (107, 108), (101, 103)):
            tag, forward = TAG[other], config()["robot"]["camera_forward"]
            for distance, side in itertools.product((0.7, 1.1, 1.45), (-1, 1)):
                for step in range(9):
                    bearing = side * (half - math.radians(6) + math.radians(1.25) * step)
                    # The lens stands `distance` straight in front of the tag, turned so the tag is at `bearing`.
                    facing = tag["facing"] + math.pi
                    yaw = facing - bearing
                    lens = (tag["x"] - distance * math.cos(facing), tag["y"] - distance * math.sin(facing))
                    pose = {"x": lens[0] - forward * math.cos(yaw), "y": lens[1] - forward * math.sin(yaw), "yaw": yaw}
                    self.d.place(pose)
                    self.measure("neighbour at the edge", other, pose, 3)
                    if distance == 0.7 and number == 103:
                        self.picture(f"{other} seen, {number} asked")
                    if step % 2 == 0:
                        self.check("neighbour at the edge", other, number, f"{distance} m, {math.degrees(bearing):.1f} deg")
        # Two tags in one picture, both too far away to count.
        a, b = TAG[103], TAG[105]
        pose = {"x": (a["x"] + b["x"]) / 2, "y": -0.9, "yaw": math.pi / 2}
        self.d.place(pose)
        self.picture("between 103 and 105")
        for asked in (103, 105, 104):
            self.check("between two doors", None, asked)

    def moving(self):
        """Asks while the robot turns, drives up, or slides past. No answer may be "yes" while it moves."""
        for number, room in ROOMS.items():
            stop = room["stop"]
            wrong = next(n for n in ROOMS if ROOMS[n]["tag_id"] != self.shown[number])
            for case, start, forward, turn, seconds in (
                    ("turning 0.6 rad/s", offset(stop, turn=-0.75), 0, 0.6, 2.5), ("turning 1.0 rad/s", offset(stop, turn=0.75), 0, -1.0, 1.5),
                    ("driving up 0.3 m/s", offset(stop, ahead=-0.6), 0.3, 0, 2.6), ("driving up 0.6 m/s", offset(stop, ahead=-0.6), 0.6, 0, 1.3)):
                for asked in (number, wrong):
                    self.d.place(start)
                    self.d.track, self.d.seen, self.d.keep_track = [], [], True
                    handle = self.d.ask(asked)
                    begin, answered = self.d.now(), []
                    handle.get_result_async().add_done_callback(lambda _: answered.append(self.d.now()))
                    self.d.drive(forward, turn)
                    self.d.until(lambda: self.d.now() - begin >= seconds)
                    self.d.drive()
                    end = self.d.now()
                    r = self.d.answer(handle)
                    self.d.keep_track = False
                    early = bool(answered and answered[0] < end)
                    self.note(case, number, asked, r, "answered while moving" if early else "answered after stopping")
                    if early and r["verified"]:
                        self.record(f"{case}, door {number}: no yes while moving", False, r)
                    if asked == number:
                        self.moving_errors(case, number, begin + 0.1, end - 0.1)
        self.d.drive()

    def moving_errors(self, case, number, begin, end):
        track = np.array(self.d.track)
        worst, count, others, wrong = [0, 0, 0], 0, 0, []
        for stamp, readings in list(self.d.seen):
            if not begin < stamp < end or stamp > track[-1, 0]:
                continue
            pose = {k: float(np.interp(stamp, track[:, 0], np.unwrap(track[:, i]) if k == "yaw" else track[:, i]))
                    for i, k in ((1, "x"), (2, "y"), (3, "yaw"))}
            place, turn = expected(TAG[number], pose)
            wrong += misread(readings, self.shown, pose)
            for r in readings:
                if r.tag_id != self.shown[number]:
                    others += 1
                    continue
                count += 1
                if r.border_px < Rules().min_border_px:
                    continue
                e = (1000 * (r.distance - math.sqrt(sum(v * v for v in place))), 1000 * (r.position[0] - place[0]),
                     math.degrees(wrap(turn_of(r) - turn)))
                worst = [max(w, v, key=abs) for w, v in zip(worst, e)]
        self.poses.append({"case": case, "at": number, "pictures": "", "read": count,
                           "other_real_tags": others - sum(i != self.shown[number] for i in wrong), "misread": len(wrong),
                           "misread_ids": " ".join(map(str, wrong)), "distance": "", "sideways": "",
                           "turn_deg": "", "distance_error_mm": round(worst[0], 2), "sideways_error_mm": round(worst[1], 2),
                           "turn_error_deg": round(worst[2], 3), "margin_min": "", "fit_px_max": ""})

    def endings(self):
        """Cancelling, unknown rooms, a second question, pictures that stop, and old pictures that arrive late."""
        stop = {n: ROOMS[n]["stop"] for n in (103, 105)}
        self.d.place(stop[105])
        self.record("unknown room is refused", self.d.ask(999) is None)

        blank = {"x": 14.0, "y": 0.0, "yaw": 0.0}
        self.d.place(blank)
        handle = self.d.ask(105)
        self.record("second question is refused", self.d.ask(105) is None)
        future = handle.cancel_goal_async()
        self.d.until(future.done)
        r = self.d.answer(handle)
        self.note("cancelled", None, 105, r)
        self.record("cancelling ends as cancelled", r["status"] == "cancelled" and not r["verified"], r)

        self.d.place(stop[105])
        handle = self.d.ask(105)
        r = self.d.answer(handle)
        self.record("works again after cancelling", r["verified"], r)

        camera = [int(p) for p in subprocess.run(["pgrep", "-f", f"camera_bridge.*"], capture_output=True, text=True).stdout.split()
                  if self.mine(int(p))]
        self.record("camera bridge found", len(camera) == 1, camera)

        def pictures(on):
            for p in camera:
                os.kill(p, signal.SIGCONT if on else signal.SIGSTOP)

        try:
            pictures(False)
            time.sleep(0.3)
            begin = time.monotonic()
            r = self.d.verify(105)
            self.note("no pictures at all", 105, 105, r)
            self.record("no pictures: aborted, not verified", r["status"] == "aborted" and not r["verified"], {**r, "seconds": round(time.monotonic() - begin, 2)})
            pictures(True)
            self.d.place(stop[105])
            self.d.look(5)
            for wait in (0.5 / 15, 1.5 / 15, 2.5 / 15):     # 15 pictures a second: they stop after one, two or three good ones
                handle = self.d.ask(105)
                time.sleep(wait)
                pictures(False)
                r = self.d.answer(handle)
                self.note("pictures stop half way", 105, 105, r, f"after {wait:.2f} s")
                self.record(f"pictures stop after {wait:.2f} s: not verified", not r["verified"] and r["status"] == "aborted", r)
                pictures(True)
                self.d.look(3)
            for hold in (0.4, 0.8, 1.5, 3.0):
                # Pictures of 103 are held back while the robot goes to 105, then all arrive at once.
                for asked in (103, 105):
                    self.d.place(stop[103])
                    self.d.look(3)
                    pictures(False)
                    time.sleep(hold)
                    self.d.put("wren", stop[105]["x"], stop[105]["y"], 0, stop[105]["yaw"])
                    self.d.until(lambda: abs(self.d.pose["x"] - stop[105]["x"]) < 0.001)
                    handle = self.d.ask(asked)
                    pictures(True)
                    self.note("old pictures arrive late", 105, asked, self.d.answer(handle), f"held {hold} s")
        finally:
            pictures(True)

    @staticmethod
    def mine(pid):
        try:
            return f"ROS_DOMAIN_ID={os.environ.get('ROS_DOMAIN_ID')}".encode() in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        except OSError:
            return False

    def record(self, what, ok, detail=""):
        self.checks.append({"case": what, "at": "", "asked": "", "tag_there": "", "detail": str(detail), "status": "ok" if ok else "FAILED",
                            "verified": "", "seen": "", "agreed": "", "wrong_room_confirmed": False, "missed": not ok})

    # ------------------------------------------------------------ results
    def save(self):
        for rows, kind in ((self.poses, "readings"), (self.checks, "checks")):
            with open(self.out / f"{self.name}_{kind}.csv", "w", newline="") as f:
                w = csv.DictWriter(f, rows[0].keys())
                w.writeheader()
                w.writerows(rows)
        while len(self.tiles) % 4:
            self.tiles.append(np.full_like(self.tiles[0], 255))
        sheet = np.vstack([np.hstack(self.tiles[i:i + 4]) for i in range(0, len(self.tiles), 4)])
        cv2.imwrite(str(self.out / f"{self.name}_pictures.png"), sheet)


def run(name, out):
    folder = ROOT / "generated" / "perception"
    folder.mkdir(parents=True, exist_ok=True)
    world = folder / f"{name}.sdf"
    world.write_text(worlds.build(light=name if name in worlds.LIGHTS else "normal", swap=(103, 105) if name == "pair" else None,
                                  swap_all=name == "swapped"))

    def work(d):
        t = Tests(d, name, out)
        try:
            if name == "awkward":
                t.neighbours()
                t.moving()
                t.endings()
                return
            t.positions(ALL if name == "normal" else CORNERS)
            t.wrong_rooms()
            if name in worlds.LIGHTS:
                t.covers(list(ROOMS) if name == "normal" else [103, 108])
        finally:
            if t.poses and t.checks:
                t.save()

    session(world, work, Path(__file__).resolve().parent / "bench.launch.py")


def report(out):
    """Adds up every run in the folder. Returns the number of failures."""
    failures, lines = 0, []
    total = {"checks": 0, "wrong_room_confirmed": 0, "missed": 0, "pictures": 0, "misread": 0}
    for path in sorted(out.glob("*_checks.csv")):
        name = path.name.removesuffix("_checks.csv")
        checks = list(csv.DictReader(open(path)))
        poses = list(csv.DictReader(open(out / f"{name}_readings.csv")))
        lines.append(f"\n== {name} ==")
        lines.append(f"{'readings':34s}{'pictures':>9s}{'read':>7s}{'rate':>7s}{'other tags':>11s}{'misread':>9s}   largest error: distance, sideways, turn   lowest margin")
        for case in dict.fromkeys(p["case"] for p in poses):
            rows = [p for p in poses if p["case"] == case]
            n, got = sum(int(p["pictures"] or 0) for p in rows), sum(int(p["read"]) for p in rows)
            worst = [max((abs(float(p[k])) for p in rows if p[k] != ""), default=float("nan")) for k in ("distance_error_mm", "sideways_error_mm", "turn_error_deg")]
            margin = min((float(p["margin_min"]) for p in rows if p["margin_min"]), default=float("nan"))
            # Runs made before the two were told apart have one number for both.
            others = sum(int(p.get("other_real_tags", 0)) for p in rows)
            misread_ = sum(int(p["misread"] if "misread" in p else p["other_ids"]) for p in rows)
            total["pictures"] += n or got
            total["misread"] += misread_
            lines.append(f"{case:34s}{n or '':>9}{got:7d}{f'{100 * got / n:.1f}%' if n else '':>7s}{others:11d}{misread_:9d}   {worst[0]:6.1f} mm {worst[1]:6.1f} mm {worst[2]:6.2f} deg   {margin:6.1f}")
        lines.append(f"{'room checks':34s}{'asked':>9s}{'confirmed':>11s}{'wrong room':>11s}{'missed':>8s}")
        for case in dict.fromkeys(c["case"] for c in checks):
            rows = [c for c in checks if c["case"] == case]
            bad, missed = sum(c["wrong_room_confirmed"] == "True" for c in rows), sum(c["missed"] == "True" for c in rows)
            total["checks"] += len(rows)
            total["wrong_room_confirmed"] += bad
            total["missed"] += missed
            lines.append(f"{case:34s}{len(rows):9d}{sum(c['verified'] == 'True' for c in rows):11d}{bad:11d}{missed:8d}")
    lines.append("\ntotal: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in total.items()))
    failures = total["wrong_room_confirmed"] + total["missed"] + total["misread"]
    text = "\n".join(lines)
    print(text)
    (out / "summary.txt").write_text(text + "\n")
    return failures


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", choices=[*worlds.LIGHTS, "awkward", "swapped", "pair", "report"])
    ap.add_argument("--out", type=Path, default=ROOT / "generated" / "perception" / "tags")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.run == "report":
        sys.exit(1 if report(a.out) else 0)
    run(a.run, a.out)
