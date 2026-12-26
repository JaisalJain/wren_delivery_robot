"""Turns a recorded run into measured results. Nothing here talks to a simulator, so any recording can be judged.

Positions are Gazebo's true ones. What the robot believes is used only where the belief itself is being judged.
"""
import functools
import math

import numpy as np
from scipy.spatial import cKDTree

from . import geometry as geo
from . import plan
from .plan import DOCK, LAYOUT, MEASURING_ERROR, ROBOT
from .results import at_least, at_most, exactly, more_than, noted, true

STEP = 0.02
LOOK = 0.04       # spacing of the samples used for distances


# ---------------------------------------------------------------- movement

def motion(run):
    """Uniform samples of true motion: t, forward speed, sideways speed, turning speed, change of speed."""
    p = run.pose
    if len(p) < 20:
        return np.zeros((0, 5))
    t = np.arange(p[0, 0], p[-1, 0], STEP)
    x, y, yaw = np.interp(t, p[:, 0], p[:, 1]), np.interp(t, p[:, 0], p[:, 2]), np.interp(t, p[:, 0], np.unwrap(p[:, 3]))

    def slope(v, k):
        d = np.zeros_like(v)
        if len(v) > 2 * k:
            d[k:-k] = (v[2 * k:] - v[:-2 * k]) / (2 * k * STEP)
        return d

    vx, vy, w = slope(x, 3), slope(y, 3), slope(yaw, 3)
    forward, side = vx * np.cos(yaw) + vy * np.sin(yaw), -vx * np.sin(yaw) + vy * np.cos(yaw)
    change = slope(np.abs(forward), 5)
    keep = np.ones(len(t), bool)
    keep[:8] = keep[-8:] = False
    for mark in run.marked("pushed"):           # a push by the test is not the robot's own movement
        keep &= np.abs(t - mark[0]) > 0.35
    return np.stack([t, forward, side, w, change], axis=1)[keep]


def _during(run, t):
    """True where the robot is docking, leaving the dock or facing a tag panel."""
    careful = np.zeros(len(t), bool)
    ends = [s[0] for s in run.states[1:]] + [math.inf]
    for (start, state, *_), end in zip(run.states, ends):
        if state in ("DOCKING", "UNDOCKING", "VERIFYING"):
            careful |= (t >= start) & (t < end)
    for _, _, span in run.marked("careful"):
        careful |= (t >= span[0]) & (t <= span[1])
    return careful


def movement(run):
    m = motion(run)
    if not len(m):
        return [true("the true position was recorded", False)]
    t, v, w, change = m[:, 0], m[:, 1], m[:, 3], m[:, 4]
    slack, careful = 1 + MEASURING_ERROR, _during(run, t)
    travelled = float(np.abs(v).sum() * STEP)
    checks = [
        noted("distance driven, m", travelled),
        at_most("top speed", np.hypot(v, m[:, 2]).max(), round(plan.TOP_SPEED + plan.SPEED_ERROR, 3), "m/s"),
        at_most("speeding up", max(change.max(), 0), round(plan.SPEEDING_UP * slack, 3), "m/s2"),
        at_most("braking", max(-change.min(), 0), round(plan.BRAKING * slack, 3), "m/s2"),
        at_most("turning", np.abs(w).max(), round(plan.TURNING + plan.SPEED_ERROR, 3), "rad/s"),
        at_most("reversing speed", max(-v.min(), 0), round(plan.REVERSING + plan.SPEED_ERROR, 3), "m/s"),
    ]
    if careful.any():
        checks.append(at_most("turning while docking or facing a tag", np.abs(w[careful]).max(),
                              round(plan.CAREFUL_TURNING + plan.SPEED_ERROR, 3), "rad/s"))
    x = np.interp(t, run.pose[:, 0], run.pose[:, 1])
    y = np.interp(t, run.pose[:, 0], run.pose[:, 2])
    away = np.hypot(x - DOCK["docked"]["x"], y - DOCK["docked"]["y"]) > 1.0
    checks.append(noted("reversing away from the dock, m", float(-(v[away & (v < -0.02)]).sum() * STEP),
                        "allowed only when recovering"))
    return checks


def longest_stop(run, start=None, end=None):
    """Longest time without moving, in seconds."""
    m = motion(run)
    if start is not None:
        m = m[(m[:, 0] >= start) & (m[:, 0] <= end)]
    still = (np.hypot(m[:, 1], m[:, 2]) < 0.02) & (np.abs(m[:, 3]) < 0.05)
    return _longest(still) * STEP


def time_to_go_on(run, free, by=0.5):
    """Seconds from the moment the way is free until the robot sets off for good. inf if it never does.

    For good means that it does not stand still again before it is `by` further, metres and radians added up, so a twitch or some
    shuffling does not count. Less than 0.3 s at rest is only the change from a turn to a drive.
    """
    p = _samples(run)
    p = p[p[:, 0] >= free]
    if not len(p):
        return math.inf
    far = np.flatnonzero(np.hypot(p[:, 1] - p[0, 1], p[:, 2] - p[0, 2]) + np.abs(p[:, 3] - p[0, 3]) >= by)
    if not len(far):
        return math.inf
    v, w = _speeds(run, p[:, 0])
    still, start, count = (np.abs(v) < 0.02) & (np.abs(w) < 0.05), 0, 0
    for i in range(far[0]):
        count = count + 1 if still[i] else 0
        if count * LOOK >= 0.3 or (count and count == i + 1):
            start = i + 1
    return float(p[start, 0] - free)


def turned(run, start, end):
    """Degrees between two moments: from first to last heading, and everything it turned to and fro."""
    p = run.pose[(run.pose[:, 0] >= start) & (run.pose[:, 0] <= end)]
    steps = np.diff(np.unwrap(p[:, 3])) if len(p) > 1 else np.zeros(1)
    return abs(math.degrees(steps.sum())), math.degrees(np.abs(steps).sum())


def _longest(flags):
    best = count = 0
    for f in flags:
        count = count + 1 if f else 0
        best = max(best, count)
    return best


# ---------------------------------------------------------------- what is around the robot

def _samples(run):
    p = run.pose
    if not len(p):
        return np.zeros((0, 4))
    t = np.arange(p[0, 0], p[-1, 0] + 1e-9, LOOK)
    return np.stack([t, np.interp(t, p[:, 0], p[:, 1]), np.interp(t, p[:, 0], p[:, 2]),
                     np.interp(t, p[:, 0], np.unwrap(p[:, 3]))], axis=1)


def _thing_at(thing, t):
    """Where a placed thing is at each moment, and whether it is there at all."""
    track = np.asarray(thing["track"], float).reshape(-1, 4)
    where = np.stack([np.interp(t, track[:, 0], track[:, 1]), np.interp(t, track[:, 0], track[:, 2]),
                      np.interp(t, track[:, 0], np.unwrap(track[:, 3]))], axis=1)
    return where, (t >= track[0, 0]) & (t <= (thing.get("gone") or math.inf))


def thing_distance(run, name, p=None):
    """Body-to-body distance to one placed thing or person at every sample. inf while it is not there."""
    p = _samples(run) if p is None else p
    thing = run.things[name]
    where, there = _thing_at(thing, p[:, 0])
    if "radius" in thing:
        gap = geo.circle_distance(geo.body(p), where[:, :2], thing["radius"])
    else:
        gap = geo.polygon_distance(geo.body(p), geo.rectangle(where[:, 0], where[:, 1], where[:, 2], *thing["size"][:2]))
    return np.where(there, gap, math.inf)


def fixed_distance(run, p=None):
    """Closest wall or piece of furniture: (distance at every sample, name of the closest at the worst moment)."""
    p = _samples(run) if p is None else p
    body, best, name = geo.body(p), np.full(len(p), math.inf), ""
    for b in geo.fixed_boxes():
        q = geo.box_corners(b)[None]
        far = np.hypot(np.maximum(np.maximum(b["x0"] - p[:, 1], p[:, 1] - b["x1"]), 0),
                       np.maximum(np.maximum(b["y0"] - p[:, 2], p[:, 2] - b["y1"]), 0)) > 1.5
        if far.all():
            continue
        gap = np.where(far, math.inf, geo.polygon_distance(body, q))
        if gap.min() < best.min():
            name = b["name"]
        best = np.minimum(best, gap)
    return best, name


JUST_STOPPED = 1.0       # seconds


def touching(run):
    """Contacts reported by the simulator, and distances worked out separately from the true positions."""
    p = _samples(run)
    fixed, where = fixed_distance(run, p)
    first = f"first with {run.contacts[0][2]} at {run.contacts[0][0]:.1f} s" if run.contacts else ""
    checks = [exactly("contacts reported by the simulator", len(run.contacts), 0, first),
              more_than("closest to a wall or furniture", fixed.min(initial=math.inf), 0, "m", where)]
    for name, thing in run.things.items():
        if thing.get("flat"):
            continue
        gap = thing_distance(run, name, p)
        if thing.get("person"):
            # The walkers are blind and may walk into a robot that has long stopped. If it moved only a moment ago, it stopped too late.
            gap = np.where(_lately(p[:, 0], _moving(run, p), JUST_STOPPED), gap, math.inf)
            checks.append(more_than(f"closest to {name} while moving or just stopped", gap.min(initial=math.inf), 0, "m"))
        else:
            checks.append(more_than(f"closest to {name}", gap.min(initial=math.inf), 0, "m"))
    return checks


def _moving(run, p):
    v, w = _speeds(run, p[:, 0])
    return (np.abs(v) > 0.02) | (np.abs(w) > 0.1)


def _lately(t, yes, seconds):
    """True where something was true at that moment or up to so many seconds before."""
    last = np.maximum.accumulate(np.where(yes, t, -math.inf))
    return t - last <= seconds


def _speeds(run, t):
    m = motion(run)
    if not len(m):
        return np.zeros(len(t)), np.zeros(len(t))
    return np.interp(t, m[:, 0], m[:, 1], 0, 0), np.interp(t, m[:, 0], m[:, 3], 0, 0)


def keeping_distance(run, *things):
    """Body-to-body distance to every person: judged while the robot moves, noted while it stands. Turning on the spot is moving.

    things: names of things that must be given as much room as a person.
    """
    p = _samples(run)
    moving, checks = _moving(run, p), []
    for name, thing in run.things.items():
        if thing.get("person") and not things or name in things:
            gap = thing_distance(run, name, p)
            near = np.where(moving, gap, math.inf).min(initial=math.inf)
            still = np.where(moving, math.inf, gap).min(initial=math.inf)
            checks += [at_least(f"closest to {name} while moving", near, plan.PERSON_DISTANCE, "m"),
                       noted(f"closest to {name} while standing, m", still, "the person walked into the standing robot" if still <= 0 else "")]
    return checks


def _from_middle(run, name, p):
    """From the robot's middle to the nearest side of one placed thing or person at every sample. inf while it is not there."""
    thing = run.things[name]
    where, there = _thing_at(thing, p[:, 0])
    if "radius" in thing:
        gap = np.maximum(np.hypot(where[:, 0] - p[:, 1], where[:, 1] - p[:, 2]) - thing["radius"], 0)
    else:
        gap = geo.circle_distance(geo.rectangle(where[:, 0], where[:, 1], where[:, 2], *thing["size"][:2]), p[:, 1:3], 0.0)
    return np.where(there, gap, math.inf)


def _strangers(run):
    """What the LiDAR sees and the map does not show. Lower things are the depth camera's business."""
    return [n for n, t in run.things.items() if not t.get("flat") and (t.get("person") or t["size"][2] >= ROBOT["lidar_height"])]


def room_to_turn(run):
    """No turn on the spot while anything that is not on the map stands within the turning circle plus 0.30 m of the robot's middle."""
    p = _samples(run)
    v, w = _speeds(run, p[:, 0])
    turning, longest, note = (np.abs(v) < 0.02) & (np.abs(w) > 0.1), 0.0, ""
    for name in _strangers(run):
        gap = _from_middle(run, name, p)
        time = _longest(turning & (gap < plan.TURNING_ROOM)) * LOOK
        if time > longest:
            longest, note = time, f"{name}, {gap[turning].min():.2f} m from the middle"
    return at_most(f"time turning on the spot with something within {plan.TURNING_ROOM} m", longest, plan.REACTION, "s", note)


def free_again(run, since):
    """The moment from which nothing stands in the room that a turn needs any more, or `since` if nothing did. inf if something still does."""
    p = _samples(run)
    p = p[p[:, 0] >= since]
    near = np.zeros(len(p), bool)
    for name in _strangers(run):
        near |= _from_middle(run, name, p) < plan.TURNING_ROOM
    last = np.flatnonzero(near)
    return since if not len(last) else math.inf if last[-1] == len(p) - 1 else float(p[last[-1] + 1, 0])


def found_out(run, answer, yes, label="/relocalise"):
    """What /relocalise answered, how soon, and whether the robot turned once round for it, or not at all."""
    round_, all_ = turned(run, answer.asked, answer.answered)
    start, end = run.at(answer.asked), run.at(answer.answered)
    return [at_most(f"{label}: time until it answers", answer.answered - answer.asked, plan.FINDS_ITSELF, "s", answer.message),
            exactly(f"{label}: found its position", answer.success, yes, answer.message),
            at_least(f"{label}: turned", round_, 355, "degrees") if yes else at_most(f"{label}: turned", all_, 1.0, "degrees"),
            at_most(f"{label}: moved from its place", math.dist(start[:2], end[:2]), 0.03, "m")]


def waiting_for(run, name, start, end):
    """Free space left to someone who stands at the tag panel, body to body, at every moment that the robot waits for them."""
    p = _samples(run)
    gap = thing_distance(run, name, p)[(p[:, 0] >= start) & (p[:, 0] <= end)]
    least, most = (gap.min(), gap.max()) if len(gap) else (0, math.inf)
    return [at_least(f"least free space to {name} while waiting for them", least, plan.PANEL_DISTANCE[0], "m"),
            at_most(f"most free space to {name} while waiting for them", most, plan.PANEL_DISTANCE[1], "m")]


def _mean_speed(run, t, span):
    """The distance covered in the time that begins at each moment, divided by that time."""
    p = run.pose
    x, y = (np.interp(t + span, p[:, 0], p[:, k]) - np.interp(t, p[:, 0], p[:, k]) for k in (1, 2))
    speed = np.hypot(x, y) / span
    for mark in run.marked("pushed"):           # a push by the test is not the robot's own movement
        speed[np.abs(t - mark[0]) < 0.35 + span] = 0
    return speed


def looking_ahead(run):
    """Slows down for anything ahead within 1.2 m, and never keeps driving at something within 0.35 m.

    The speed is the distance covered in 0.1 s: one turn of the LiDAR, so the robot cannot answer to anything faster than that. It gets no
    allowance, because the true position has no error worth one. The fastest single sample is written down beside it.
    """
    p = _samples(run)
    mean, span = _mean_speed(run, p[:, 0], plan.SPEED_SPAN), math.ceil(plan.SPEED_SPAN / LOOK)
    v, _ = _speeds(run, p[:, 0])
    backwards = v < -0.02
    front = lambda q: np.where(backwards, geo.ahead_of_polygon(p, q, True), geo.ahead_of_polygon(p, q))
    seen = {}
    for name, thing in run.things.items():
        if thing.get("flat"):
            continue
        where, there = _thing_at(thing, p[:, 0])
        if "radius" in thing:
            gap = np.where(backwards, geo.ahead_of_circle(p, where[:, :2], thing["radius"], True),
                           geo.ahead_of_circle(p, where[:, :2], thing["radius"]))
        else:
            gap = front(geo.rectangle(where[:, 0], where[:, 1], where[:, 2], *thing["size"][:2]))
        seen[name] = np.where(there, gap, math.inf)
    for b in geo.fixed_boxes():
        if (np.hypot(np.maximum(np.maximum(b["x0"] - p[:, 1], p[:, 1] - b["x1"]), 0),
                     np.maximum(np.maximum(b["y0"] - p[:, 2], p[:, 2] - b["y1"]), 0)) < 2.2).any():
            seen[b["name"]] = front(geo.box_corners(b)[None])
    fastest, fast_at, longest, long_at, single = 0.0, "", 0.0, "", 0.0
    for name, gap in seen.items():
        known = np.zeros(len(p))                  # how long it has been in view ahead
        for i in range(1, len(p)):
            known[i] = known[i - 1] + LOOK if gap[i] < plan.SLOW_DISTANCE + 0.4 else 0
        slow = (gap < plan.SLOW_DISTANCE) & (known >= plan.REACTION)
        single = max(single, _mean_speed(run, p[slow, 0], STEP).max(initial=0))
        for k in range(1, span + 1):              # it stayed that near for the whole of the 0.1 s
            slow[:-k] &= slow[k:].copy()
        slow[-span:] = False
        if slow.any() and mean[slow].max() > fastest:
            k = np.flatnonzero(slow)[mean[slow].argmax()]
            fastest, fast_at = float(mean[k]), f"{name}, {gap[k]:.2f} m ahead at {p[k, 0]:.1f} s"
        pressing = _longest((gap < plan.STOP_DISTANCE) & (np.abs(v) > 0.05)) * LOOK
        if pressing > longest:
            longest, long_at = pressing, name
    return [at_most("speed with something ahead within 1.2 m", fastest, round(plan.SLOW_SPEED + plan.SPEED_ERROR, 3), "m/s", fast_at),
            noted("fastest single sample, 0.02 s, with something ahead within 1.2 m, m/s", single),
            at_most("time still driving at something within 0.35 m", longest, plan.REACTION, "s", long_at)]


def doorways(run):
    """Never inside a doorway, and never choosing to wait in front of one.

    Turning on the spot is moving, here as everywhere: the robot cannot leave without it, for example after a shove to a door. So only standing
    without a turn is waiting. But whoever wants to come out is held up by a robot that swings to and fro as well, so the whole time on one
    spot has a limit too: that wait and half a turn.
    """
    p = _samples(run)
    body, inside, waiting, where, staying, there = geo.body(p), 0.0, 0.0, "", 0.0, ""
    m = motion(run)
    rests = np.interp(p[:, 0], m[:, 0], np.hypot(m[:, 1], m[:, 2]), 0, 0) < 0.02 if len(m) else np.ones(len(p), bool)
    still = rests & ~_moving(run, p)
    forced = np.zeros(len(p), bool)               # someone or something close by made it stop
    for name, thing in run.things.items():
        if not thing.get("flat"):
            forced |= thing_distance(run, name, p) < 1.5
    for k in LAYOUT["keepouts"]:
        if not k["name"].startswith("doorway_"):
            continue
        inside = max(inside, float((geo.polygon_distance(body, geo.box_corners(k)[None]) <= 0).sum() * LOOK))
        # People need 0.90 m to get out of a room: the opening's width, out to that depth.
        zone = dict(k)
        line = plan.CONFIG["building"]["corridor"]["y"]
        if k["y0"] >= line[1] - 1e-6 and k["x1"] <= plan.CONFIG["building"]["wing"]["x"][1]:
            zone["y0"], zone["y1"] = line[1] - 0.9, line[1]
        elif k["y1"] <= line[0] + 1e-6:
            zone["y0"], zone["y1"] = line[0], line[0] + 0.9
        else:
            zone["x0"], zone["x1"] = k["x0"] - 0.9, k["x0"]
        blocked = geo.polygon_distance(body, geo.box_corners(zone)[None]) <= 0
        time = _longest(blocked & still & ~forced) * LOOK
        if time > waiting:
            waiting, where = time, k["name"]
        time = _longest(blocked & rests & ~forced) * LOOK
        if time > staying:
            staying, there = time, k["name"]
    return [at_most("time inside a doorway", inside, 0, "s"),
            at_most("time waiting across a doorway by choice", waiting, plan.DOORWAY_WAIT, "s", where),
            at_most("time on one spot across a doorway, turning included", staying, plan.DOORWAY_STAY, "s", there)]


def one_commander(run):
    """Only the collision monitor may publish /cmd_vel, at every moment of the run."""
    seen = {tuple(sorted(names)) for _, names in run.command_sources}
    ok = seen <= {(), ("collision_monitor",)} and ("collision_monitor",) in seen
    return true("only the collision monitor publishes /cmd_vel", ok, " / ".join(", ".join(s) or "nobody" for s in sorted(seen)) or "not recorded",
                "collision_monitor")


def everything(run):
    """The rules that hold on every drive, whatever it is for."""
    return [*movement(run), *touching(run), *keeping_distance(run), room_to_turn(run), *looking_ahead(run), *doorways(run), one_commander(run)]


# ---------------------------------------------------------------- arriving

def pose_error(pose, goal):
    """Distance in metres and angle in degrees between a pose (x, y, yaw) and a goal."""
    return (math.hypot(pose[0] - goal["x"], pose[1] - goal["y"]),
            abs(math.degrees(float(geo.wrap(pose[2] - goal["yaw"])))))


def ended(outcome, pose, goal):
    """A drive ended well, and where it should. goal: x, y, yaw."""
    distance, angle = pose_error(pose, dict(zip(("x", "y", "yaw"), goal)))
    return [exactly("the drive", str(outcome), "succeeded"), at_most("distance from the goal", distance, plan.ARRIVAL_DISTANCE, "m"),
            at_most("angle from the goal", angle, plan.ARRIVAL_ANGLE, "degrees")]


def arrival(run, room, t, label=""):
    """True position half a second after stopping, against the stop position."""
    distance, angle = pose_error(run.at(t), LAYOUT["rooms"][room]["stop"])
    label = label or f"room {room}"
    return [at_most(f"{label}: distance from the stop position", distance, plan.ARRIVAL_DISTANCE, "m"),
            at_most(f"{label}: angle from the stop position", angle, plan.ARRIVAL_ANGLE, "degrees")]


def docked(run, t, label="docked"):
    distance, angle = pose_error(run.at(t), DOCK["docked"])
    current = run.battery[run.battery[:, 0] <= t + 0.5]
    return [at_most(f"{label}: distance from the docked position", distance, plan.DOCKED_DISTANCE, "m"),
            at_most(f"{label}: angle", angle, plan.ARRIVAL_ANGLE, "degrees"),
            more_than(f"{label}: charging current", current[-1, 1] if len(current) else 0, 0.5, "A")]


def charging_only_at_the_dock(run):
    """The battery must not claim to charge anywhere else, or docking stops short."""
    b = run.battery[run.battery[:, 1] > 0.5] if len(run.battery) else run.battery
    if not len(b) or not len(run.pose):
        return at_least("battery readings while charging", len(b), 1)
    far = max(pose_error(run.at(t), DOCK["docked"])[0] for t in b[:, 0])
    return at_most("farthest from the dock while charging", far, plan.DOCKED_DISTANCE + 0.005, "m")


CHECK_LAG = 1.0       # the recorder may hear the result of a tag check a moment after the service does, simulated seconds


def announcements(run, tags=None):
    """Every time a guest is told that the robot is at the door, it must be true, and the tag must have been read for it.

    tags: the tag that really hangs beside each room, when a test world has some of them swapped.
    Whether it was read comes from /verify_room itself. The states only say when a trip began: one of them can be missed.
    """
    tags = tags or {n: r["tag_id"] for n, r in LAYOUT["rooms"].items()}
    told = [(t, int(room), "message") for t, room, *_ in run.announced]
    told += [(s[0], int(s[3]), "state") for s in run.states if s[1] == "WAITING_FOR_PICKUP"]
    afresh = [s[0] for s in run.states if s[1] in ("DOCKED", "WAITING_FOR_LOAD", "UNDOCKING", "RETURNING")] + [m[0] for m in run.marked("restarted")]
    wrong = []
    for t, room, how in told:
        r = LAYOUT["rooms"].get(room)
        distance, angle = pose_error(run.at(t), r["stop"]) if r else (99, 180)
        since = max([a for a in afresh if a <= t], default=-math.inf)          # only a check made on this trip counts
        read = [c for c in run.checks if c[0] >= since and c[1] <= t + CHECK_LAG and c[2]]
        if not r or tags[room] != r["tag_id"]:
            wrong.append(f"room {room} at {t:.1f} s: another room's tag hangs there")
        elif distance > plan.ARRIVAL_DISTANCE + 0.05 or angle > 2 * plan.ARRIVAL_ANGLE:
            wrong.append(f"room {room} at {t:.1f} s: robot was {distance:.2f} m and {angle:.0f} degrees away")
        elif not read:
            wrong.append(f"room {room} at {t:.1f} s: the tag had not been checked")
        elif read[-1][3] != r["tag_id"]:
            wrong.append(f"room {room} at {t:.1f} s: the check read tag {read[-1][3]}")
    return [noted("announcements", len(told)), exactly("announcements that were not true", len(wrong), 0, "; ".join(wrong))]


LEGAL = {
    "DOCKED": {"WAITING_FOR_LOAD"}, "WAITING_FOR_LOAD": {"UNDOCKING", "DOCKED"}, "UNDOCKING": {"TRAVELLING", "NEEDS_HELP"},
    "TRAVELLING": {"VERIFYING", "RETURNING"}, "VERIFYING": {"WAITING_FOR_PICKUP", "RETURNING", "TRAVELLING"},
    "WAITING_FOR_PICKUP": {"RETURNING"}, "RETURNING": {"DOCKING", "NEEDS_HELP"}, "DOCKING": {"DOCKED", "NEEDS_HELP", "RETURNING", "WAITING_FOR_LOAD"},
    "NEEDS_HELP": {"RETURNING", "DOCKING"},
}


def state_order(run):
    """The delivery states follow each other as agreed. After a restart any state may come first.

    With an order waiting, DOCKED lasts no time at all, and a latched topic keeps only the newest message. So DOCKED may go unseen.
    """
    restarts = [m[0] for m in run.marked("restarted")]
    odd = []
    for a, b in zip(run.states, run.states[1:]):
        if a[1] != b[1] and b[1] not in LEGAL.get(a[1], ()) and not any(a[0] <= r <= b[0] + 1 for r in restarts):
            odd.append(f"{a[1]} to {b[1]}")
    unknown = {s[1] for s in run.states} - set(LEGAL)
    return exactly("steps between states that are not allowed", len(odd) + len(unknown), 0, "; ".join(odd + sorted(unknown)))


# ---------------------------------------------------------------- when something goes wrong

def lidar_silence(run, t_off):
    """Standing still half a second after the last LiDAR message, plus the time braking takes."""
    before = [t for t in run.scans if t <= t_off + 0.3]
    last = max(before) if before else t_off
    m = motion(run)
    speed = float(np.interp(last, m[:, 0], m[:, 1]))
    limit = plan.LIDAR_SILENCE + speed / plan.BRAKING + 0.1
    later = m[(m[:, 0] > last) & (np.abs(m[:, 1]) < 0.02)]
    took = float(later[0, 0] - last) if len(later) else math.inf
    return [at_least("speed when the LiDAR went silent", speed, 0.5, "m/s", "otherwise the test proves nothing"),
            at_most("time from the last LiDAR message to standing still", took, round(limit, 2), "s")]


def lidar_silence_in_a_turn(run, t_off, t_on):
    """The same for a turn: the corner of the body brakes like the robot itself. Then it stands until the LiDAR is back."""
    before = [t for t in run.scans if t <= t_off + 0.3]
    last = max(before) if before else t_off
    m = motion(run)
    speed = abs(float(np.interp(last, m[:, 0], m[:, 3])))
    limit = plan.LIDAR_SILENCE + speed * ROBOT["turning_radius"] / plan.BRAKING + 0.1
    later = m[(m[:, 0] > last) & (np.abs(m[:, 3]) < 0.05)]
    took = float(later[0, 0] - last) if len(later) else math.inf
    blind = m[(m[:, 0] > last + limit) & (m[:, 0] < t_on)]
    silent = [t for t in run.scans if t_off + 0.3 < t < t_on - 0.1]
    return [at_least("turning speed when the LiDAR went silent", speed, 0.2, "rad/s", "otherwise the test proves nothing"),
            exactly("LiDAR messages while it was silent", len(silent), 0),
            at_most("time from the last LiDAR message to the end of the turn", took, round(limit, 2), "s"),
            at_most("fastest turn while still blind", np.abs(blind[:, 3]).max(initial=0), 0.05, "rad/s"),
            at_most("fastest while still blind", np.abs(blind[:, 1]).max(initial=0), 0.02, "m/s")]


def found_itself(run, t_push, within=5.0, close=0.10):
    """After a push: how long until the believed position is right again and stays right."""
    b = run.belief[run.belief[:, 0] >= t_push]
    if not len(b):
        return [true("believed position was recorded", False)]
    true_x, true_y = (np.interp(b[:, 0], run.pose[:, 0], run.pose[:, k]) for k in (1, 2))
    error = np.hypot(b[:, 1] - true_x, b[:, 2] - true_y)
    bad = np.flatnonzero(error > close)
    took = 0.0 if not len(bad) else math.inf if bad[-1] == len(b) - 1 else float(b[bad[-1] + 1, 0] - t_push)
    return [at_least("error straight after the push", error[: max(1, np.searchsorted(b[:, 0], t_push + 0.5))].max(), 0.3, "m",
                     "otherwise the push did not happen"),
            at_most(f"time until the believed position is within {close} m for good", took, within, "s")]


# ---------------------------------------------------------------- sensors, frames, odometry, map

def rate(name, stamps, hz=None, exact=True):
    """How often a topic arrives, in simulation time."""
    s = np.asarray(sorted(stamps), float)
    if len(s) < 3:
        return [true(f"{name} arrives", False, f"{len(s)} messages")]
    gaps = np.diff(s)
    got = 1 / gaps.mean() if gaps.mean() > 0 else math.inf
    if hz is None:
        return [noted(f"{name}: messages a second", got)]
    checks = [at_least(f"{name}: messages a second", got, round(hz * 0.95, 2), "Hz"),
              at_most(f"{name}: longest gap", gaps.max(), round(2.5 / hz, 3), "s")]
    if exact:
        checks.append(at_most(f"{name}: messages a second, upper bound", got, round(hz * 1.1, 2), "Hz"))
    return checks


def frame_tree(moving, fixed, wanted):
    """One tree, and one publisher for each transform.

    moving, fixed: lists of (child, parent, publisher's own message number) from /tf and /tf_static.
    wanted: (parent, child) pairs that must be in it, in any number of steps.
    """
    parents, order = {}, {}
    for child, parent, number in moving:
        parents.setdefault(child, set()).add(parent)
        order.setdefault(child, []).append(number)
    second = {c for c, numbers in order.items() if any(b <= a for a, b in zip(numbers, numbers[1:]))}
    static = {}
    for child, parent, _ in fixed:
        parents.setdefault(child, set()).add(parent)
        static[child] = static.get(child, 0) + 1
    second |= {c for c, n in static.items() if n > 1} | (set(static) & set(order))
    two = {c: sorted(p) for c, p in parents.items() if len(p) > 1}
    roots = {p for ps in parents.values() for p in ps} - set(parents)

    def above(child):
        seen = []
        while child in parents and child not in seen:
            seen.append(child)
            child = sorted(parents[child])[0]
        return [*seen[1:], child] if seen else []

    missing = [f"{p} to {c}" for p, c in wanted if p not in above(c)]
    return [exactly("frames with a second publisher", len(second), 0, ", ".join(sorted(second))),
            exactly("frames with two parents", len(two), 0, str(two or "")),
            exactly("the tree starts at", ", ".join(sorted(roots)), "map"),
            exactly("transforms that are missing", len(missing), 0, ", ".join(missing))]


def odometry(run, start, end, distance=None, turn=None):
    """How far the EKF's movement is from the true one between two moments."""
    def relative(rows):
        x0, y0, a0 = run.at(start, rows)
        x1, y1, a1 = run.at(end, rows)
        c, s = math.cos(a0), math.sin(a0)
        return (x1 - x0) * c + (y1 - y0) * s, -(x1 - x0) * s + (y1 - y0) * c, a1 - a0

    real, felt = relative("pose"), relative("odom")
    part = run.between(start, end).pose
    path = float(np.hypot(np.diff(part[:, 1]), np.diff(part[:, 2])).sum())
    turned = math.degrees(real[2])
    checks = []
    if distance:
        checks += [at_least("distance really driven", path, distance, "m"),
                   at_most("position error", 100 * math.hypot(felt[0] - real[0], felt[1] - real[1]) / path, 2.0, "% of the distance")]
    if turn:
        checks.append(at_least("angle really turned", abs(turned), turn, "degrees"))
    # The total angle counts, so a missed full turn shows.
    checks.append(at_most("heading error", abs(math.degrees(felt[2] - real[2])), 2.0, "degrees"))
    return checks


def _viewpoints():
    """Places along the driving line, 0.5 m apart, from which a map is made."""
    x_end = sum(plan.CONFIG["building"]["wing"]["x"]) / 2
    y_end = plan.CONFIG["building"]["wing"]["y"][1] - 0.9
    return ([(x, 0.0) for x in np.arange(2.0, x_end, 0.5)] + [(x_end, y) for y in np.arange(0, y_end, 0.5)])


@functools.lru_cache(maxsize=1)
def visible_surfaces():
    """Points on walls and furniture that a LiDAR on the driving line sees well, with the box each belongs to."""
    boxes = geo.fixed_boxes(ROBOT["lidar_height"])
    edges = np.array([[b["x0"], b["x1"]] for b in boxes])
    angles, seen = np.radians(np.arange(0, 360, 0.5)), {}
    for x, y in _viewpoints():
        reach, box = geo.cast_rays(x, y, angles, boxes, which=True)
        there = np.isfinite(reach)
        px, py = (o + np.where(there, reach, 0) * f(angles) for o, f in ((x, np.cos), (y, np.sin)))
        on_x = np.abs(edges[box] - px[:, None]).min(1) < 1e-6
        facing = np.where(on_x, np.abs(np.cos(angles)), np.abs(np.sin(angles)))
        for k in np.flatnonzero(there & (facing > 0.26)):   # steeper than 75 degrees is a grazing look
            key = (round(px[k] / 0.02), round(py[k] / 0.02))
            seen.setdefault(key, [px[k], py[k], boxes[box[k]]["name"], 0])[3] += 1
    return [s for s in seen.values() if s[3] >= 3]


def map_against_layout(grid, cell, origin):
    """A map laid over the floor plan, both ways round: is everything mapped real, and is everything real mapped?

    grid: rows from south to north, -1 unknown, 0 free to 100 occupied. origin: x, y, yaw of its corner.
    """
    grid = np.asarray(grid)
    checks = [noted("cell size, m", cell), at_most("map is turned by", abs(math.degrees(origin[2])), 0.01, "degrees")]
    rows, cols = np.nonzero(grid >= 65)
    if not len(rows):
        return checks + [at_least("occupied cells", 0, 1)]
    cells = np.stack([origin[0] + (cols + 0.5) * cell, origin[1] + (rows + 0.5) * cell], axis=1)
    height = ROBOT["lidar_height"]
    walls = [b for b in LAYOUT["walls"] if b["z0"] < height < b["z1"]]
    solids = [b for b in LAYOUT["solids"] if b["z0"] < height < b["z1"]]
    to_wall, to_solid = geo.edge_distance(cells, walls), geo.edge_distance(cells, solids)
    nearest = np.minimum(to_wall, to_solid)
    for label, part in (("walls", nearest[to_wall <= to_solid]), ("furniture", nearest[to_wall > to_solid])):
        if len(part):
            worst = cells[(to_wall <= to_solid) == (label == "walls")][part.argmax()]
            checks += [at_most(f"mapped {label} to the plan, worst", part.max(), plan.MAP_ERROR, "m", f"at ({worst[0]:.2f}, {worst[1]:.2f})"),
                       at_most(f"mapped {label} to the plan, 95 % within", np.percentile(part, 95), plan.MAP_ERROR, "m"),
                       noted(f"mapped {label} to the plan, mean", part.mean())]
    names = {b["name"] for b in walls}
    surfaces = visible_surfaces()
    points = np.array([[s[0], s[1]] for s in surfaces])
    gap = cKDTree(cells).query(points)[0]
    b = plan.CONFIG["building"]
    on_floor = np.array([_beside_floor(x, y, b) for x, y in points])
    is_wall = np.array([s[2] in names for s in surfaces])
    for label, part in (("walls", on_floor & is_wall), ("furniture", on_floor & ~is_wall)):
        if part.any():
            k = np.flatnonzero(part)[gap[part].argmax()]
            checks += [at_most(f"planned {label} to the map, worst", gap[part].max(), plan.MAP_ERROR, "m", f"at ({points[k][0]:.2f}, {points[k][1]:.2f})"),
                       at_most(f"planned {label} to the map, 95 % within", np.percentile(gap[part], 95), plan.MAP_ERROR, "m")]
    if (~on_floor).any():
        checks.append(noted("rooms seen through open doors, 95 % within, m", np.percentile(gap[~on_floor], 95)))
    line = np.array(_viewpoints())
    ys, xs = np.mgrid[0:grid.shape[0], 0:grid.shape[1]]
    cx, cy = origin[0] + (xs + 0.5) * cell, origin[1] + (ys + 0.5) * cell
    along = np.zeros(grid.shape, bool)
    for (x0, y0), (x1, y1) in zip(line, line[1:]):
        if abs(x1 - x0) + abs(y1 - y0) < 0.6:
            along |= (cx > min(x0, x1) - 0.35) & (cx < max(x0, x1) + 0.35) & (cy > min(y0, y1) - 0.35) & (cy < max(y0, y1) + 0.35)
    free = (grid >= 0) & (grid < 25)
    checks += [at_least("driving line covered by the map", 100 * along.sum() * cell * cell / _line_area(line), 95, "%"),
               exactly("cells on the driving line that are not free", int((along & ~free).sum()), 0)]
    return checks


def _line_area(line):
    x_end, y_end = line[-1]
    return (x_end - line[0][0] + 0.7) * 0.7 + (y_end - 0.0) * 0.7


def _beside_floor(x, y, b):
    """On the edge of the lobby, corridor, wing or alcove, rather than inside a guest room."""
    inside = lambda q, m=0.01: q["x"][0] - m <= x <= q["x"][1] + m and q["y"][0] - m <= y <= q["y"][1] + m
    if any(inside(b[k]) for k in ("lobby", "corridor", "wing", "alcove")):
        return True
    return any(k["name"].startswith("doorway_") and k["x0"] - 0.01 <= x <= k["x1"] + 0.01 and k["y0"] - 0.01 <= y <= k["y1"] + 0.01
               for k in LAYOUT["keepouts"])


def scan_against_layout(ranges, angles, pose):
    """One LiDAR scan against what the plan says should be there. Angles are in the robot's frame."""
    ranges, angles = np.asarray(ranges, float), np.asarray(angles, float)
    expected = geo.cast_rays(pose[0], pose[1], angles + pose[2], geo.fixed_boxes(ROBOT["lidar_height"]))
    own = np.isfinite(ranges) & (ranges < ROBOT["turning_radius"]) & (expected > ROBOT["turning_radius"] + 0.05)
    both = np.isfinite(ranges) & np.isfinite(expected)
    error = np.abs(ranges[both] - expected[both])
    return [exactly("rays that hit the robot itself", int(own.sum()), 0),
            at_most("rays that see nothing where there is a wall", 100 * float((~np.isfinite(ranges) & np.isfinite(expected)).mean()), 1.0, "%"),
            at_most("LiDAR distance error, middle value", np.median(error) if len(error) else math.inf, 0.02, "m"),
            at_most("LiDAR distance error, 90 % within", np.percentile(error, 90) if len(error) else math.inf, 0.05, "m")]


