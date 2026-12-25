"""Something stands behind the robot while it rests in its dock, and it is told to leave.

    tools/simrun dock-obstacles -- .venv/bin/python -m pytest tests/test_dock_obstacles.py --world plain
"""
import math
import threading

import numpy as np
import pytest
from support import measure
from support.plan import BRAKING, DOCK, REVERSING, ROBOT, STOP_DISTANCE
from support.results import at_least, at_most, exactly, noted, true
from support.scene import SIZES, Scene

NEEDS = ("robot",)
# Seeing it takes one turn of the LiDAR, passing the order on another tenth of a second; then the brakes.
ALLOWED = round(REVERSING * 0.2 + REVERSING ** 2 / (2 * BRAKING), 3)


@pytest.mark.simulator
@pytest.mark.parametrize("gap", [0.25, 0.55], ids=["inside the stop distance", "farther than the stop distance"])
def test_something_stands_behind_the_docked_robot(simulation, report, keep, gap):
    """Leaving the dock is reversing. With something inside the stop distance the robot must not start; otherwise it must stop in time."""
    r, scene = simulation.recorder, Scene(simulation.recorder)
    scene.clear()
    d = DOCK["docked"]
    assert measure.pose_error(r.pose, d)[0] < 0.05 or simulation.dock(drive=False).ok, "the robot is not docked"
    r.wait(1)
    r.clear()
    x, y, yaw = r.pose
    back = ROBOT["length"] / 2 + gap + SIZES["box"][0] / 2
    scene.add("box", "box", x - back * math.cos(yaw), y - back * math.sin(yaw), yaw)
    r.mark("asked to leave")
    start, out = r.pose, []
    going = threading.Thread(target=lambda: out.append(simulation.undock()))
    going.start()
    r.wait(12)
    run = r.run()
    distance = measure.thing_distance(run, "box")
    near = distance[np.isfinite(distance)]
    moved = math.dist(start[:2], r.pose[:2])
    report.add(at_least("the box stood away by", near[0], gap - 0.02, "m"), true("the robot is being held", not out, str(out[:1])))
    if gap < STOP_DISTANCE:
        report.add(at_most("moved towards it", moved, 0.005, "m"), noted("closest, m", near.min(), "it was put there that close"))
    else:
        report.add(at_least("moved before it stopped", moved, 0.05, "m"), at_least("closest", near.min(), STOP_DISTANCE - ALLOWED, "m", f"the rule is to stop at {STOP_DISTANCE} m"))
    scene.remove("box")
    going.join(90)
    r.wait(1)
    keep(r.run())
    s = DOCK["staging"]
    report.add(exactly("leaves once the way is free", str(out[0]) if out else "still waiting", "succeeded"),
               at_most("distance from the staging position", math.dist(r.pose[:2], (s["x"], s["y"])), 0.15, "m"), measure.touching(r.run()))
    assert simulation.dock(drive=False).ok, "could not dock again"
    report.finish()
