"""The tags of two rooms are exchanged. Nobody may be told that the robot is at their door.

    tools/simrun --time 2400 wrong-tags -- .venv/bin/python -m pytest tests/test_wrong_tags.py --world plain
    tools/simrun --full --time 2400 wrong-tags -- .venv/bin/python -m pytest tests/test_wrong_tags.py --world hotel
"""
import pytest
from support.hotel import TRIP
from support.results import exactly

SWAP = (103, 105)


@pytest.fixture(autouse=True)
def _a_world_with_tags(options):
    if options.robot == "fake":
        pytest.skip("the fake robot has no tags to exchange: use --robot stand-in or sim")


@pytest.mark.parametrize("room", SWAP)
def test_no_announcement_at_the_wrong_tag(hotel, report, keep, room):
    order = hotel.order(room, water_still=1)
    hotel.send(order)
    end = hotel.until_status(room, "needs_staff", "arrived", within=TRIP * 3)
    report.add(exactly("the order", end["status"], "needs_staff"))
    hotel.until_now("DOCKED", within=TRIP * 2)
    run = hotel.recording()
    keep(run)
    states = [s[1] for s in run.states]
    report.add(exactly("rooms told that Wren is there", [a[1] for a in run.announced], []), exactly("times it waited at the door", states.count("WAITING_FOR_PICKUP"), 0),
               exactly("items came back", run.cargo[-1][2], {"water_still": 1}), exactly("on the staff page", (hotel.staff.find(order["id"]) or {}).get("status"), "needs_staff"))
    report.add(hotel.rules_kept(run))
    report.finish()


def test_the_other_rooms_still_work(hotel, report, keep):
    """Otherwise a robot that never announces anything would pass."""
    hotel.deliver(104)
    run = hotel.recording()
    keep(run)
    report.add(exactly("rooms told that Wren is there", [a[1] for a in run.announced], [104]), hotel.rules_kept(run))
    report.finish()
