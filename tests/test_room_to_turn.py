"""Somebody or something stands beside the robot when it wants to turn. Turning on the spot is moving: 0.30 m from body to body, always.

    tools/simrun --time 1800 turning -- .venv/bin/python -m pytest tests/test_room_to_turn.py --world plain

Everybody here walks away on foot. The one who leaves is there before the one who stood is taken out, so nobody is missing for a moment.
"""
import math

import numpy as np
import pytest
from support import geometry as geo
from support import measure, plan
from support.plan import DOCK, LAYOUT
from support.results import at_least, at_most, exactly, noted, true
from support.scene import SIZES, Scene, ahead

pytestmark = pytest.mark.simulator
STOP = LAYOUT["rooms"][103]["stop"]
DOOR = STOP["x"], STOP["y"], STOP["yaw"]
STAGING = DOCK["staging"]["x"], DOCK["staging"]["y"], DOCK["staging"]["yaw"]
RADIUS = 0.25                  # of a person


@pytest.fixture
def scene(simulation):
    s = Scene(simulation.recorder)
    s.clear()
    if simulation.is_docked:
        assert simulation.undock().ok, "could not leave the dock"
    yield s
    s.clear()


def be_at(simulation, *goal):
    """The robot has driven there itself, and rests. How it got there is forgotten."""
    r = simulation.recorder
    distance, angle = measure.pose_error(r.pose, dict(zip(("x", "y", "yaw"), goal)))
    if distance > plan.ARRIVAL_DISTANCE or angle > plan.ARRIVAL_ANGLE:
        out = simulation.go(*goal)()
        assert out.ok, f"could not get to the start: {out}"
    r.wait(1)
    r.clear()
    return r.pose


def stands(scene, x, y):
    """Somebody takes the last step to that place and stays."""
    scene.walk("guest", [(x - 0.01, y), (x, y)], 0.5)


def walks_off(scene, *path):
    scene.walk("guest_leaving", path, 0.8)
    scene.remove("guest")
    return scene.recorder.now


def arrives(simulation, wait, goal, within=240):
    out = wait(within)
    simulation.recorder.wait(1)
    return measure.ended(out, simulation.recorder.pose, goal)


def gap_at_the_start(run, name, wanted):
    gap = measure.thing_distance(run, name)
    first = gap[np.isfinite(gap)][5]
    return [at_least(f"free space to {name} at the start", first, wanted - 0.03, "m"), at_most(f"free space to {name} at the start, at the most", first, wanted + 0.03, "m")]


def turns_again(run, left, by=0.5):
    free = measure.free_again(run, left)
    return [noted("time they took to step clear, s", free - left), at_most("goes on once they are clear", measure.time_to_go_on(run, free, by), plan.TURNS_AGAIN, "s")]


def finish(simulation, report, keep, *more):
    run = simulation.recorder.run()
    keep(run)
    for part in more:
        report.add(part(run) if callable(part) else part)
    report.add(measure.everything(run))
    report.finish()


# ---------------------------------------------------------------- finding its position

@pytest.mark.parametrize("leaves", [False, True], ids=["who stays", "who leaves"])
def test_finding_itself_behind_a_guest(simulation, scene, report, keep, leaves):
    """The guest has stepped between the robot and the tag, 0.15 m in front of it, which is why the tag could not be read."""
    r = simulation.recorder
    x, y = ahead(be_at(simulation, *DOOR), 0.15 + RADIUS)
    stands(scene, x, y)
    r.wait(1)
    wait, left = simulation.relocalise(), None
    if leaves:
        r.wait(6)
        left = walks_off(scene, (x, y), (x + 1.1, y - 0.08), (x + 3.7, 0.0))
    answer = wait()
    r.wait(1)
    finish(simulation, report, keep, lambda run: gap_at_the_start(run, "guest", 0.15), lambda run: measure.found_out(run, answer, yes=leaves),
           (lambda run: turns_again(run, left)) if leaves else [], at_most("believed position is off by", math.dist(r.belief[:2], r.pose[:2]), 0.10, "m"))


def test_the_lidar_goes_silent_while_it_turns(simulation, scene, report, keep):
    """It stands still, says that it did not find its position, and does its work again when the LiDAR is back."""
    r = simulation.recorder
    start = be_at(simulation, *DOOR)
    wait = simulation.relocalise()
    r.until(lambda: abs(math.remainder(r.pose[2] - start[2], math.tau)) > 1.2, 30, "the robot to turn")
    off = scene.lidar(False)
    first = wait()
    on = r.now
    scene.lidar(True)
    r.wait(2)
    second = simulation.relocalise()()
    r.wait(1)
    finish(simulation, report, keep, lambda run: measure.lidar_silence_in_a_turn(run, off, on), exactly("the first answer", first.success, False, first.message),
           at_most("time until the first answer", first.answered - first.asked, plan.FINDS_ITSELF, "s"), true("says why", len(first.message.split()) >= 3, first.message),
           lambda run: measure.found_out(run, second, yes=True, label="asked again"))


# ---------------------------------------------------------------- leaving a door

def test_leaving_a_door_beside_someone_who_stays(simulation, scene, report, keep):
    """Too near to turn where it stands, but there is room behind it."""
    r = simulation.recorder
    x, y, _ = be_at(simulation, *DOOR)
    stands(scene, x + 0.86, y)
    r.wait(1.5)
    began = r.now
    result = arrives(simulation, simulation.go(*STAGING), STAGING)
    finish(simulation, report, keep, lambda run: gap_at_the_start(run, "guest", 0.86 - RADIUS - geo.HALF_WIDTH), result, noted("time until it is home, s", r.now - began))


def test_leaving_a_door_beside_someone_who_leaves(simulation, scene, report, keep):
    """So near that it may not move at all."""
    r = simulation.recorder
    x, y, _ = be_at(simulation, *DOOR)
    stands(scene, x + 0.60, y)
    r.wait(1.5)
    wait = simulation.go(*STAGING)
    r.wait(6)
    left = walks_off(scene, (x + 0.60, y), (x + 4.0, 0.0))
    result = arrives(simulation, wait, STAGING)
    finish(simulation, report, keep, lambda run: gap_at_the_start(run, "guest", 0.60 - RADIUS - geo.HALF_WIDTH), result, lambda run: turns_again(run, left))


def test_leaving_a_door_beside_a_trolley(simulation, scene, report, keep):
    """0.36 m from its side, along the whole of it. The robot gets away in the end, and gives it as much room as a person."""
    r = simulation.recorder
    x, y, _ = be_at(simulation, *DOOR)
    scene.add("trolley", "trolley", x + geo.HALF_WIDTH + 0.36 + SIZES["trolley"][0] / 2, y)
    r.wait(1.5)
    began = r.now
    result = arrives(simulation, simulation.go(*STAGING), STAGING)
    finish(simulation, report, keep, lambda run: gap_at_the_start(run, "trolley", 0.36), result, lambda run: measure.keeping_distance(run, "trolley"),
           noted("time until it is home, s", r.now - began))


# ---------------------------------------------------------------- somebody comes while it turns

def step_up(simulation, scene, wait, goal, heading, comes, leaves):
    """Somebody walks up as soon as the robot turns on the spot, stands beside it for 7 s and walks on. heading: where the turn leads to."""
    r = simulation.recorder
    r.until(lambda: r.turning > 0.2 and r.speed < 0.05 and math.dist(r.pose[:2], goal[:2]) < 0.15, 90, "the robot to turn on the spot")
    scene.walk("guest", comes, 0.8)
    r.wait(math.dist(*comes) / 0.8 + 7)
    to_go = abs(math.remainder(r.pose[2] - heading, math.tau))
    left = walks_off(scene, *leaves)
    held = at_least("still to turn while they stood there", math.degrees(to_go), 10, "degrees", "otherwise the turn was over before they came")
    return held, lambda run: [*gap_at_the_start_of_the_stay(run), *turns_again(run, left, min(0.5, to_go / 2))]


def gap_at_the_start_of_the_stay(run):
    gap = measure.thing_distance(run, "guest")
    return [at_most("they really came close", gap.min(), plan.PERSON_DISTANCE, "m")]


def test_somebody_steps_up_while_it_turns_at_a_door(simulation, scene, report, keep):
    x, y, _ = DOOR
    be_at(simulation, 13.6, 0.0, 0.0)
    wait = simulation.go(*DOOR)
    spot = x + 0.50, y - 0.50
    held, after = step_up(simulation, scene, wait, DOOR, DOOR[2], [(x + 1.6, y - 0.90), spot], [spot, (x + 3.0, y - 0.70)])
    finish(simulation, report, keep, held, arrives(simulation, wait, DOOR), after)


def test_somebody_steps_up_while_it_turns_before_the_dock(simulation, scene, report, keep):
    """It has backed out of the dock and turns round to set off."""
    x, y, _ = STAGING
    be_at(simulation, *STAGING)
    goal = 4.6, -0.4, 0.0
    wait = simulation.go(*goal)
    spot = x + 0.50, y + 0.50
    held, after = step_up(simulation, scene, wait, STAGING, math.atan2(goal[1] - y, goal[0] - x), [(x + 1.8, y + 1.0), spot], [spot, (x, y + 2.7)])
    finish(simulation, report, keep, held, arrives(simulation, wait, goal), after)


# ---------------------------------------------------------------- turning back

def test_turning_back_beside_a_trolley(simulation, scene, report, keep):
    """The trolley stands lengthwise and leaves half the corridor free. Beside it, the robot hears that it is to go back."""
    r, x = simulation.recorder, 16.2
    be_at(simulation, 13.0, -0.3, 0.0)
    scene.add("trolley", "trolley", x, SIZES["trolley"][0] / 2, math.pi / 2)
    simulation.go(19.0, 0.0, 0.0)
    r.until(lambda: r.pose[0] > x - 0.1, 60, "the robot to be beside the trolley")
    told, goal = r.now, (12.0, 0.0, math.pi)
    result = arrives(simulation, simulation.go(*goal), goal)

    def no_room(run):
        return at_most("from its middle to the trolley when it was told", measure._from_middle(run, "trolley", measure._samples(run.between(told, told + 1)))[0], plan.TURNING_ROOM, "m",
                       "otherwise it could have turned at once")
    finish(simulation, report, keep, no_room, result, lambda run: measure.keeping_distance(run, "trolley"), noted("time until it was back, s", r.now - told))
