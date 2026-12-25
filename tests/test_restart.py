"""The delivery service is killed without warning, in every state, and started again. No order may be lost or invented.

    tools/simrun --time 1500 restart -- .venv/bin/python -m pytest tests/test_restart.py --robot stand-in
"""
import pytest
from support import measure
from support.hotel import FIND_ROBOT, TRIP
from support.results import at_most, exactly, noted, true

ROOM = 105


@pytest.fixture(autouse=True)
def _service_apart_from_the_robot(options):
    if options.robot == "fake":
        pytest.skip("the fake robot starts and stops with the service: use --robot stand-in or sim")


def back_again(hotel, report, order):
    took = hotel.restart()
    report.add(at_most("real seconds until the pages answer again", took, 30, "s"))
    hotel.waited_for_robot = 0.0
    now = hotel.guests[ROOM].current
    report.add(exactly("the order is still known", (now or {}).get("id"), order["id"]))
    report.go_on()
    return now


def countdown(hotel):
    """Seconds left at the door, as the room's own page is told."""
    page = hotel.guests[ROOM].listen()
    told = page.until(lambda m: m["pickup_seconds_left"] is not None, 5)
    page.stop()
    return told and told["pickup_seconds_left"]


def go_on(hotel, order):
    """Do what people would do until the robot rests, whichever sensible way the service picks up the story."""
    r, end = hotel.recorder, hotel.recorder.now + TRIP * 3
    while r.now < end:
        now = hotel.guests[ROOM].current
        if now and now["status"] == "arrived":
            hotel.guests[ROOM].tap("collected", now["id"])
        if now and now["id"] == order["id"] and not now["open"] and hotel.state == "DOCKED":
            return now["status"]
        r.wait(0.5)
    return f"no end: {now and now['status']}, {hotel.state}"


@pytest.mark.parametrize("state, ends", [
    ("UNDOCKING", {"delivered", "needs_staff"}), ("TRAVELLING", {"delivered", "needs_staff"}), ("VERIFYING", {"delivered", "needs_staff"}),
    ("WAITING_FOR_PICKUP", {"delivered", "needs_staff", "not_collected"}), ("RETURNING", {"delivered"}), ("DOCKING", {"delivered"})])
def test_restart_during_a_trip(hotel, report, keep, state, ends):
    r = hotel.recorder
    order = hotel.order(ROOM, water_still=2)
    hotel.send(order)
    if state in ("RETURNING", "DOCKING"):
        hotel.until_status(ROOM, "arrived")
        hotel.collect(ROOM, order)
    hotel.until_state(state)
    before = countdown(hotel) if state == "WAITING_FOR_PICKUP" else None
    if state in ("TRAVELLING", "RETURNING"):
        r.wait(6)
    report.add(exactly("killed in", hotel.state, state))
    back_again(hotel, report, order)
    if before:
        hotel.until_status(ROOM, "arrived", "needs_staff")
        after = countdown(hotel)
        slack = 3 if hotel.options.robot == "sim" else 1.5 * hotel.options.clock         # asking takes a moment, and stand-ins live fast
        if after:
            report.add(true("the countdown goes on, with at least 30 s left", 30 - slack <= after <= max(before, 30) + 1, f"{before:.0f} s before, {after:.0f} s after", f"{30 - slack:.0f} to what it was"))
    end = go_on(hotel, order)
    report.add(true("the order ends", end in ends, end, " or ".join(sorted(ends))))
    r.wait(1)
    report.add(measure.docked(hotel.recording(), r.now))
    bay = r.cargo[-1][2] if r.cargo else {}
    if end == "delivered":
        report.add(exactly("in the bay", bay, {}))
    elif end in ("needs_staff", "not_collected"):
        report.add(exactly("still in the bay", bay, {"water_still": 2}), exactly("on the staff page", (hotel.staff.find(order["id"]) or {}).get("status"), end))
        hotel.staff.tap("clear", order["id"])
    report.add(exactly("no other orders appeared", [o["id"] for o in hotel.staff.orders], []))
    after = hotel.deliver(ROOM)
    report.add(exactly("the next delivery works", hotel.guests[ROOM].current["status"] if hotel.guests[ROOM].current["id"] == after["id"] else "lost", "delivered"))
    finish(hotel, report, keep)


def finish(hotel, report, keep):
    run = hotel.recording()
    keep(run)
    report.add(noted("real seconds until Wren could be sent, after a restart", hotel.waited_for_robot, f"at most {FIND_ROBOT}, or the test stops"))
    report.add(hotel.rules_kept(run))
    report.finish()


def test_restart_while_orders_wait(hotel, report, keep):
    """Nothing has been loaded. The queue comes back in the same order and is served."""
    first, second = hotel.order(ROOM), hotel.order(103)
    hotel.until_turn(first)
    now = back_again(hotel, report, first)
    report.add(true("its status", now and now["status"] in ("received", "being_prepared"), now and now["status"]),
               exactly("the queue", [o["id"] for o in hotel.staff.orders], [first["id"], second["id"]]))
    for room, order in ((ROOM, first), (103, second)):
        hotel.send(order)
        hotel.until_status(room, "arrived")
        hotel.collect(room, order)
    hotel.until_now("DOCKED")
    finish(hotel, report, keep)


def test_restart_with_items_that_came_back(hotel, report, keep):
    """Docked, with something in the bay that nobody took: it is still there afterwards, until staff clear it."""
    r = hotel.recorder
    hotel.hide_tag(ROOM)
    order = hotel.order(ROOM, soap_shampoo=1)
    hotel.send(order)
    hotel.until_status(ROOM, "needs_staff", within=TRIP * 2)
    hotel.until_now("DOCKED")
    back_again(hotel, report, order)
    r.wait(2)
    report.add(exactly("in the bay", r.cargo[-1][1:], [order["id"], {"soap_shampoo": 1}]), exactly("on the staff page", (hotel.staff.find(order["id"]) or {}).get("status"), "needs_staff"))
    hotel.staff.tap("clear", order["id"])
    r.wait(2)
    report.add(exactly("in the bay after clearing", r.cargo[-1][2], {}))
    finish(hotel, report, keep)


def test_restart_while_it_needs_help(hotel, report, keep):
    r = hotel.recorder
    order = hotel.order(ROOM)
    hotel.send(order)
    hotel.until_status(ROOM, "arrived")
    hotel.spoil_docking()
    hotel.collect(ROOM, order)
    hotel.until_now("NEEDS_HELP", within=600)
    back_again(hotel, report, order)
    r.wait(5)
    report.add(true("does not pretend to be docked", hotel.state != "DOCKED", hotel.state, "anything else"))
    hotel.mend_docking()
    if hotel.state == "NEEDS_HELP":
        hotel.staff.retry_docking()
    hotel.until_now("DOCKED", within=600)
    r.wait(1)
    report.add(measure.docked(hotel.recording(), r.now), exactly("the order", hotel.guests[ROOM].current["status"], "delivered"))
    finish(hotel, report, keep)


def test_restart_twice_in_a_row(hotel, report, keep):
    """The second failure comes while the first is still being sorted out."""
    order = hotel.order(ROOM)
    hotel.send(order)
    hotel.until_state("TRAVELLING")
    hotel.recorder.wait(4)
    back_again(hotel, report, order)
    hotel.restart(pause=0.2)
    end = go_on(hotel, order)
    report.add(true("the order ends", end in ("delivered", "needs_staff"), end, "delivered or needs_staff"))
    finish(hotel, report, keep)
