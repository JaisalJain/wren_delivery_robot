"""Things and people in the way, a silent LiDAR and a shove: does the robot stay calm and arrive?

    tools/simrun --time 3000 situations -- .venv/bin/python -m pytest tests/test_situations.py --world plain

What happens to an order when the corridor stays blocked, or when somebody stands at the tag, is in test_orders.py.
"""

import numpy as np
import pytest
from support import geometry as geo
from support import measure, plan
from support.plan import LAYOUT, STOP_DISTANCE
from support.results import at_least, at_most, exactly, true
from support.scene import SIZES, Scene, ahead

pytestmark = pytest.mark.simulator
START, END = (8.0, 0.0, 0.0), (19.0, 0.0, 0.0)
CLEAR = 12.25                                  # between the two cabinets
HERE = [LAYOUT["rooms"][n]["door"] for n in (105, 104)]


@pytest.fixture
def scene(simulation):
    """An empty corridor with the robot waiting at its western end."""
    s = Scene(simulation.recorder)
    s.clear()
    if simulation.is_docked:
        assert simulation.undock().ok, "could not leave the dock"
    out = simulation.go(*START)()
    assert out.ok, f"could not get to the start: {out}"
    simulation.recorder.wait(1)
    simulation.recorder.clear()
    yield s
    s.clear()


def finish(simulation, report, keep, *more):
    """The rules hold on every drive; then whatever this situation asks for."""
    run = simulation.recorder.run()
    keep(run)
    for part in more:
        report.add(part(run) if callable(part) else part)
    report.add(measure.everything(run))
    report.finish()


def arrives(simulation, wait, goal=END, within=200):
    """The drive ends well, and where it should."""
    out = wait(within)
    simulation.recorder.wait(1)
    distance, angle = measure.pose_error(simulation.recorder.pose, dict(zip(("x", "y", "yaw"), goal)))
    return [exactly("the drive", str(out), "succeeded"), at_most("distance from the goal", distance, plan.ARRIVAL_DISTANCE, "m"),
            at_most("angle from the goal", angle, plan.ARRIVAL_ANGLE, "degrees")]


def near(run, x, reach=2.5):
    """The part of the run close to a place in the corridor."""
    p = run.pose[np.abs(run.pose[:, 1] - x) < reach]
    return (p[0, 0], p[-1, 0]) if len(p) else (0, 0)


@pytest.mark.parametrize("kind, y", [("suitcase", 0.0), ("suitcase", 0.5), ("low_box", 0.0), ("low_box", -0.4)])
def test_something_left_in_the_corridor(simulation, scene, report, keep, kind, y):
    """The suitcase and the low box are both below the LiDAR: only the depth camera can see them."""
    scene.add(kind, kind, CLEAR, y)
    result = arrives(simulation, simulation.go(*END))
    finish(simulation, report, keep, result,
           lambda run: at_most("longest stop on the way past", measure.longest_stop(run, *near(run, CLEAR)), 3.0, "s"),
           lambda run: true("it is lower than the LiDAR", SIZES[kind][2] < plan.ROBOT["lidar_height"], SIZES[kind][2]))


def test_two_things_that_need_a_bend(simulation, scene, report, keep):
    scene.add("first", "suitcase", 11.9, -0.45)
    scene.add("second", "box", 16.2, 0.45)
    finish(simulation, report, keep, arrives(simulation, simulation.go(*END)))


@pytest.mark.parametrize("side", [1, -1], ids=["north", "south"])
def test_a_trolley_across_half_the_corridor(simulation, scene, report, keep, side):
    x = 16.9
    scene.add("trolley", "trolley", x, side * SIZES["trolley"][1] / 2)
    result = arrives(simulation, simulation.go(*END))

    def free_side(run):
        beside = run.pose[np.abs(run.pose[:, 1] - x) < 0.3]
        return true("passed on the free side", len(beside) and (beside[:, 2] * side < 0).all(), f"y from {beside[:, 2].min():.2f} to {beside[:, 2].max():.2f}" if len(beside) else "did not pass")
    finish(simulation, report, keep, result, free_side)


@pytest.mark.parametrize("y", [0.0, 0.4], ids=["in the middle", "on one side"])
def test_a_person_walking_towards_the_robot(simulation, scene, report, keep, y):
    wait = simulation.go(*END)
    simulation.recorder.until(lambda: simulation.recorder.pose[0] > 11.5, 60, "the robot to set off")
    scene.walk("guest", [(20.4, y), (8.6, y)], 0.8)
    result = arrives(simulation, wait)

    def aside(run):
        """When they pass each other, there is room between them sideways."""
        p, track = run.pose, np.asarray(run.things["guest"]["track"])
        gx, gy = (np.interp(p[:, 0], track[:, 0], track[:, k]) for k in (1, 2))
        k = np.abs(p[:, 1] - gx).argmin()
        return [at_least("sideways between bodies when passing", abs(p[k, 2] - gy[k]) - geo.HALF_WIDTH - run.things["guest"]["radius"], 0.0, "m"),
                at_most("they really met: distance along the corridor", abs(p[k, 1] - gx[k]), 0.1, "m")]
    finish(simulation, report, keep, result, aside)


def test_a_person_crossing(simulation, scene, report, keep):
    """From one door to the one opposite, straight through the robot's path."""
    a, b = HERE
    wait = simulation.go(*END)
    simulation.recorder.until(lambda: simulation.recorder.pose[0] > a["x"] - 3.0, 60, "the robot to come near")
    scene.walk("guest", [(a["x"], a["y"] + 0.15), (b["x"], b["y"] - 0.15)], 1.0)
    result = arrives(simulation, wait)

    def gave_way(run):
        gap = measure.thing_distance(run, "guest").min()
        t0 = run.things["guest"]["track"][0][0]
        slowest = np.abs(measure.motion(run)[(lambda t: (t > t0) & (t < t0 + 5))(measure.motion(run)[:, 0]), 1]).min()
        return [at_most("slowest while they cross", slowest, plan.SLOW_SPEED, "m/s"), at_most("they really came close", gap, 2.0, "m")]
    finish(simulation, report, keep, result, gave_way)


def test_a_person_who_stops_in_front(simulation, scene, report, keep):
    r = simulation.recorder
    wait = simulation.go(*END)
    r.until(lambda: r.pose[0] > 14.6, 90, "the robot to be clear of the cabinets")
    x = r.pose[0]
    scene.walk("guest", [(x + 4.4, 0.25), (x + 2.8, 0.25)], 0.8)
    result = arrives(simulation, wait)
    finish(simulation, report, keep, result,
           lambda run: at_least("stood still in front of them", measure.longest_stop(run, *near(run, x + 2.0, 2.0)), 0.2, "s"))


def test_something_appears_right_in_front(simulation, scene, report, keep):
    """One metre ahead, at full speed."""
    r = simulation.recorder
    wait = simulation.go(*END)
    r.until(lambda: r.pose[0] > 14.6 and r.speed > 0.95 * plan.TOP_SPEED, 90, "full speed on a clear stretch")
    x, y = ahead(r.pose, 1.0 + SIZES["box"][0] / 2 + 0.05)
    there = scene.add("box", "box", x, y)
    r.until(lambda: r.speed < 0.02, 5, "the robot to stop")
    r.wait(4)
    scene.remove("box")
    result = arrives(simulation, wait)

    def stopped(run):
        gap = measure.thing_distance(run, "box")
        gap = gap[np.isfinite(gap)]
        i = np.searchsorted(measure.motion(run)[:, 0], there)
        return [at_least("speed when it appeared", measure.motion(run)[i, 1], 0.5, "m/s"), at_most("distance when it appeared", gap[0], 1.1, "m"),
                at_least("and no nearer than", gap[0], 0.8, "m"), at_least("closest", gap.min(), 0.02, "m", f"the rule is to stop at {STOP_DISTANCE} m")]
    finish(simulation, report, keep, result, stopped)


def test_the_lidar_goes_silent(simulation, scene, report, keep):
    r = simulation.recorder
    wait = simulation.go(*END)
    r.until(lambda: r.pose[0] > 9.5 and r.speed > 0.9 * plan.TOP_SPEED, 90, "full speed")
    off = scene.lidar(False)
    r.wait(6)
    blind = r.now
    scene.lidar(True)
    result = arrives(simulation, wait)

    def stayed(run):
        m = measure.motion(run)
        m = m[(m[:, 0] > off + 2.5) & (m[:, 0] < blind)]
        # A scan taken in the last tenth of a second may be handed on just after the LiDAR is plugged in again.
        silent = [t for t in run.scans if off < t < blind - 0.1]
        return [exactly("LiDAR messages while it was silent", len(silent), 0), at_most("fastest while still blind", np.abs(m[:, 1]).max(), 0.02, "m/s")]
    finish(simulation, report, keep, result, lambda run: measure.lidar_silence(run, off), stayed)


@pytest.mark.parametrize("sideways", [0.5, -0.5], ids=["to the left", "to the right"])
def test_a_shove_sideways(simulation, scene, report, keep, sideways):
    r, room = simulation.recorder, 108
    stop = LAYOUT["rooms"][room]["stop"]
    wait = simulation.go(stop["x"], stop["y"], stop["yaw"])
    r.until(lambda: r.pose[0] > 15.2 and r.speed > 0.4, 90, "the robot to be on its way")
    pushed = scene.push(sideways)
    result = arrives(simulation, wait, (stop["x"], stop["y"], stop["yaw"]))
    finish(simulation, report, keep, result, lambda run: measure.found_itself(run, pushed))


def test_a_crowded_corridor(simulation, scene, report, keep):
    """Two people towards the robot, one overtaking it, and a suitcase."""
    r = simulation.recorder
    scene.add("suitcase", "suitcase", 16.6, -0.8)
    wait = simulation.go(*END)
    r.until(lambda: r.pose[0] > 9.0, 60, "the robot to set off")
    scene.walk("one", [(20.4, 0.5), (3.0, 0.5)], 0.7)
    scene.walk("two", [(22.4, 0.6), (3.0, 0.6)], 0.7)
    scene.walk("three", [(4.0, 0.6), (20.0, 0.75)], 1.0)
    finish(simulation, report, keep, arrives(simulation, wait, within=300))


def test_a_new_goal_on_the_way(simulation, scene, report, keep):
    """The last order counts, and changing one's mind does not make the robot jerk."""
    r = simulation.recorder
    simulation.go(*END)
    r.until(lambda: r.speed > 0.5, 60, "the robot to be on its way")
    r.wait(2)
    back = LAYOUT["rooms"][101]["stop"]
    finish(simulation, report, keep, arrives(simulation, simulation.go(back["x"], back["y"], back["yaw"]), (back["x"], back["y"], back["yaw"])))
