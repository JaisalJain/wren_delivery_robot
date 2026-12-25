"""Can the measurements tell a good run from a bad one? Each bad run below must trip the check that is meant for it.

Needs no simulator:  python3 -m pytest tests/test_measurements.py
"""
import copy
import json
import math

import numpy as np
import pytest
from support import geometry as geo
from support import invented as inv
from support import measure, plan
from support.plan import LAYOUT, ROOMS
from support.results import Report, true


def failed(checks):
    return {c.name for c in measure_list(checks) if not c.ok}


def measure_list(checks):
    return checks if isinstance(checks, list) else [checks]


def noticed(checks, words):
    return any(words in name for name in failed(checks))


@pytest.fixture(scope="module")
def good():
    return inv.trip(105)


@pytest.fixture
def run(good):
    return copy.deepcopy(good)


# ---------------------------------------------------------------- the good run passes

@pytest.mark.parametrize("room", ROOMS)
def test_a_good_trip_passes_everything(room):
    run = inv.trip(room)
    checks = [*measure.everything(run), *measure.announcements(run), measure.state_order(run),
              *measure.arrival(run, room, run.marked("arrived")[0][0]), *measure.docked(run, run.pose[-1, 0]),
              measure.charging_only_at_the_dock(run)]
    assert not failed(checks), [c for c in checks if not c.ok]


# ---------------------------------------------------------------- distances

def test_distances_agree_with_hand_worked_ones():
    half = plan.ROBOT["length"] / 2
    pose = np.array([[0, 0, 0, 0.0]])
    box = geo.rectangle(half + 0.5, 0, 0, 0.2, 0.2)
    assert geo.polygon_distance(geo.body(pose), box)[0] == pytest.approx(0.4)
    assert geo.ahead_of_polygon(pose, box)[0] == pytest.approx(0.4)
    assert geo.ahead_of_polygon(np.array([[0, 0, 0, math.pi]]), box)[0] == math.inf
    assert geo.ahead_of_polygon(np.array([[0, 0, 0, math.pi]]), box, backwards=True)[0] == pytest.approx(0.4)
    assert geo.circle_distance(geo.body(pose), [[half + 1.0, 0]], 0.25)[0] == pytest.approx(0.75)
    assert geo.circle_distance(geo.body(pose), [[0.05, 0]], 0.01)[0] == 0
    assert geo.polygon_distance(geo.body(pose), geo.rectangle(0.1, 0, 0.5, 2, 0.05))[0] == 0
    corner = geo.rectangle(half + 0.3, plan.ROBOT["width"] / 2 + 0.4, 0, 0.0001, 0.0001)
    assert geo.polygon_distance(geo.body(pose), corner)[0] == pytest.approx(0.5, abs=1e-3)
    assert geo.ahead_of_polygon(pose, corner)[0] == math.inf           # beside the way, not in it


def test_rays_agree_with_the_plan():
    reach = geo.cast_rays(5.0, 0.0, [math.pi, math.pi / 2, -math.pi / 2], geo.fixed_boxes(0.6))
    assert reach[0] == pytest.approx(5.0)
    walls = plan.CONFIG["building"]["lobby"]["y"]
    assert reach[2] == pytest.approx(-walls[0]) and 0 < reach[1] <= walls[1]


# ---------------------------------------------------------------- movement

def straight(**how):
    return inv.finish(inv.Drive(9.0, 0, 0).wait(1).straight(6.0, **how).wait(1))


@pytest.mark.parametrize("drive, name", [
    (lambda: straight(speed=0.70, careful=False), "top speed"),
    (lambda: straight(up=0.6), "speeding up"),
    (lambda: straight(down=1.4, careful=False), "braking"),
    (lambda: inv.finish(inv.Drive(9, 0, 0).wait(1).turn(3.0, speed=1.3, gain=3).wait(1)), "turning"),
])
def test_unruly_movement_is_noticed(drive, name):
    assert not failed(measure.movement(straight())), "the calm version must pass"
    assert noticed(measure.movement(drive()), name)


def test_fast_reversing_is_noticed(monkeypatch):
    monkeypatch.setattr(plan, "REVERSING", 0.30)
    run = inv.finish(inv.Drive(1.0, -1.2, math.pi).wait(1).straight(-1.0).wait(1))
    monkeypatch.undo()
    assert noticed(measure.movement(run), "reversing speed")


def test_fast_turning_at_a_tag_is_noticed():
    drive = inv.Drive(15.8, 0.1, 0).wait(1).turn(math.pi / 2, speed=0.9).wait(1)
    calm = inv.finish(drive, states=[[0, "TRAVELLING", "o", 103, ""]])
    facing = inv.finish(drive, states=[[0, "VERIFYING", "o", 103, ""]])
    assert not failed(measure.movement(calm))
    assert noticed(measure.movement(facing), "facing a tag")


def test_a_jump_counts_unless_the_test_made_it():
    run = straight()
    run.pose[200:, 2] += 0.5
    assert noticed(measure.movement(run), "top speed")
    run.marks = [[float(run.pose[200, 0]), "pushed", 0.5]]
    assert not failed(measure.movement(run))


# ---------------------------------------------------------------- touching, people, looking ahead

def test_a_reported_contact_is_noticed(run):
    run.contacts = [[40.0, "wren", "cabinet_north"]]
    assert noticed(measure.touching(run), "contacts reported")


def test_driving_through_furniture_is_noticed_without_any_contact_message():
    run = inv.finish(inv.Drive(9.0, 0.7, 0).straight(4.0, careful=False))
    checks = measure.touching(run)
    assert noticed(checks, "wall or furniture") and not noticed(checks, "contacts reported")


def passing(offset, stop=False):
    """A person walks past from the other side at a given sideways distance between centres."""
    drive = inv.Drive(9.0, -0.4, 0, things=()).wait(1)
    drive.straight(5.0, speed=0.29).wait(1)
    if stop:
        drive = inv.Drive(12.0, -0.4, 0).wait(18)
    end = drive.now[0]
    return inv.finish(drive, things={"guest": inv.walker([[0, 17.0, -0.4 + offset, 0], [end, 17.0 - 0.8 * end, -0.4 + offset, 0]])})


def test_passing_too_close_to_a_person_is_noticed():
    clear = 0.25 + plan.ROBOT["width"] / 2 + plan.PERSON_DISTANCE
    assert not failed(measure.keeping_distance(passing(clear + 0.05)))
    assert noticed(measure.keeping_distance(passing(clear - 0.05)), "closest to guest")
    assert not failed(measure.keeping_distance(passing(clear - 0.05, stop=True))), "standing still, it is the person who came close"


def test_a_person_who_walks_into_a_standing_robot_is_noted_but_not_held_against_it():
    run = passing(0.2, stop=True)
    assert not failed(measure.touching(run)) and not failed(measure.keeping_distance(run))
    assert any("while standing" in c.name and c.measured <= 0 and "walked into" in c.note for c in measure.keeping_distance(run))


@pytest.mark.parametrize("free, said", [(1.15, "least"), (1.25, None), (1.95, None), (2.05, "most")])
def test_waiting_too_near_or_too_far_from_someone_at_the_panel_is_noticed(free, said):
    drive = inv.Drive(12.0, 0.0, 0.0).straight(2.0, careful=False)
    stopped, x = drive.now[0], drive.now[1]
    end = drive.wait(20).now[0]
    guest = inv.walker([[0, x + plan.ROBOT["length"] / 2 + free, 0, 0]])
    guest["track"][0][1] += guest["radius"]
    run = inv.finish(drive, things={"guest": guest})
    found = failed(measure.waiting_for(run, "guest", stopped, end))
    assert found == ({f"{said} free space to guest while waiting for them"} if said else set())
    creeping = inv.finish(inv.Drive(*drive.now[1:], t=end).straight(1.0, speed=0.2, careful=False), things={"guest": guest})
    assert noticed(measure.waiting_for(creeping, "guest", end, creeping.pose[-1, 0]), "least"), "driving nearer while waiting"
    assert len(failed(measure.waiting_for(run, "guest", end + 10, end + 20))) == 2, "nothing recorded proves nothing"


def test_stopping_too_late_in_front_of_a_person_is_noticed():
    """It stands when they touch, but it was still driving half a second before."""
    drive = inv.Drive(9.0, -0.4, 0).straight(3.0, speed=0.29)
    stopped, x = drive.now[0], drive.now[1] + plan.ROBOT["length"] / 2 + 0.25
    drive.wait(8)
    late = inv.finish(drive, things={"guest": inv.walker([[0, x + 0.8 * (stopped + 0.5), -0.4, 0], [stopped + 0.5, x, -0.4, 0], [stopped + 3, x - 0.3, -0.4, 0]])})
    assert noticed(measure.touching(late), "just stopped")


def approach(speed, stop_short, react=0.0):
    """Drives at a suitcase and stops a given distance from it."""
    case = inv.thing("suitcase", 14.0, 0.0, [0.4, 0.4, 0.55])
    front = 14.0 - 0.2 - plan.ROBOT["length"] / 2
    drive = inv.Drive(9.0, 0, 0, things=[(14.0, 0, 0, 0.4, 0.4)] if speed is None else ()).wait(1)
    drive.straight(front - stop_short - 9.0, **({} if speed is None else dict(speed=speed, careful=False))).wait(2)
    return inv.finish(drive, things={"suitcase": case})


def test_not_slowing_down_is_noticed():
    assert not failed(measure.looking_ahead(approach(None, 0.45)))
    assert noticed(measure.looking_ahead(approach(0.6, 0.45)), "within 1.2 m")


def test_driving_on_at_something_close_is_noticed():
    assert not failed(measure.looking_ahead(approach(None, 0.33)))
    assert noticed(measure.looking_ahead(approach(None, 0.05)), "within 0.35 m")


def test_something_that_appears_gets_a_moment_to_react():
    run = approach(0.6, 0.5)
    near = run.pose[np.searchsorted(run.pose[:, 1], 12.3), 0]
    run.things["suitcase"]["track"][0][0] = float(run.pose[-1, 0] - 2.3)
    assert run.things["suitcase"]["track"][0][0] > near
    assert not failed(measure.looking_ahead(run))


def test_waiting_across_a_doorway_is_noticed():
    door = LAYOUT["rooms"][105]["door"]
    parked = inv.finish(inv.Drive(door["x"], 0.6, 0).wait(6))
    assert noticed(measure.doorways(parked), "across a doorway")
    parked.things = {"trolley": inv.thing("trolley", door["x"] + 1.0, 0.6, [0.6, 0.6, 1])}
    assert not failed(measure.doorways(parked)), "something in the way made it stop"
    stop = LAYOUT["rooms"][105]["stop"]
    assert not failed(measure.doorways(inv.finish(inv.Drive(stop["x"], stop["y"], stop["yaw"]).wait(6))))


def test_entering_a_room_is_noticed():
    door = LAYOUT["rooms"][101]["door"]
    run = inv.finish(inv.Drive(door["x"], 0.5, math.pi / 2).straight(0.8, careful=False))
    assert noticed(measure.doorways(run), "inside a doorway")


@pytest.mark.parametrize("sources", [[["collision_monitor", "docking_server"]], [["docking_server"]], [[]],
                                     [["collision_monitor"], ["collision_monitor", "collision_monitor"]]])
def test_another_source_of_commands_is_noticed(run, sources):
    assert measure.one_commander(run).ok
    run.command_sources = [[float(i), s] for i, s in enumerate(sources)]
    assert not measure.one_commander(run).ok


# ---------------------------------------------------------------- arriving and telling people

@pytest.mark.parametrize("dx, turn, part", [(0.07, 0, "distance"), (0, 4, "angle"), (0.03, 2, None)])
def test_a_poor_arrival_is_noticed(dx, turn, part):
    s = LAYOUT["rooms"][103]["stop"]
    run = inv.finish(inv.Drive(s["x"] + dx, s["y"], s["yaw"] + math.radians(turn)).wait(2))
    checks = measure.arrival(run, 103, 1.0)
    assert noticed(checks, part) if part else not failed(checks)


def test_poor_docking_is_noticed(run):
    end = run.pose[-1, 0]
    assert not failed(measure.docked(run, end))
    run.pose[-200:, 1] += 0.03
    assert noticed(measure.docked(run, end), "distance from the docked")
    run.battery[:, 1] = -0.5
    assert noticed(measure.docked(run, end), "charging")


def test_charging_away_from_the_dock_is_noticed(run):
    run.battery[len(run.battery) // 2, 1] = 1.0
    assert not measure.charging_only_at_the_dock(run).ok


def test_false_announcements_are_noticed(run):
    assert not failed(measure.announcements(run))
    swapped = {n: r["tag_id"] for n, r in LAYOUT["rooms"].items()}
    swapped[103], swapped[105] = swapped[105], swapped[103]
    assert noticed(measure.announcements(run, swapped), "not true"), "another room's tag"
    wrong_room = copy.deepcopy(run)
    wrong_room.announced[0][1] = 103
    assert noticed(measure.announcements(wrong_room), "not true"), "told the wrong room"
    early = copy.deepcopy(run)
    early.announced[0][0] -= 12
    assert noticed(measure.announcements(early), "not true"), "told on the way"
    for checks, why in (([], "told without a check"), ([[*run.checks[0][:2], False, -1]], "told although the tag was not read"),
                        ([[*run.checks[0][:3], 103]], "told although another tag was read"), ([[0.5, 1.5, True, run.checks[0][3]]], "the check belongs to an earlier trip")):
        unread = copy.deepcopy(run)
        unread.checks = checks
        assert noticed(measure.announcements(unread), "not true"), why
    again = copy.deepcopy(run)
    again.marks.append([run.checks[0][1] + 0.05, "restarted", None])
    assert noticed(measure.announcements(again), "not true"), "told after a restart without a new check"


def test_a_state_that_was_missed_is_not_a_false_announcement(run):
    """A listener that joins late may not hear every state. The robot's own record of the check decides."""
    run.states = [s for s in run.states if s[1] != "VERIFYING"]
    assert not failed(measure.announcements(run))


def test_an_impossible_step_is_noticed(run):
    assert measure.state_order(run).ok
    run.states = [s for s in run.states if s[1] != "VERIFYING"]
    assert not measure.state_order(run).ok
    run.states[1][1] = "ASLEEP"
    assert "ASLEEP" in measure.state_order(run).note


# ---------------------------------------------------------------- faults

def test_driving_blind_is_noticed():
    good = inv.finish(inv.Drive(9, 0, 0).straight(3.0, down=1.0, careful=False).wait(3))
    stop = float(good.pose[-1, 0]) - 3
    good.scans = [t for t in good.scans if t < stop - 1.0]
    checks = measure.lidar_silence(good, stop - 1.0)
    assert not failed(checks), checks
    good.scans = [t for t in good.scans if t < stop - 2.5]
    assert noticed(measure.lidar_silence(good, stop - 2.5), "standing still")


def test_staying_lost_is_noticed():
    def pushed(lost_for):
        run = straight()
        at = float(run.pose[250, 0])
        run.pose[250:, 2] += 0.5
        run.belief[(run.belief[:, 0] >= at + lost_for), 2] += 0.5
        return run, at
    assert not failed(measure.found_itself(*pushed(3.0)))
    assert noticed(measure.found_itself(*pushed(6.5)), "for good")
    run, at = pushed(0)
    run.pose[250:, 2] -= 0.5
    run.belief[run.belief[:, 0] >= at, 2] -= 0.5
    assert noticed(measure.found_itself(run, at), "straight after the push"), "a push that did nothing proves nothing"


def test_a_long_stop_is_measured():
    run = inv.finish(inv.Drive(9, 0, 0).straight(1).wait(4).straight(1))
    assert measure.longest_stop(run) == pytest.approx(4.0, abs=0.6)
    assert measure.longest_stop(straight(), 2, 8) == 0


# ---------------------------------------------------------------- sensors, frames, odometry, map

def test_wrong_rates_are_noticed():
    assert not failed(measure.rate("/scan", np.arange(0, 10, 0.1), 10))
    assert noticed(measure.rate("/scan", np.arange(0, 10, 0.12), 10), "messages a second")
    assert noticed(measure.rate("/scan", np.arange(0, 10, 0.05), 10), "upper bound")
    holes = [t for t in np.arange(0, 60, 0.1) if not 5 < t < 5.4]
    assert noticed(measure.rate("/scan", holes, 10), "longest gap")
    assert noticed(measure.rate("/scan", [], 10), "arrives")


def frames(**change):
    moving = [("odom", "map", n) for n in range(20)] + [("base_footprint", "odom", n) for n in range(50)]
    fixed = [("base_link", "base_footprint", 1), ("lidar_link", "base_link", 1)]
    wanted = [("map", "odom"), ("odom", "base_footprint"), ("base_link", "lidar_link")]
    return measure.frame_tree(moving + change.get("moving", []), fixed + change.get("fixed", []), wanted + change.get("wanted", []))


def test_a_broken_frame_tree_is_noticed():
    assert not failed(frames())
    assert noticed(frames(moving=[("base_footprint", "odom", 7)]), "second publisher")
    assert noticed(frames(fixed=[("lidar_link", "base_link", 1)]), "second publisher")
    assert noticed(frames(fixed=[("base_footprint", "odom", 1)]), "second publisher")
    assert noticed(frames(moving=[("base_footprint", "map", 99)]), "two parents")
    assert noticed(frames(fixed=[("camera_link", "somewhere", 1)]), "starts at")
    assert noticed(frames(wanted=[("base_link", "imu_link")]), "missing")


def test_bad_odometry_is_noticed():
    def drive(stretch=1.0, slip=0.0):
        run = inv.finish(inv.Drive(9, 0, 0).wait(1).straight(10.2, careful=False).wait(1))
        run.odom[:, 1] = 9 + (run.odom[:, 1] - 9) * stretch
        run.odom[:, 3] += np.linspace(0, math.radians(slip), len(run.odom))
        return measure.odometry(run, 0.5, run.pose[-1, 0] - 0.5, distance=10.0)
    assert not failed(drive())
    assert noticed(drive(stretch=1.03), "position error")
    assert noticed(drive(slip=3), "heading error")


def test_a_missed_turn_is_noticed():
    drive = inv.Drive(9, 0, 0).wait(1)
    for k in range(1, 5):
        drive.turn(k * math.pi / 2)
    run = inv.finish(drive.wait(1))
    end = run.pose[-1, 0] - 0.2
    assert not failed(measure.odometry(run, 0.5, end, turn=355))
    run.odom[:, 3] = 0
    assert noticed(measure.odometry(run, 0.5, end, turn=355), "heading error")


@pytest.fixture(scope="module")
def perfect_map():
    return inv.paint_map()


def test_a_good_map_passes(perfect_map):
    checks = measure.map_against_layout(*perfect_map)
    assert not failed(checks), [c for c in checks if not c.ok]


@pytest.mark.parametrize("spoil, words", [
    (dict(shift=(0.08, 0)), "worst"), (dict(turn=math.radians(0.6)), "worst"), (dict(wall_missing="cabinet_wing"), "planned furniture"),
    (dict(extra=(15.0, 0.6)), "mapped"), (dict(extra=(15.0, 0.1)), "driving line")])
def test_a_bad_map_is_noticed(spoil, words):
    assert noticed(measure.map_against_layout(*inv.paint_map(**spoil)), words)


def test_a_bad_scan_is_noticed():
    pose = (9.6, 0.0, 0.3)
    angles = np.linspace(-math.pi, math.pi, 720, endpoint=False)
    ranges = geo.cast_rays(pose[0], pose[1], angles + pose[2], geo.fixed_boxes(plan.ROBOT["lidar_height"]))
    assert not failed(measure.scan_against_layout(ranges, angles, pose))
    own = ranges.copy()
    own[100:110] = 0.15
    assert noticed(measure.scan_against_layout(own, angles, pose), "robot itself")
    blind = ranges.copy()
    blind[:40] = np.inf
    assert noticed(measure.scan_against_layout(blind, angles, pose), "see nothing")
    assert noticed(measure.scan_against_layout(ranges + 0.08, angles, pose), "middle value")
    assert noticed(measure.scan_against_layout(ranges, angles + 0.1, pose), "90 %")


def test_a_recording_survives_being_saved(run, tmp_path):
    from support.recording import Run
    back = Run.read(run.save(tmp_path / "run.json.gz"))
    assert np.allclose(back.pose, run.pose, atol=1e-4) and back.states == run.states and back.cargo == run.cargo
    assert not failed(measure.everything(back))


def test_a_test_that_is_cut_off_has_not_passed(tmp_path):
    r = Report("cut_off", tmp_path)
    r.add(true("first check", True))
    assert not json.loads(r.write().read_text())["passed"]
    r.finish()
    assert json.loads((tmp_path / "cut_off.json").read_text())["passed"]


def test_a_test_that_measured_nothing_has_not_passed(tmp_path):
    with pytest.raises(AssertionError, match="nothing was measured"):
        Report("nothing", tmp_path).finish()
    assert not json.loads((tmp_path / "nothing.json").read_text())["passed"]
