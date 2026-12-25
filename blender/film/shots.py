"""The film's shots: which seconds of the recorded delivery each one shows, and where its camera stands.

    python3 blender/film/shots.py RECORDING [PLAN.png]     prints the list, and draws the shots on the floor plan

The cameras find their places from the recording and the floor plan. They suit a delivery to any of the rooms 103 to 107.
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from recording import ROOT, Recording  # noqa: E402

sys.path.append("/usr/lib/python3/dist-packages")       # Blender's own Python has no yaml
sys.path.insert(0, str(ROOT / "tools"))
from layout import derive, load  # noqa: E402

FPS = 24
PLAN = derive(load())
BODY = .36                      # the height cameras look at: the middle of Wren
DISSOLVE = {6: 9}               # shot 6 takes over from the shot before it within this many pictures; every other join is a cut


class Shot:
    """`eye` and `look` take u, from 0 at the first frame to 1 at the last, and the recorded time; both give x, y, z."""

    def __init__(self, name, start, seconds, lens, fstop, eye, look, focus=(.1, 0, BODY)):
        self.name, self.start, self.frames = name, start, round(seconds * FPS)
        self.lens, self.fstop, self.eye, self.look, self.focus = lens, fstop, eye, look, focus
        self.lamp = None        # a soft lamp beside the camera, for this shot only: where it stands, where it points, lumens

    def time(self, k):
        """The recorded time of frame k, counted from 1. Never faster or slower than it was."""
        return self.start + (k - 1) / FPS

    def view(self, k):
        u, t = (k - 1) / (self.frames - 1), self.time(k)
        return self.eye(u, t), self.look(u, t)


def between(a, b):
    a, b = np.array(a, float), np.array(b, float)
    return lambda u, t: a + (b - a) * u


def settle(a, b):
    """From a to b, coming to rest."""
    a, b = np.array(a, float), np.array(b, float)
    return lambda u, t: a + (b - a) * (1 - (1 - min(max(u, 0), 1)) ** 2.2)


def _mix(a, b, share):
    return (1 - share) * np.array(a, float) + share * np.array(b, float)


def shots(r):
    def wren(t, ahead=0.0, z=BODY):
        a = r.smooth(r.yaw, t)
        return np.array([r.smooth(r.x, t) + ahead * math.cos(a), r.smooth(r.y, t) + ahead * math.sin(a), z])

    travel, verify = r.when("TRAVELLING"), r.when("VERIFYING")
    arrived = r.when("WAITING_FOR_PICKUP")
    empty = max(next(c[0] for c in r.cargo if c[0] > arrived and not c[2]), r.when("RETURNING", arrived))
    docked = r.when("DOCKED", r.when("DOCKING"))
    room = r.state(verify)[3]
    dock, stop, tag = PLAN["dock"], PLAN["rooms"][room]["stop"], PLAN["rooms"][room]["tag"]

    # 1. The dock: Wren turns away from it and drives out past the camera.
    off = r.first(lambda x, y, v: v > .15, travel + 1)
    dx, dy = dock["staging"]["x"], dock["staging"]["y"]
    leaves = Shot("dock_leaving", off - 2.7, 4.6, 36, 2.8, between((dx + 2.05, dy - .62, .40), (dx + 1.95, dy - .66, .40)),
                  lambda u, t: _mix((dx - .25, dy + .10, .42), (*wren(t)[:2], .42), .34 + .28 * u ** 2) - (0, 0, .08 * u ** 2))

    # 2. From the lobby, down the whole corridor, Wren going away.
    enters = r.first(lambda x, y, v: x > 8.35, off)
    away = Shot("corridor_away", enters, 4.1, 30, 4.0, between((5.95, -.42, .66), (6.65, -.40, .66)), between((13.0, .02, .58), (13.7, .02, .58)))

    # 3. Further on, a long lens: Wren comes towards the camera, the lobby glowing behind it.
    last = min(15.0, (stop["x"] if abs(tag["facing"]) < 3 else 20.0) - 2.6)
    seconds = 4.1
    comes_to = r.first(lambda x, y, v: x > last, enters)
    comes = Shot("corridor_towards", comes_to - seconds, seconds, 75, 2.8, between((last + 2.95, -.34, .44), (last + 2.90, -.34, .44)),
                 lambda u, t: wren(t, z=.40 - .07 * u) + (0, -.05, 0))
    comes.lamp = (last + 3.30, -.90, 1.95), (last, 0, .40), 260

    # 4. At the door. The camera stands behind Wren, on the side away from the door, so that door, tag and Wren are in one picture.
    ahead = np.array([math.cos(stop["yaw"]), math.sin(stop["yaw"]), 0])
    left = np.array([-ahead[1], ahead[0], 0])
    door = PLAN["rooms"][room]
    to_door = _door_side(room, left)
    here = np.array([stop["x"], stop["y"], 0])

    def by_door(forward, towards_door, z):
        return here + ahead * forward + left * to_door * towards_door + (0, 0, z)
    cut = arrived + 1.0
    reads = Shot("reads_tag", verify - 2.6, cut - verify + 2.6, 32, 2.8, between(by_door(-1.12, -1.30, .60), by_door(-1.06, -1.24, .60)),
                 between(by_door(.44, .26, .375), by_door(.46, .25, .375)))
    reads.lamp = by_door(-1.0, -.35, 1.95), by_door(0, 0, .35), 45

    # 5. What Wren has brought.
    things = Shot("the_order", cut, min(3.2, empty - cut - .04), 50, 2.8, between(by_door(.44, .98, .60), by_door(.42, .90, .58)),
                  between(by_door(.0, 0, .328), by_door(.0, 0, .314)), focus=(-.08, .06 * to_door, .33))

    things.lamp = by_door(.62, 1.02, 1.15), by_door(-.06, 0, .33), 38

    # 6. The same view a moment later, standing still: the bay is empty, the light white again, and Wren turns for home.
    eye, look = things.view(things.frames)
    taken = Shot("order_taken", empty + .06, 2.0, things.lens, things.fstop, between(eye, eye), between(look, look), focus=things.focus)
    taken.lamp = things.lamp

    # 7. Home again.
    home = Shot("docking", docked - 3.4, 4.9, 28, 2.8, settle((dx + 1.22, dy + 2.32, .82), (dx + 1.08, dy + 2.16, .80)),
                settle((dx - .72, dy - .34, .82), (dx - .74, dy - .34, .82)))
    return [leaves, away, comes, reads, things, taken, home]


def _door_side(room, left):
    """1 when the door is on Wren's left as it faces the tag, -1 on its right."""
    r = next(q for q in load()["rooms"] if q["number"] == room)
    tag = PLAN["rooms"][room]["tag"]
    door = np.array([r["center"], tag["y"]] if r["wall"] != "east" else [tag["x"], r["center"]])
    return 1 if np.dot(door - (tag["x"], tag["y"]), left[:2]) > 0 else -1


def table(r):
    first = 1
    for i, s in enumerate(shots(r), 1):
        first -= DISSOLVE.get(i, 0)
        a, b = s.start, s.time(s.frames)
        print(f"{i} {s.name:17s} {s.frames / FPS:4.1f} s  film frames {first:3d}-{first + s.frames - 1:3d}  recorded {a:6.2f}-{b:6.2f} s  {s.lens} mm f/{s.fstop}"
              f"  {r.state(a)[1]} > {r.state(b)[1]}  bay {r.load(a) or 'empty'}")
        first += s.frames
    print(f"{(first - 1) / FPS:.1f} s, {first - 1} film frames from {sum(s.frames for s in shots(r))} pictures, before the ending that assemble.py adds")


def draw(r, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    b, fig = load(), plt.figure(figsize=(13, 6.6))
    ax = fig.gca()
    for k in ("lobby", "corridor", "wing", "alcove"):
        (x0, x1), (y0, y1) = b["building"][k]["x"], b["building"][k]["y"]
        ax.fill([x0, x1, x1, x0], [y0, y0, y1, y1], color="#efe9dd")
    for f in b["furniture"]:
        (x0, x1), (y0, y1) = f["x"], f["y"]
        ax.fill([x0, x1, x1, x0], [y0, y0, y1, y1], color="#cdbfa8")
    ax.plot(r.x, r.y, color="#999", lw=.8)
    for i, s in enumerate(shots(r), 1):
        c = plt.cm.tab10(i)
        t = [s.time(k) for k in (1, s.frames)]
        ts = np.linspace(*t, 40)
        ax.plot(r.at(r.x, ts), r.at(r.y, ts), color=c, lw=4, alpha=.6)
        (e0, _), (e1, l1) = s.view(1), s.view(s.frames)
        half = math.atan(18 / s.lens)
        a = math.atan2(l1[1] - e1[1], l1[0] - e1[0])
        for q in (-half, half):
            ax.plot([e1[0], e1[0] + 1.6 * math.cos(a + q)], [e1[1], e1[1] + 1.6 * math.sin(a + q)], color=c, lw=1)
        ax.annotate(f"{i} {s.name}", e1[:2], color=c, fontsize=9, xytext=(4, -12), textcoords="offset points")
        ax.plot([e0[0], e1[0]], [e0[1], e1[1]], "o-", color=c, ms=4)
    ax.set_aspect("equal"); ax.set_xlim(-.3, 23.3); ax.set_ylim(-3.8, 5)
    fig.savefig(path, dpi=75, bbox_inches="tight")


if __name__ == "__main__":
    rec = Recording(sys.argv[1])
    table(rec)
    if len(sys.argv) > 2:
        draw(rec, sys.argv[2])
