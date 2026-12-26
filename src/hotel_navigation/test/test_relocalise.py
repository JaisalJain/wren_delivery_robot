"""/relocalise turns the robot once round. Does it always answer, and does it still answer the next time? The real nodes, in a pretend hotel."""
import math
import threading
import time

import pytest
from pretend_hotel import ROBOT, Person, Running
from std_srvs.srv import Trigger

from hotel_layout import layout

STOP = layout()["rooms"][103]["stop"]
HERE = STOP["x"], STOP["y"], STOP["yaw"]


@pytest.fixture(scope="module")
def hotel():
    with Running("people_ahead", "localisation_watch") as h:
        h.client = h.create_client(Trigger, "/relocalise")
        assert h.client.wait_for_service(20)
        yield h


def ask(hotel, within):
    """The answer, and how long it took. Fails when there is none."""
    began, future = time.monotonic(), hotel.client.call_async(Trigger.Request())
    assert hotel.until(future.done, within), f"no answer in {within} s"
    return future.result(), time.monotonic() - began


def in_front(gap):
    return Person(HERE[0], HERE[1] + ROBOT["length"] / 2 + gap + 0.25)


def test_turns_once_round(hotel):
    hotel.place(*HERE, goal=HERE[:2])
    answer, _ = ask(hotel, 40)
    assert answer.success, answer.message
    assert hotel.turned > 0.98 * math.tau


def test_a_guest_before_the_tag_who_stays(hotel):
    hotel.place(*HERE, in_front(0.15), goal=HERE[:2])
    answer, seconds = ask(hotel, 30)
    assert not answer.success and "no room" in answer.message and hotel.turned < 0.01, answer.message
    assert seconds < 25


def test_a_guest_before_the_tag_who_leaves(hotel):
    hotel.place(*HERE, in_front(0.15), goal=HERE[:2])
    threading.Timer(5.0, lambda: hotel.people.clear()).start()
    answer, _ = ask(hotel, 45)
    assert answer.success and hotel.turned > 0.98 * math.tau, answer.message
    assert hotel.nearest > 1.0


def test_the_lidar_falls_silent_during_the_turn(hotel):
    hotel.place(*HERE, goal=HERE[:2])
    threading.Timer(2.0, lambda: setattr(hotel, "lidar", False)).start()
    answer, _ = ask(hotel, 40)
    assert not answer.success and "silent" in answer.message, answer.message
    hotel.lidar = True
    time.sleep(1.5)
    answer, _ = ask(hotel, 40)
    assert answer.success, f"the next request: {answer.message}"
