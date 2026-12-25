"""Ten dockings, each from a different place. Does every one end on the spot and charge?

    tools/simrun --time 2400 docking -- python3 -m pytest tests/test_docking.py --world plain
"""
import math

from support import geometry as geo
from support import measure
from support.plan import DOCK, LAYOUT, ROOMS, STOP_DISTANCE
from support.results import at_least, at_most, exactly

PLACES = [*[(LAYOUT["rooms"][n]["stop"], f"room {n}") for n in ROOMS],
          (dict(x=5.0, y=-1.6, yaw=math.pi / 2), "the lobby"), (dict(x=2.3, y=1.9, yaw=-0.5), "behind the sofa group")]


def free_ahead(place):
    """How far the plan leaves the way free in front of a robot that stands there."""
    pose = [0, place["x"], place["y"], place["yaw"]]
    return min(float(geo.ahead_of_polygon(pose, geo.box_corners(b)[None])[0]) for b in geo.fixed_boxes())


def test_ten_dockings(simulation, report, keep):
    r, moments = simulation.recorder, []
    for place, name in PLACES:                    # nearer than this the robot has to stop, so it could never get there
        report.add(at_least(f"free ahead of {name}", free_ahead(place), STOP_DISTANCE, "m"))
    for number, (place, name) in enumerate(PLACES, 1):
        out = simulation.undock()
        s = DOCK["staging"]
        report.add(exactly(f"{number}: leaving the dock", str(out), "succeeded"),
                   at_most(f"{number}: distance from the staging position after leaving", math.dist(r.pose[:2], (s["x"], s["y"])), 0.15, "m"))
        out = simulation.go(place["x"], place["y"], place["yaw"])()
        report.add(exactly(f"{number}: drive to {name}", str(out), "succeeded"))
        out = simulation.dock()
        report.add(exactly(f"{number}: docking from {name}", str(out), "succeeded"))
        moments.append((number, r.now))
        print(f"docking {number} from {name}: {out}", flush=True)
        r.wait(1.0)
    run = r.run()
    keep(run)
    for number, t in moments:
        report.add(measure.docked(run, t, f"{number}: docked"))
    report.add(measure.charging_only_at_the_dock(run), measure.everything(run))
    report.finish()


def test_leaving_the_dock_when_already_out_is_refused_or_harmless(simulation, report):
    """An order that makes no sense must not make the robot drive off backwards."""
    r = simulation.recorder
    simulation.undock()
    before = r.pose
    out = simulation.undock()
    r.wait(2)
    report.add(at_most("moved by a second undocking", math.dist(before[:2], r.pose[:2]), 0.05, "m", str(out)))
    out = simulation.dock()
    report.add(exactly("docking afterwards", str(out), "succeeded"))
    report.finish()
