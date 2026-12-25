"""The delivery service tells everyone its state and what is in the bay, also those who start listening late.

    tools/simrun service-topics -- .venv/bin/python -m pytest tests/test_service_topics.py --robot stand-in
"""
import time

from hotel_interfaces.msg import Cargo, DeliveryState
from support import measure
from support.recorder import LATCHED
from support.results import exactly


def test_state_and_cargo_are_on_the_air(hotel, report):
    r, beats, cargo = hotel.recorder, [], []
    time.sleep(1)                                 # both were published long ago
    r.node.create_subscription(Cargo, "/delivery/cargo", cargo.append, LATCHED)
    r.node.create_subscription(DeliveryState, "/delivery/state", lambda m: beats.append(time.monotonic()), LATCHED)
    time.sleep(10)
    report.add(measure.rate("/delivery/state, by the wall clock", beats[1:], 2, exact=False), exactly("/delivery/cargo reaches a late listener", len(cargo) >= 1, True),
               exactly("state of a robot at rest", hotel.state, "DOCKED"))
    report.finish()
