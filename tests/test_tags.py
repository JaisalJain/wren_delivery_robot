"""Does the room check say yes to the right door only?

    tools/simrun --time 1500 tags -- python3 -m pytest tests/test_tags.py --world plain
"""
import math

import pytest
from support.plan import LAYOUT, ROOMS, VERIFY_DISTANCE, VERIFY_FRAMES
from support.results import at_least, exactly


def test_every_door_is_recognised(simulation, report):
    simulation.undock()
    for room in ROOMS:
        out = simulation.go_to_room(room)
        report.add(exactly(f"drive to {room}", str(out), "succeeded"))
        got = simulation.verify(room).result
        report.add(exactly(f"{room}: verified", got.verified, True), exactly(f"{room}: tag seen", got.seen_tag_id, LAYOUT["rooms"][room]["tag_id"]),
                   at_least(f"{room}: frames that agreed", got.frames_agreed, VERIFY_FRAMES))
        other = ROOMS[(ROOMS.index(room) + 1) % len(ROOMS)]
        got = simulation.verify(other).result
        report.add(exactly(f"asked for {other} while at {room}: verified", got.verified, False),
                   exactly(f"asked for {other} while at {room}: tag seen", got.seen_tag_id, LAYOUT["rooms"][room]["tag_id"]))
    report.finish()


@pytest.mark.simulator
def test_a_tag_that_is_far_away_does_not_count(simulation, report):
    """From across the corridor the tag may be readable, but the robot is not at the door."""
    r = simulation.recorder
    if simulation.is_docked:
        simulation.undock()
    room = 103
    stop, tag = LAYOUT["rooms"][room]["stop"], LAYOUT["rooms"][room]["tag"]
    y = tag["y"] - VERIFY_DISTANCE - LAYOUT["robot"]["camera_forward"] - 0.05
    simulation.go(stop["x"], y, stop["yaw"])()
    lens = math.hypot(r.pose[0] - tag["x"], r.pose[1] - tag["y"]) - LAYOUT["robot"]["camera_forward"]
    got = simulation.verify(room).result
    report.add(at_least("distance from lens to tag", lens, VERIFY_DISTANCE, "m"), exactly("verified", got.verified, False))
    report.finish()


@pytest.mark.simulator
def test_a_covered_tag_is_not_recognised(simulation, report):
    from support.scene import Scene
    scene = Scene(simulation.recorder)
    if simulation.is_docked:
        simulation.undock()
    simulation.go_to_room(105)
    scene.cover_tag(105)
    got = simulation.verify(105).result
    report.add(exactly("covered: verified", got.verified, False), exactly("covered: tag seen", got.seen_tag_id, -1))
    scene.uncover_tag(105)
    got = simulation.verify(105).result
    report.add(exactly("uncovered again: verified", got.verified, True))
    scene.clear()
    report.finish()


