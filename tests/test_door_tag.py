"""The robot stands where it stops for a room. Does its camera read the tag beside the door?

    tools/simrun door-tag -- .venv/bin/python -m pytest tests/test_door_tag.py --world plain
"""
import pytest
from rclpy.qos import qos_profile_sensor_data
from rosidl_runtime_py.utilities import get_message
from support import measure
from support.plan import LAYOUT
from support.results import at_least, at_most, exactly
from support.scene import Scene

ROOM = 103
SET_DOWN_AT = LAYOUT["rooms"][ROOM]["stop"]            # set down there, so that nothing depends on driving
NEEDS = ("robot",)


@pytest.mark.simulator
def test_the_camera_reads_a_door_tag(simulation, report):
    r, seen, stamps, want = simulation.recorder, [], [], LAYOUT["rooms"][ROOM]["tag_id"]
    distance, angle = measure.pose_error(r.pose, SET_DOWN_AT)
    report.add(at_most("stands at the stop position: distance", distance, 0.02, "m"), at_most("and angle", angle, 1, "degrees"))
    s = r.node.create_subscription(get_message("apriltag_msgs/msg/AprilTagDetectionArray"), "/detections",
                                   lambda m: (seen.append([d.id for d in m.detections]), stamps.append(r.now)), qos_profile_sensor_data)
    r.until(lambda: seen, 30, "the tag detector")
    seen.clear(), stamps.clear()
    r.wait(10)
    r.node.destroy_subscription(s)
    report.add(measure.rate("/detections", stamps, 10, exact=False), exactly("tags seen", sorted({i for ids in seen for i in ids}), [want]),
               at_least("messages with the right tag", 100 * sum(want in ids for ids in seen) / max(len(seen), 1), 95, "%"))
    out = simulation.verify(ROOM)
    report.add(exactly("the room check says", [out.ok, out.result.verified, int(out.result.seen_tag_id)], [True, True, want]))
    wrong = simulation.verify(104)
    report.add(exactly("asked for the room opposite, it says", bool(wrong.result.verified), False))
    report.finish()


@pytest.mark.simulator
def test_a_covered_tag_is_not_read(simulation, report):
    """The same place with a card in front of the tag: nothing may be seen, and the room check must say no."""
    r, scene, seen = simulation.recorder, Scene(simulation.recorder), []
    scene.cover_tag(ROOM)
    r.wait(1)
    s = r.node.create_subscription(get_message("apriltag_msgs/msg/AprilTagDetectionArray"), "/detections",
                                   lambda m: seen.append([d.id for d in m.detections]), qos_profile_sensor_data)
    r.wait(5)
    r.node.destroy_subscription(s)
    report.add(at_least("detector messages", len(seen), 25), exactly("tags seen", sorted({i for ids in seen for i in ids}), []))
    report.add(exactly("the room check says", bool(simulation.verify(ROOM).result.verified), False))
    scene.uncover_tag(ROOM)
    r.wait(1)
    report.add(exactly("and once the card is gone", bool(simulation.verify(ROOM).result.verified), True))
    report.finish()
