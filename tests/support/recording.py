"""One recorded run: everything that was measured, in simulation time. It can be saved, read back and judged again."""
import gzip
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROWS = {"pose": 4, "belief": 4, "odom": 4, "command": 3, "battery": 2}


@dataclass
class Run:
    pose: np.ndarray = None        # t, x, y, yaw    Gazebo's true pose of the robot
    belief: np.ndarray = None      # t, x, y, yaw    where the robot thinks it is (map -> base_footprint)
    odom: np.ndarray = None        # t, x, y, yaw    the EKF
    command: np.ndarray = None     # t, forward, turn    /cmd_vel
    battery: np.ndarray = None     # t, current
    scans: list = field(default_factory=list)            # t of every LiDAR message
    states: list = field(default_factory=list)           # [t, state, order_id, room, detail]  when it changes
    cargo: list = field(default_factory=list)            # [t, order_id, {item: count}]        when it changes
    contacts: list = field(default_factory=list)         # [t, one body, other body]
    command_sources: list = field(default_factory=list)  # [t, [nodes that publish /cmd_vel]]   when it changes
    announced: list = field(default_factory=list)        # [t, room, order_id]   a guest was told "at your door"
    checks: list = field(default_factory=list)           # [begun, ended, verified, tag that was read]   every /verify_room, from the robot's side
    things: dict = field(default_factory=dict)           # name -> kind, size or radius, person, track [[t, x, y, yaw]], gone
    marks: list = field(default_factory=list)            # [t, label, value]     what the test did, and when
    about: dict = field(default_factory=dict)            # world, robot and so on

    def __post_init__(self):
        for name, width in ROWS.items():
            value = getattr(self, name)
            setattr(self, name, np.asarray([] if value is None else value, float).reshape(-1, width))

    def between(self, start, end):
        """The part of the run from one moment to another."""
        cut = lambda rows: [r for r in rows if start <= r[0] <= end]
        inside = lambda a: a[(a[:, 0] >= start) & (a[:, 0] <= end)]
        before = [s for s in self.states if s[0] < start][-1:]
        return Run(**{n: inside(getattr(self, n)) for n in ROWS}, scans=[t for t in self.scans if start <= t <= end],
                   states=[[start, *s[1:]] for s in before] + cut(self.states), cargo=cut(self.cargo), contacts=cut(self.contacts),
                   command_sources=self.command_sources, announced=cut(self.announced),
                   checks=[c for c in self.checks if start <= c[1] <= end], things=self.things,
                   marks=cut(self.marks), about=self.about)

    def at(self, t, rows="pose"):
        """x, y, yaw at one moment."""
        a = getattr(self, rows)
        yaw = np.unwrap(a[:, 3])
        return tuple(float(np.interp(t, a[:, 0], v)) for v in (a[:, 1], a[:, 2], yaw))

    def marked(self, label):
        return [m for m in self.marks if m[1] == label]

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {k: (np.round(v, 5).tolist() if isinstance(v, np.ndarray) else v) for k, v in self.__dict__.items()}
        with gzip.open(path, "wt") as f:
            json.dump(data, f)
        return path

    @classmethod
    def read(cls, path):
        with gzip.open(path, "rt") as f:
            return cls(**json.load(f))
