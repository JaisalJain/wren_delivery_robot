"""How far does the EKF drift over 10 m and a full turn?

    tools/simrun odometry -- python3 -m pytest tests/test_odometry.py --world plain

The test steers by hand along the true position, so nothing depends on navigation.
"""
import math

from support import measure
from support.results import at_least

NEEDS = ("robot",)


def test_ten_metres_and_a_full_turn(simulation, report, keep):
    r = simulation.recorder
    simulation.hand_leave_dock()
    simulation.hand_drive(3.0, 0.0)
    simulation.hand_turn(-r.pose[2])
    r.wait(1.0)
    start = r.mark("start")
    simulation.hand_drive(13.3, 0.0)
    straight = r.mark("straight")
    simulation.hand_turn(2 * math.pi)
    end = r.mark("turned")
    r.wait(0.5)
    run = r.run()
    keep(run)
    report.add(at_least("EKF messages", len(run.odom), 50))
    for label, checks in (("10 m", measure.odometry(run, start, straight, distance=10.0)),
                          ("full turn", measure.odometry(run, straight, end, turn=355)),
                          ("both", measure.odometry(run, start, end, distance=10.0))):
        for c in checks:
            c.name = f"{label}: {c.name}"
        report.add(checks)
    report.add(measure.touching(run), measure.one_commander(run))
    report.finish()
