"""Every limit the service obeys, and where the robot has to go.

Rules that guests or staff would notice come from `rules:` in config/service.yaml. The limits below them only stop a
silent or broken part of the robot from holding up the service; `limits:` in the same file can replace any of them.
"""
import math
from dataclasses import dataclass, field, fields


@dataclass(frozen=True)
class Rules:
    # From `rules:` and `menu:`. These have no defaults, so a missing one is noticed at start.
    pickup_timeout_s: float
    rooms_per_trip: int
    open_orders_per_room: int
    max_items_per_order: int
    verify_attempts: int
    retries_on_blocked_path: int
    blocked_path_wait_s: float
    menu: dict                          # item id -> {"name", "detail", "max"}, in menu order

    docking_retries: int = 3            # after the first try
    ended_shown_s: float = 600.0        # the longest a room's page may show an order that is over, in real time
    undock_attempts: int = 3
    server_wait_s: float = 10.0         # for a part of the robot that is not running
    stop_timeout_s: float = 60.0        # after a start: for whatever the robot was still doing to be cancelled
    undock_timeout_s: float = 45.0
    verify_timeout_s: float = 30.0
    relocalise_timeout_s: float = 60.0
    dock_timeout_s: float = 240.0       # the docking server also retries by itself inside one call
    drive_slack_s: float = 120.0        # added to four times the driving time at full speed
    stall_timeout_s: float = 60.0       # no movement for this long while driving counts as blocked
    cancel_wait_s: float = 5.0          # for a cancelled action to say it has stopped
    settle_s: float = 3.0               # for the battery and position to agree with an action's result
    pickup_grace_s: float = 30.0        # least time left for the guest when the service was down in between

    @classmethod
    def from_service(cls, service):
        known = {f.name for f in fields(cls)}
        given = {**service.get("limits", {}), **service["rules"]}
        unknown = set(given) - known
        if unknown:
            raise ValueError(f"config/service.yaml has rules nobody follows: {', '.join(sorted(unknown))}")
        rules = cls(menu={item["id"]: item for item in service["menu"]}, **given)
        if rules.rooms_per_trip != 1:
            raise ValueError("rooms_per_trip: the robot has one bay, so only 1 is supported")
        return rules


@dataclass(frozen=True)
class Pose:
    x: float
    y: float
    yaw: float = 0.0

    def distance(self, other):
        return math.hypot(self.x - other.x, self.y - other.y)


@dataclass(frozen=True)
class Places:
    """The positions that matter, all from the floor plan."""
    docked: Pose
    staging: Pose
    stops: dict = field(default_factory=dict)    # room -> Pose
    tags: dict = field(default_factory=dict)     # room -> tag id
    max_speed: float = 0.6

    @classmethod
    def from_layout(cls, layout):
        rooms, dock = layout["rooms"], layout["dock"]
        return cls(docked=Pose(**dock["docked"]), staging=Pose(**dock["staging"]),
                   stops={n: Pose(**r["stop"]) for n, r in rooms.items()},
                   tags={n: r["tag_id"] for n, r in rooms.items()},
                   max_speed=layout["robot"]["max_speed"])

    @staticmethod
    def road(a, b):
        """Driving distance. The corridor and the wing meet at a right angle, so this is close to the real path."""
        return abs(a.x - b.x) + abs(a.y - b.y)
