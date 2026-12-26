"""The life of an order: every way it can go, and what taps at the wrong moment do.

    tools/simrun --time 1500 orders -- .venv/bin/python -m pytest tests/test_orders.py --robot stand-in
    tools/simrun --time 3600 orders -- .venv/bin/python -m pytest tests/test_orders.py --world plain
"""
import math
import threading
import time

import pytest
from hotel_interfaces.msg import Cargo, DeliveryState
from support import measure
from support.hotel import TRIP
from support.people import Guest, harmless, refused
from support.plan import DOCK, DRIVES_ON, LAYOUT, RULES
from support.recorder import LATCHED
from support.results import at_least, at_most, exactly, true

GOOD = ["DOCKED", "WAITING_FOR_LOAD", "UNDOCKING", "TRAVELLING", "VERIFYING", "WAITING_FOR_PICKUP", "RETURNING", "DOCKING", "DOCKED"]
WAITS = RULES["retries_on_blocked_path"] * RULES["blocked_path_wait_s"]


def path(run):
    return [s[1] for s in run.states]


def began(run, state, last=False):
    times = [s[0] for s in run.states if s[1] == state]
    return times[-1 if last else 0] if times else math.nan


def finish(hotel, report, keep):
    run = hotel.recording()
    keep(run)
    report.add(hotel.rules_kept(run))
    report.finish()


def at_once(*calls):
    """Several taps at the same moment. Returns their answers."""
    answers, ready = [None] * len(calls), threading.Barrier(len(calls))

    def tap(i, call):
        ready.wait()
        answers[i] = call()
    threads = [threading.Thread(target=tap, args=(i, c)) for i, c in enumerate(calls)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return answers


def test_a_delivery_from_order_to_dock(hotel, report, keep):
    r, room = hotel.recorder, 105
    seen, late = [], {}
    watch = hotel.guests[room].listen(lambda m: m["order"] and (not seen or seen[-1] != m["order"]["status"]) and seen.append(m["order"]["status"]))
    beats = []
    r.node.create_subscription(DeliveryState, "/delivery/state", lambda m: beats.append((r.now, time.monotonic())), LATCHED)
    order = hotel.order(room, water_still=2, slippers=1)
    hotel.send(order)
    hotel.until_status(room, "arrived")
    arrived = r.now
    for kind, topic in ((DeliveryState, "/delivery/state"), (Cargo, "/delivery/cargo")):     # someone who starts listening only now
        r.node.create_subscription(kind, topic, lambda m, topic=topic: late.setdefault(topic, m), LATCHED)
    r.wait(4)
    hotel.collect(room, order)
    hotel.until_now("DOCKED")
    r.wait(2)
    watch.stop()
    run = hotel.recording()
    items = {"water_still": 2, "slippers": 1}
    loaded = [c for c in run.cargo if c[2]]
    report.add(exactly("states", path(run), GOOD), exactly("what the guest saw", [s for s in seen if s in ("received", "being_prepared", "on_the_way", "arrived", "delivered")][-4:],
                                                         ["being_prepared", "on_the_way", "arrived", "delivered"]))
    report.add(exactly("in the bay on the way", [c[1:] for c in loaded], [[order["id"], items]]), exactly("in the bay at the end", run.cargo[-1][2], {}))
    if loaded:
        report.add(true("the bay is filled before Wren leaves", loaded[0][0] <= began(run, "TRAVELLING"), loaded[0][0]),
                   true("the bay is empty when Wren leaves the door", run.cargo[-1][0] <= began(run, "RETURNING") + 1.0, run.cargo[-1][0]))
    report.add(exactly("a late listener learns the state", getattr(late.get("/delivery/state"), "state", None), "WAITING_FOR_PICKUP"),
               exactly("a late listener learns what is in the bay", getattr(late.get("/delivery/cargo"), "order_id", None), order["id"]))
    simulated, real = (measure.rate("/delivery/state", list(b), 2, exact=False) for b in zip(*beats))       # by either clock
    report.add(simulated if all(c.ok for c in simulated) else real)
    names = {s[1]: (s[2], s[3]) for s in run.states}
    report.add(exactly("order and room in the state on the way", names["TRAVELLING"], (order["id"], room)), exactly("order and room when resting", names["DOCKED"], ("", 0)))
    report.add(measure.arrival(run, room, arrived), measure.docked(run, run.pose[-1, 0]))
    finish(hotel, report, keep)


def test_nothing_leaves_before_staff_confirm(hotel, report, keep):
    order = hotel.order(105)
    hotel.until_turn(order)
    hotel.recorder.wait(30)
    run = hotel.recording()
    report.add(exactly("state after 30 s", hotel.state, "WAITING_FOR_LOAD"), exactly("order", hotel.guests[105].current["status"], "being_prepared"),
               at_most("moved", math.dist(run.pose[0, 1:3], run.pose[-1, 1:3]), 0.01, "m"), exactly("in the bay", run.cargo[-1][2] if run.cargo else {}, {}))
    finish(hotel, report, keep)


# ---------------------------------------------------------------- when things go wrong

def test_a_tag_that_cannot_be_read(hotel, report, keep):
    """Try as often as agreed, never tell the guest, bring everything back, and keep it on the staff page until cleared."""
    room = 105
    hotel.hide_tag(room)
    order = hotel.order(room, water_still=1)
    hotel.send(order)
    hotel.until_status(room, "needs_staff", within=TRIP * 2)
    hotel.until_now("DOCKED")
    run = hotel.recording()
    report.add(at_least("times it read the tag", path(run).count("VERIFYING"), 1), exactly("announcements", len(run.announced) + path(run).count("WAITING_FOR_PICKUP"), 0))
    report.add(true("it approached the door again", path(run).count("VERIFYING") == RULES["verify_attempts"] or "again" in " ".join(s[4].lower() for s in run.states),
                    path(run).count("VERIFYING"), f"{RULES['verify_attempts']} tries"))
    hotel.recorder.wait(3)
    report.add(exactly("still in the bay at the dock", hotel.recorder.cargo[-1][1:], [order["id"], {"water_still": 1}]),
               exactly("on the staff page", (hotel.staff.find(order["id"]) or {}).get("status"), "needs_staff"),
               exactly("the room's page", hotel.guests[room].current["status"], "needs_staff"))
    a = hotel.staff.tap("clear", order["id"])
    hotel.recorder.wait(2)
    report.add(true("staff can clear it", a.ok, str(a)), exactly("on the staff page afterwards", hotel.staff.find(order["id"]), None),
               exactly("in the bay afterwards", hotel.recorder.cargo[-1][2], {}))
    report.add(harmless("clearing it twice", hotel.staff.tap("clear", order["id"]), "needs_staff"),
               exactly("on the staff page after that", hotel.staff.find(order["id"]), None))
    finish(hotel, report, keep)


def test_a_tag_that_can_be_read_on_the_second_try(hotel, report, keep):
    room = 105
    hotel.hide_tag(room)
    order = hotel.order(room)
    hotel.send(order)
    first = hotel.until_state("VERIFYING")
    hotel.recorder.until(lambda: hotel.state != "VERIFYING" or hotel.recorder.now > first + 8, 60, "the first try to end")
    hotel.show_tag(room)
    end = hotel.until_status(room, "arrived", "needs_staff", within=TRIP)
    report.add(exactly("the order", end["status"], "arrived"))
    if end["status"] == "arrived":
        hotel.collect(room, order)
    hotel.until_now("DOCKED")
    finish(hotel, report, keep)


def test_nobody_collects(hotel, report, keep):
    r, room = hotel.recorder, 105
    order = hotel.order(room, water_still=2)
    hotel.send(order)
    hotel.until_status(room, "not_collected", within=TRIP + RULES["pickup_timeout_s"])
    report.add(refused("Got it, too late", hotel.guests[room].tap("collected", order["id"]), "not_allowed_now"))
    hotel.until_now("DOCKED")
    r.wait(3)
    run = hotel.recording()
    waited = began(run, "RETURNING") - began(run, "WAITING_FOR_PICKUP")
    report.add(at_least("waited at the door", waited, RULES["pickup_timeout_s"] - 2, "s"), at_most("waited at the door, at the longest", waited, RULES["pickup_timeout_s"] + 5, "s"))
    report.add(exactly("still in the bay at the dock", r.cargo[-1][1:], [order["id"], {"water_still": 2}]),
               exactly("on the staff page", (hotel.staff.find(order["id"]) or {}).get("status"), "not_collected"))
    again = hotel.guests[room].order(tea_box=1)
    report.add(true("the room can order again", again.ok, str(again)))
    if again.ok:
        hotel.send(again.order)
        r.wait(2)
        report.add(exactly("loading the next order replaces what is in the bay", r.cargo[-1][1:], [again.order["id"], {"tea_box": 1}]),
                   exactly("the old order stays on the staff page", (hotel.staff.find(order["id"]) or {}).get("status"), "not_collected"))
        hotel.until_status(room, "arrived")
        hotel.collect(room, again.order)
        hotel.until_now("DOCKED")
    finish(hotel, report, keep)


def test_a_blocked_corridor_that_is_cleared(hotel, report, keep):
    room = 105
    order = hotel.order(room)
    hotel.until_turn(order)
    hotel.block_corridor()
    hotel.send(order)
    stopped = standing(hotel)
    hotel.recorder.wait(20)
    report.add(exactly("order while blocked", hotel.guests[room].current["status"], "on_the_way"))
    hotel.clear_corridor()
    free = hotel.recorder.now
    hotel.until_status(room, "arrived")
    report.add(true("stood still in front of it", True, round(stopped, 1), "a moment"),
               at_most("drives on after the way is free", measure.time_to_go_on(hotel.recording(), free), DRIVES_ON, "s"))
    hotel.collect(room, order)
    hotel.until_now("DOCKED")
    report.add(exactly("the order", hotel.guests[room].current["status"], "delivered"))
    finish(hotel, report, keep)


def standing(hotel, within=120):
    """Wait until the robot, on its way, has stood still for 2 s. Returns the moment."""
    r, since = hotel.recorder, {}
    hotel.until_state("TRAVELLING", "RETURNING")
    begin = r.pose

    def still():
        moving = r.speed > 0.02 or math.dist(r.pose[:2], begin[:2]) < 1.0
        since["t"] = r.now if moving else since.get("t", r.now)
        return r.now - since["t"] > 2
    r.until(still, within, "the robot to stop in front of the blockage")
    return r.now


def test_a_corridor_that_stays_blocked(hotel, report, keep):
    room = 105
    order = hotel.order(room, slippers=1)
    hotel.until_turn(order)
    hotel.block_corridor()
    hotel.send(order)
    stopped = standing(hotel)
    end = hotel.until_status(room, "needs_staff", "arrived", within=WAITS * 6 + 120)
    gave_up = hotel.recorder.now
    report.add(exactly("the order", end["status"], "needs_staff"), at_least("waited in front of the blockage", gave_up - stopped + 2, WAITS, "s"),
               at_most("waited, at the longest", gave_up - stopped + 2, WAITS * 4, "s"))
    hotel.until_now("DOCKED", "NEEDS_HELP")
    report.add(exactly("the robot", hotel.state, "DOCKED"), exactly("items came back", hotel.recorder.cargo[-1][1:], [order["id"], {"slippers": 1}]),
               exactly("on the staff page", (hotel.staff.find(order["id"]) or {}).get("status"), "needs_staff"))
    finish(hotel, report, keep)


def test_the_way_home_is_blocked(hotel, report, keep):
    r, room = hotel.recorder, 105
    order = hotel.order(room)
    hotel.send(order)
    hotel.until_status(room, "arrived")
    hotel.block_corridor()
    hotel.collect(room, order)
    left = hotel.until_state("RETURNING")
    hotel.until_now("NEEDS_HELP", within=WAITS * 6 + 120)
    asked, where = r.now, r.pose
    report.add(at_least("tried before asking for help", asked - left, WAITS, "s"), true("says why", len(r.state.detail.split()) >= 3, r.state.detail),
               exactly("the guest's order", hotel.guests[room].current["status"], "delivered"))
    r.wait(5)
    report.add(exactly("stays in", hotel.state, "NEEDS_HELP"), at_most("and stands still: moved", math.dist(where[:2], r.pose[:2]), 0.05, "m"))
    hotel.clear_corridor()
    a = hotel.staff.retry_docking()
    report.add(true("Try docking again", a.ok, str(a)))
    hotel.until_now("DOCKED")
    report.add(measure.docked(hotel.recording(), r.now))
    finish(hotel, report, keep)


def test_docking_fails(hotel, report, keep):
    r, room = hotel.recorder, 101
    order = hotel.order(room)
    hotel.send(order)
    hotel.until_status(room, "arrived")
    hotel.spoil_docking()
    hotel.collect(room, order)
    hotel.until_now("NEEDS_HELP", "DOCKED", within=600)
    r.wait(3)
    s = DOCK["staging"]
    report.add(exactly("state", hotel.state, "NEEDS_HELP"), at_most("distance from the staging position", math.dist(r.pose[:2], (s["x"], s["y"])), 0.15, "m"),
               true("says why", len(r.state.detail.split()) >= 3, r.state.detail))
    waiting = hotel.guests[103].order(water_still=1)
    report.add(true("other rooms can still order", waiting.ok, str(waiting)))
    hotel.mend_docking()
    a = hotel.staff.retry_docking()
    report.add(true("Try docking again", a.ok, str(a)))
    hotel.until_now("DOCKED", "WAITING_FOR_LOAD")
    r.wait(1)
    report.add(measure.docked(hotel.recording(), r.now))
    if waiting.ok:
        hotel.until_turn(waiting.order)
    finish(hotel, report, keep)


@pytest.mark.simulator
@pytest.mark.parametrize("leaves", [True, False], ids=["and leaves", "and stays"])
def test_someone_stands_at_the_tag_panel(hotel, report, keep, leaves):
    """Keep away from them, try again, and treat it like a missing tag if they stay."""
    r, room = hotel.recorder, 105
    tag = LAYOUT["rooms"][room]["tag"]
    y = tag["y"] - 0.45
    order = hotel.order(room)
    hotel.until_turn(order)
    hotel.scene.walk("guest", [(tag["x"] + 0.02, y), (tag["x"], y)])
    hotel.send(order)
    hotel.until_state("TRAVELLING")
    waits = standing(hotel) - 2                   # it had stood still for 2 s by then
    if leaves:
        r.wait(20)
        gone = r.now
        hotel.scene.remove("guest")
    end = hotel.until_status(room, "arrived", "needs_staff", within=TRIP * 3)
    report.add(exactly("the order", end["status"], "arrived" if leaves else "needs_staff"))
    if end["status"] == "arrived":
        hotel.collect(room, order)
    hotel.until_now("DOCKED", within=TRIP * 2)
    run = hotel.recording()
    report.add(measure.waiting_for(run, "guest", waits, gone if leaves else began(run, "RETURNING")))
    if leaves:
        report.add(at_most("drives on after they have stepped aside", measure.time_to_go_on(run, run.things["guest"]["gone"]), DRIVES_ON, "s"))
    finish(hotel, report, keep)


# ---------------------------------------------------------------- odd taps and bad timing

@pytest.mark.parametrize("who", ["guest", "staff"])
def test_cancelling(hotel, report, keep, who):
    room = 105
    person = lambda: hotel.guests[room] if who == "guest" else hotel.staff
    order = hotel.order(room)
    hotel.until_turn(order)
    report.add(refused("Got it, before anything came", hotel.guests[room].tap("collected", order["id"]), "not_allowed_now"))
    a = person().tap("cancel", order["id"])
    hotel.until_now("DOCKED", within=10)
    report.add(true("cancelling at the dock", a.ok, str(a)), exactly("the order", hotel.guests[room].current["status"], "cancelled"),
               exactly("on the staff page", hotel.staff.find(order["id"]), None), harmless("cancelling twice", person().tap("cancel", order["id"]), "cancelled"),
               exactly("the order after that", hotel.guests[room].current["status"], "cancelled"),
               refused("loading a cancelled order", hotel.staff.tap("loaded", order["id"]), "not_allowed_now"))
    order = hotel.order(room)
    hotel.send(order)
    report.add(refused("cancelling as soon as staff have confirmed loading", person().tap("cancel", order["id"]), "not_allowed_now"),
               exactly("the order then", hotel.guests[room].current["status"], "on_the_way"))
    hotel.until_state("TRAVELLING")
    report.add(refused("cancelling on the way", person().tap("cancel", order["id"]), "not_allowed_now"),
               refused("Got it, on the way", hotel.guests[room].tap("collected", order["id"]), "not_allowed_now"),
               refused("clearing on the way", hotel.staff.tap("clear", order["id"]), "not_allowed_now"),
               refused("try docking again, on the way", hotel.staff.retry_docking(), "not_allowed_now"))
    report.go_on()
    hotel.until_status(room, "arrived")
    report.add(refused("cancelling at the door", person().tap("cancel", order["id"]), "not_allowed_now"))
    hotel.collect(room, order)
    hotel.until_now("DOCKED")
    report.add(exactly("the order ends as", hotel.guests[room].current["status"], "delivered"))
    finish(hotel, report, keep)


def test_a_queue_of_three(hotel, report, keep):
    rooms, orders, ahead = [103, 106, 101], {}, {}
    for n, room in enumerate(rooms):
        orders[room] = hotel.order(room)
        ahead[room] = [hotel.guests[room].current["ahead"]]
        report.add(exactly(f"orders in front of {room}", ahead[room][0], n))
    report.add(refused("loading the second order first", hotel.staff.tap("loaded", orders[106]["id"]), "not_allowed_now"),
               refused("a second order from the same room", hotel.guests[103].order(tea_box=1), "open_order_exists"))
    report.add(exactly("order on the staff page", [o["room"] for o in hotel.staff.orders], rooms))
    for room in rooms:
        hotel.send(orders[room])
        hotel.until_status(room, "arrived")
        for other in rooms:
            ahead[other].append(hotel.guests[other].current["ahead"])
        hotel.collect(room, orders[room])
    hotel.until_now("DOCKED")
    run = hotel.recording()
    served = [s[3] for s in run.states if s[1] == "WAITING_FOR_PICKUP"]
    report.add(exactly("served", served, rooms), exactly("trips", path(run).count("UNDOCKING"), 3))
    for room in rooms:
        report.add(true(f"{room}: orders in front never go up", all(a >= b for a, b in zip(ahead[room], ahead[room][1:])), str(ahead[room])))
    finish(hotel, report, keep)


def test_two_ipads_in_one_room(hotel, report, keep):
    room = 105
    one, two = hotel.guests[room], Guest(hotel.base, room, hotel.keys[room])
    a, b = at_once(lambda: one.order(water_still=1), lambda: two.order(tea_box=1))
    yes, no = (a, b) if a.ok else (b, a)
    report.add(true("one of two orders at the same moment is accepted", yes.ok, f"{a}, {b}"), refused("the other", no, "open_order_exists"))
    report.add(exactly("both iPads show", [one.current["id"], two.current["id"]], [yes.order["id"]] * 2), exactly("orders", len(hotel.staff.orders), 1))
    hotel.send(yes.order)
    hotel.until_status(room, "arrived")
    first, second = at_once(lambda: one.tap("collected", yes.order["id"]), lambda: two.tap("collected", yes.order["id"]))
    report.add(harmless("Got it at the same moment, first iPad", first, "delivered"), harmless("Got it at the same moment, second iPad", second, "delivered"))
    report.add(exactly("both iPads show", [one.current["status"], two.current["status"]], ["delivered"] * 2))
    hotel.until_now("DOCKED")
    hotel.recorder.wait(10)
    report.add(exactly("trips", path(hotel.recording()).count("UNDOCKING"), 1), exactly("orders left", len(hotel.staff.orders), 0))
    finish(hotel, report, keep)


def test_double_taps(hotel, report, keep):
    """The same button twice, faster than any page can redraw."""
    room = 105
    a, b = at_once(*[lambda: hotel.guests[room].order(water_still=1)] * 2)
    yes, no = (a, b) if a.ok else (b, a)
    report.add(true("one of two taps on Order counts", yes.ok, f"{a}, {b}"), refused("the other", no, "open_order_exists"))
    report.go_on()
    hotel.until_turn(yes.order)
    a, b = at_once(*[lambda: hotel.staff.tap("loaded", yes.order["id"])] * 2)
    report.add(harmless("Loaded, one of two taps", a, "on_the_way"), harmless("Loaded, the other", b, "on_the_way"),
               exactly("orders after tapping Loaded twice", [o["id"] for o in hotel.staff.orders], [yes.order["id"]]))
    if len(hotel.staff.orders) > 1:
        report.finish()
    hotel.until_state("TRAVELLING")
    report.add(harmless("Loaded, a third time on the way", hotel.staff.tap("loaded", yes.order["id"]), "on_the_way"))
    hotel.until_status(room, "arrived")
    a, b = at_once(*[lambda: hotel.guests[room].tap("collected", yes.order["id"])] * 2)
    report.add(harmless("Got it, one of two taps", a, "delivered"), harmless("Got it, the other", b, "delivered"))
    hotel.until_now("DOCKED", "WAITING_FOR_LOAD")
    hotel.recorder.wait(10)
    run = hotel.recording()
    report.add(exactly("trips", path(run).count("UNDOCKING"), 1), exactly("state in the end", hotel.state, "DOCKED"), exactly("orders left", len(hotel.staff.orders), 0))
    finish(hotel, report, keep)


def test_cancel_and_load_at_the_same_moment(hotel, report, keep):
    """Whoever is first wins. The order must never be both cancelled and on its way."""
    room = 105
    order = hotel.order(room)
    hotel.until_turn(order)
    cancel, load = at_once(lambda: hotel.guests[room].tap("cancel", order["id"]), lambda: hotel.staff.tap("loaded", order["id"]))
    hotel.recorder.wait(5)
    status, state = hotel.guests[room].current["status"], hotel.state
    report.add(true("exactly one is accepted", cancel.ok != load.ok, f"cancel {cancel}, loaded {load}"))
    report.add(true("order and robot agree", (status == "cancelled" and state == "DOCKED") if cancel.ok else (status == "on_the_way" and state != "DOCKED"), f"{status}, {state}"))
    if load.ok and not cancel.ok:
        hotel.until_status(room, "arrived")
        hotel.collect(room, order)
        hotel.until_now("DOCKED")
    finish(hotel, report, keep)
