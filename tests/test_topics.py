"""Do all agreed topics arrive, at the agreed rate, from the agreed nodes, with one clean frame tree?

    tools/simrun topics -- python3 -m pytest tests/test_topics.py --world plain
"""
import math
import struct
import time

import numpy as np
import pytest
from rcl_interfaces.srv import GetParameters
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message
from support import measure
from support.geometry import HALF_WIDTH
from support.plan import CONFIG, DOCK, ROBOT
from support.recorder import NAME, heading
from support.results import at_least, at_most, exactly, true
from support.scene import SIZES, Scene

NEEDS = ("robot",)
CLOCK = 2.0
WATCH = 20.0      # simulated seconds

# topic: type, messages a second, exactly or at least. None: the agreement gives no rate.
TOPICS = {
    "/scan": ("sensor_msgs/msg/LaserScan", 10, True),
    "/camera/image_raw": ("sensor_msgs/msg/Image", 10, False),
    "/camera/camera_info": ("sensor_msgs/msg/CameraInfo", 10, False),
    "/camera/points": ("sensor_msgs/msg/PointCloud2", None, False),
    "/imu/data": ("sensor_msgs/msg/Imu", 100, True),
    "/imu/steady": ("sensor_msgs/msg/Imu", None, False),
    "/joint_states": ("sensor_msgs/msg/JointState", None, False),
    "/detections": ("apriltag_msgs/msg/AprilTagDetectionArray", None, False),
    "/wheel/odom": ("nav_msgs/msg/Odometry", None, False),
    "/odom": ("nav_msgs/msg/Odometry", None, False),
    "/battery": ("sensor_msgs/msg/BatteryState", None, False),
    "/ground_truth/pose": ("geometry_msgs/msg/PoseStamped", 50, True),
}
FRAMES = [("map", "odom"), ("odom", "base_footprint"), ("base_footprint", "base_link"), ("base_link", "lidar_link"),
          ("base_link", "camera_link"), ("camera_link", "camera_optical_frame"), ("base_link", "imu_link")]
RELIABLE = QoSProfile(depth=1000, reliability=ReliabilityPolicy.RELIABLE)


@pytest.fixture(scope="module")
def heard(simulation):
    """Everything that was on the air for a while: stamps, one example of each topic, and the transforms."""
    r = simulation.recorder
    stamps, example, late, moving, fixed = {t: [] for t in TOPICS}, {}, {}, [], []
    subscriptions = []

    def listen(topic, kind):
        def call(raw):
            sec, nano = struct.unpack_from("<iI", raw, 4)       # every one of these starts with a header
            stamps[topic].append(sec + nano * 1e-9)
            late.setdefault(topic, []).append(r.now - stamps[topic][-1])
            example.setdefault(topic, raw)
        # Listen as reliably as the topic is offered, with room to spare, so that a loss is not this test's own.
        offered = [p.qos_profile.reliability for p in r.node.get_publishers_info_by_topic(topic)]
        sure = offered and all(q == ReliabilityPolicy.RELIABLE for q in offered)
        qos = QoSProfile(depth=500, reliability=ReliabilityPolicy.RELIABLE if sure else ReliabilityPolicy.BEST_EFFORT)
        subscriptions.append(r.node.create_subscription(kind, topic, call, qos, raw=True))

    for topic, (kind, *_) in TOPICS.items():
        listen(topic, get_message(kind))
    each = lambda store: lambda m, info: store.extend(
        (t.child_frame_id, t.header.frame_id, info["publication_sequence_number"]) for t in m.transforms)
    subscriptions.append(r.node.create_subscription(get_message("tf2_msgs/msg/TFMessage"), "/tf", each(moving), RELIABLE))
    subscriptions.append(r.node.create_subscription(get_message("tf2_msgs/msg/TFMessage"), "/tf_static", each(fixed),
                                                    QoSProfile(depth=100, durability=DurabilityPolicy.TRANSIENT_LOCAL)))
    r.wait(1.0)
    for s in stamps.values():
        s.clear()
    start, real = r.now, time.monotonic()
    r.wait(WATCH)
    speed = (r.now - start) / (time.monotonic() - real)
    for s in subscriptions:
        r.node.destroy_subscription(s)
    messages = {t: deserialize_message(raw, get_message(TOPICS[t][0])) for t, raw in example.items()}
    return dict(stamps=stamps, example=messages, late=late, moving=moving, fixed=fixed, speed=speed)


def test_sensor_and_odometry_rates(simulation, heard, report):
    types = dict(simulation.recorder.node.get_topic_names_and_types())
    report.add(measure.noted("simulated seconds in a real one", heard["speed"]))
    for topic, (kind, hz, exact) in TOPICS.items():
        report.add(exactly(f"{topic}: type", ", ".join(types.get(topic, ["missing"])), kind), measure.rate(topic, heard["stamps"][topic], hz, exact))
        if heard["late"].get(topic):
            report.add(at_most(f"{topic}: age on arrival, 95 % within", np.percentile(heard["late"][topic], 95), 0.25, "s"))
    report.finish()


def test_what_the_sensors_send(heard, report):
    see = heard["example"]
    scan, image = see.get("/scan"), see.get("/camera/image_raw")
    if scan:
        report.add(exactly("LiDAR rays", len(scan.ranges), 720), exactly("LiDAR frame", scan.header.frame_id, "lidar_link"),
                   at_least("LiDAR covers", math.degrees(scan.angle_max - scan.angle_min), 359, "degrees"))
    if image:
        report.add(exactly("picture size", [image.width, image.height], CONFIG["robot"]["camera_resolution"]),
                   exactly("picture frame", image.header.frame_id, "camera_optical_frame"))
    report.add(true("a scan and a picture arrived", scan and image))
    report.finish()


def test_frame_tree(simulation, heard, report):
    report.add(measure.frame_tree(heard["moving"], heard["fixed"], FRAMES))
    wheels = {c for c, *_ in heard["moving"] + heard["fixed"] if "wheel" in c}
    report.add(at_least("wheel frames", len(wheels), 2))
    tf = simulation.recorder.tf
    from rclpy.time import Time
    for child, along, up in (("lidar_link", None, ROBOT["lidar_height"]), ("camera_link", ROBOT["camera_forward"], ROBOT["camera_height"])):
        try:
            p = tf.lookup_transform("base_footprint", child, Time()).transform.translation
        except Exception as problem:                     # noqa: BLE001
            report.add(true(f"{child} can be looked up", False, str(problem)[:80]))
            continue
        report.add(at_most(f"{child}: height is off by", abs(p.z - up), 0.005, "m"))
        if along is not None:
            report.add(at_most(f"{child}: distance ahead is off by", abs(p.x - along), 0.005, "m"))
    report.finish()


def test_one_source_for_each_command(simulation, report):
    """Only the collision monitor moves the wheels, nobody on the robot peeks at the true pose, and all clocks agree."""
    r = simulation.recorder
    node = r.node
    r.until(lambda: r.sources, 10, "the list of publishers")
    report.add(measure.one_commander(r.run()))
    for topic in ("/ground_truth/pose", "/ground_truth/contacts", "/ground_truth/things"):
        others = sorted({s.node_name for s in node.get_subscriptions_info_by_topic(topic)} - {NAME})
        report.add(exactly(f"robot nodes that listen to {topic}", ", ".join(others), ""))
    wrong, silent = [], []
    for name, space in node.get_node_names_and_namespaces():
        if name == NAME or name.startswith(("_", "launch_ros", "transform_listener_impl")):
            continue
        client = node.create_client(GetParameters, f"{space.rstrip('/')}/{name}/get_parameters")
        future = client.call_async(GetParameters.Request(names=["use_sim_time"])) if client.wait_for_service(2.0) else None
        end = time.monotonic() + 3
        while future and not future.done() and time.monotonic() < end:
            time.sleep(0.01)
        if not future or not future.done():
            silent.append(name)
        elif not future.result().values or not future.result().values[0].bool_value:
            wrong.append(name)
        node.destroy_client(client)
    report.add(exactly("nodes that do not use simulation time", ", ".join(sorted(wrong)), "", f"did not answer: {silent}" if silent else ""))
    report.finish()


def test_the_lidar_sees_the_plan_and_not_the_robot(simulation, report):
    r = simulation.recorder
    got = []
    s = r.node.create_subscription(get_message("sensor_msgs/msg/LaserScan"), "/scan", got.append, qos_profile_sensor_data)
    r.until(lambda: len(got) > 5, 10, "LiDAR messages")
    r.node.destroy_subscription(s)
    scan = got[-1]
    report.add(measure.scan_against_layout(scan.ranges, scan.angle_min + np.arange(len(scan.ranges)) * scan.angle_increment, r.pose))
    report.finish()


def test_the_true_pose_is_in_the_plan(simulation, report):
    """The robot starts docked, and the true pose uses the floor plan's own axes."""
    distance, angle = measure.pose_error(simulation.recorder.pose, DOCK["docked"])
    report.add(at_most("start: distance from the docked position", distance, 0.02, "m"), at_most("start: angle", angle, 1.0, "degrees"))
    report.finish()


@pytest.mark.simulator
def test_the_true_pose_agrees_with_gazebo(simulation, report):
    """Everything else is measured with /ground_truth/pose, so it is compared once with Gazebo's own word."""
    from gz.msgs10.pose_v_pb2 import Pose_V
    from gz.transport13 import Node as Gazebo
    seen = {}
    gazebo = Gazebo()
    gazebo.subscribe(Pose_V, "/world/hotel/dynamic_pose/info", lambda m: seen.update({p.name: p for p in m.pose}))
    r = simulation.recorder
    r.until(lambda: "wren" in seen, 20, "a model named wren in Gazebo's own list")
    p = seen["wren"]
    x, y, yaw = r.pose
    report.add(at_most("difference in position", math.dist((p.position.x, p.position.y), (x, y)), 0.005, "m"),
               at_most("difference in angle", abs(math.degrees(heading(p.orientation) - yaw)) % 360, 0.5, "degrees"))
    report.finish()


@pytest.mark.simulator
def test_things_and_touches_are_reported(simulation, report):
    """A test that counts no contacts means nothing if the sensor cannot report one. So a box is put against the robot's side."""
    r, scene, times = simulation.recorder, Scene(simulation.recorder), []
    r.node.create_subscription(get_message("tf2_msgs/msg/TFMessage"), "/ground_truth/things",
                               lambda m: times.append(r.now) if any(t.child_frame_id == "box" for t in m.transforms) else None, 100)
    x, y, yaw = r.pose
    side = lambda gap: (x - math.sin(yaw) * (HALF_WIDTH + gap + SIZES["box"][1] / 2), y + math.cos(yaw) * (HALF_WIDTH + gap + SIZES["box"][1] / 2))
    scene.clear()
    r.clear()
    scene.add("box", "box", *side(0.15), yaw)
    r.wait(5)
    report.add(measure.rate("/ground_truth/things", times, 20, exact=False), exactly("contacts with the box 0.15 m away", len(r.contacts), 0))
    scene.remove("box")
    r.wait(1)
    scene.add("box", "box", *side(-0.01), yaw)
    r.wait(2)
    report.add(at_least("contacts with the box against its side", len(r.contacts), 1, "", str(r.contacts[:1])))
    scene.clear()
    report.finish()
