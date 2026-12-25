"""One recorded delivery: where Wren was at any time, and when each thing happened. Needs numpy only.

A recording is the .run.json.gz of a test: `pose` holds [time, x, y, heading] at 50 Hz, `states` and `cargo` hold what changed and when.
"""
import gzip
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WREN = json.loads((ROOT / "assets/robot/wren.json").read_text())
WHEEL = next(c for c in WREN["collision"] if c["name"] == "wheel")
TRAIL = 0.012                   # a caster's wheel runs this far behind its swivel

# Red, green, blue, seconds for one pulse (0: steady), lowest brightness in it: as src/hotel_gazebo/scripts/display shows them
RESTING, TRAVELLING, ARRIVED, HELP = (1, .78, .48, 0, 1), (1, .78, .48, 3.2, .25), (.03, .70, .18, 0, 1), (1, .33, 0, 0, 1)
BAND = {**dict.fromkeys(("UNDOCKING", "TRAVELLING", "VERIFYING", "RETURNING", "DOCKING"), TRAVELLING), "WAITING_FOR_PICKUP": ARRIVED,
        "NEEDS_HELP": HELP}


class Recording:
    def __init__(self, path):
        d = json.loads(gzip.open(path).read())
        p = np.array(d["pose"], float)
        p = p[np.concatenate([[True], np.diff(p[:, 0]) > 0])]
        self.t, self.x, self.y, self.yaw = p[:, 0], p[:, 1], p[:, 2], np.unwrap(p[:, 3])
        self.states, self.cargo = d["states"], d["cargo"]
        self._wheels()
        self.speed = np.convolve(np.hypot(np.gradient(self.x, self.t), np.gradient(self.y, self.t)), np.ones(15) / 15, "same")

    def _wheels(self):
        """How far each wheel has turned and where the casters point, from the way driven."""
        dx, dy, turn = np.diff(self.x), np.diff(self.y), np.diff(self.yaw)
        c, s = np.cos(self.yaw[:-1]), np.sin(self.yaw[:-1])
        ahead, side = dx * c + dy * s, dy * c - dx * s
        apart = WHEEL["centre"][0][1]
        self.left, self.right = (np.concatenate([[0], np.cumsum(ahead - k * apart * turn)]) / WHEEL["radius"] for k in (1, -1))
        self.casters = []
        for cx, _, _ in next(c for c in WREN["collision"] if c["name"] == "caster")["centre"]:
            a, out = 0.0, [0.0]
            for u, v, w in zip(ahead, side + cx * turn, turn):
                for _ in range(4):
                    a += (v * math.cos(a) - u * math.sin(a)) / TRAIL / 4 - w / 4
                out.append(a)
            self.casters.append(np.array(out))

    def at(self, series, t):
        return np.interp(t, self.t, series)

    def smooth(self, series, t, width=.5):
        """The same value without small movements, for a camera that follows."""
        w = np.linspace(-2, 2, 41)
        return float(np.average(self.at(series, t + w * width), weights=np.exp(-w * w / 2)))

    def state(self, t):
        return next((s for s in reversed(self.states) if s[0] <= t), self.states[0])

    def load(self, t):
        return next((c for c in reversed(self.cargo) if c[0] <= t), self.cargo[0])[2]

    def band(self, t):
        """Colour of the light band and its brightness, 0 to 1."""
        r, g, b, period, low = BAND.get(self.state(t)[1], RESTING)
        wave = .5 + .5 * math.cos(2 * math.pi * t / period) if period else 1
        return (r, g, b), low + (1 - low) * wave

    def when(self, name, after=0.0):
        """The first time this state began."""
        found = next((s for s in self.states if s[1] == name and s[0] >= after), None)
        if not found:
            raise SystemExit(f"the recording has no {name} after {after:.1f} s")
        return found[0]

    def first(self, test, after):
        """The first moment after `after` for which test(x, y, speed) holds."""
        i = np.flatnonzero((self.t >= after) & test(self.x, self.y, self.speed))
        if not len(i):
            raise SystemExit("the recording does not show the way this film needs; take a delivery to room 103 or further")
        return float(self.t[i[0]])
