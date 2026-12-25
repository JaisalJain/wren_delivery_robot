"""The state machine on its own: every row of the contract, every way an action can go wrong, and a kill at any moment."""
import random
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from pretend import PLACES, RULES, Killed, Pose, Robot, Service, m  # noqa: E402

from hotel_delivery import orders as o  # noqa: E402
from hotel_delivery.orders import Refused  # noqa: E402

WHOLE_TRIP = [m.DOCKED, m.WAITING_FOR_LOAD, m.UNDOCKING, m.TRAVELLING, m.VERIFYING, m.WAITING_FOR_PICKUP, m.RETURNING,
              m.DOCKING, m.DOCKED]


@pytest.fixture
def s(tmp_path):
    service = Service(tmp_path)
    service.until(m.DOCKED)
    return service


def refused(call, *args):
    with pytest.raises(Refused) as caught:
        call(*args)
    assert caught.value.message.endswith((".", "bring."))
    return caught.value.code


def arrive(s, room=105):
    order_id = s.send(room)
    s.until(m.WAITING_FOR_PICKUP)
    return order_id


# ---------------------------------------------------------------- the good trip

@pytest.mark.parametrize("room", sorted(PLACES.stops))
def test_delivers_to_every_room(s, room):
    order_id = arrive(s, room)
    assert s.status(order_id) == o.ARRIVED and s.robot.pose == PLACES.stops[room]
    assert s.machine.trip.bay == order_id
    s.machine.act(order_id, "collected")
    assert s.status(order_id) == o.DELIVERED and s.machine.trip.bay == ""
    s.until(m.DOCKED)
    assert s.states == WHOLE_TRIP


def test_status_shown_to_the_guest(s):
    order_id = s.order()
    seen = [s.status(order_id)]
    s.until(m.WAITING_FOR_LOAD)
    s.machine.act(order_id, "loaded")
    s.run(200, until=lambda: seen[-1] == o.ARRIVED or (s.status(order_id) != seen[-1] and seen.append(s.status(order_id))))
    assert seen == [o.BEING_PREPARED, o.ON_THE_WAY, o.ARRIVED]


def test_three_orders_are_served_in_order_of_arrival(s):
    ids = [s.order(room) for room in (103, 107, 101)]
    assert [s.status(i) for i in ids] == [o.BEING_PREPARED, o.RECEIVED, o.RECEIVED]
    for order_id, room in zip(ids, (103, 107, 101)):
        s.until(m.WAITING_FOR_LOAD)
        assert s.machine.trip.room == room
        s.machine.act(order_id, "loaded")
        s.until(m.WAITING_FOR_PICKUP)
        s.machine.act(order_id, "collected")
    s.until(m.DOCKED)
    assert [s.status(i) for i in ids] == [o.DELIVERED] * 3


def test_time_and_distance_left(s):
    s.send(108)
    far = s.machine.view()
    assert far["distance_remaining"] == pytest.approx(PLACES.road(PLACES.docked, PLACES.stops[108]))
    assert 40 < far["eta"] < 120
    s.until(m.WAITING_FOR_PICKUP)
    s.run(20)
    assert s.machine.view()["pickup_seconds_left"] == pytest.approx(RULES.pickup_timeout_s - 20, abs=1)


# ---------------------------------------------------------------- when / then

@pytest.mark.parametrize("fault", ["wrong", "none", "fail", "reject", "hang", "deaf"])
def test_tag_never_right(s, fault):
    s.robot.script["verify"] = [fault] * 9
    order_id = s.send()
    s.until(m.RETURNING)
    assert s.robot.count("verify") == RULES.verify_attempts
    assert s.robot.count("relocalise") == RULES.verify_attempts - 1
    assert s.robot.count("drive") == RULES.verify_attempts + 0 + (1 if s.robot.calls[-1][0] == "drive" else 0)
    assert s.status(order_id) == o.NEEDS_STAFF
    s.until(m.DOCKED)
    assert o.ARRIVED not in [row[3] for row in s.log.history(order_id)]
    assert s.machine.trip.bay == order_id


@pytest.mark.parametrize("fault", ["wrong", "none", "hang"])
def test_tag_right_at_the_last_try(s, fault):
    s.robot.script.update(verify=[fault] * (RULES.verify_attempts - 1), relocalise=["hang", "fail"])
    order_id = arrive(s)
    assert s.status(order_id) == o.ARRIVED


def test_a_result_that_says_verified_with_another_tag_is_not_believed(s):
    s.robot.start_real = s.robot._end
    s.robot._end = lambda go: (True, 103) if go.action == "verify" else s.robot.start_real(go)
    order_id = s.send(105)
    s.until(m.DOCKED)
    assert s.status(order_id) == o.NEEDS_STAFF
    assert "says 103" in " ".join(row[4] for row in s.log.history())


def test_an_answer_that_comes_too_late_counts_for_nothing(s):
    """A tag check that was given up says "yes, room 105" when the robot is already doing something else."""
    s.robot.script["verify"] = ["deaf"]
    order_id = s.send(105)
    s.until(m.VERIFYING)
    late = next(go.token for go in s.robot.going.values() if go.action == "verify")
    for action in ("relocalise", "drive"):
        tried = s.robot.count(action)
        assert s.run(100, until=lambda: s.robot.count(action) > tried)
        before = s.machine.trip
        s.machine.finished(late, True, "", 105)
        assert s.machine.trip == before and s.status(order_id) == o.ON_THE_WAY
    s.until(m.WAITING_FOR_PICKUP)
    assert s.robot.count("verify") == 2


def test_nobody_collects(s):
    order_id = arrive(s)
    arrived = s.robot.now
    s.until(m.RETURNING)
    assert s.robot.now - arrived == pytest.approx(RULES.pickup_timeout_s, abs=0.5)
    assert s.status(order_id) == o.NOT_COLLECTED
    assert refused(s.machine.act, order_id, "collected") == "not_allowed_now"
    s.until(m.DOCKED)
    assert s.machine.trip.bay == order_id


@pytest.mark.parametrize("fault", ["fail", "reject", "hang", "deaf", "lie"])
def test_way_out_stays_blocked(s, fault):
    s.robot.script["drive"] = [fault] * (RULES.retries_on_blocked_path + 1)
    order_id = s.send()
    started = s.robot.now
    s.until(m.RETURNING)
    assert s.robot.now - started > RULES.retries_on_blocked_path * RULES.blocked_path_wait_s
    assert s.robot.count("drive") == RULES.retries_on_blocked_path + 2      # the last one is the way home
    assert s.status(order_id) == o.NEEDS_STAFF
    s.until(m.DOCKED)


@pytest.mark.parametrize("fault", ["fail", "reject", "hang"])
def test_way_out_clears_in_time(s, fault):
    s.robot.script["drive"] = [fault] * RULES.retries_on_blocked_path
    order_id = arrive(s)
    assert s.status(order_id) == o.ARRIVED


def test_standing_and_looking_counts_as_waiting(s):
    """The robot looks for a way while it tries, but not between two tries. So there is hardly any time between them."""
    trying = RULES.blocked_path_wait_s + 1
    s.robot.time = lambda action: trying if action == "drive" else 1.0
    s.robot.script["drive"] = ["fail"]
    s.send()
    s.until(m.TRAVELLING)
    s.run(trying * 2, until=lambda: "blocked" in s.machine.view()["detail"])
    failed = s.robot.now
    s.run(10, until=lambda: s.robot.count("drive") == 2)
    assert s.robot.now - failed <= 1.5
    s.run(3)
    assert "blocked" in s.machine.view()["detail"], "it has not moved yet, so nobody may read that it is on its way"
    here = s.robot.pose
    s.robot.pose = Pose(here.x + 0.5, here.y, here.yaw)
    s.run(1)
    assert s.machine.view()["detail"] == "Wren is on its way to room 105."


def stops_on_the_way(s, goal, places):
    """Something stands in the way at each of these places, one after the other: the drive ends there without success."""
    places, usual = list(places), s.robot._end

    def end(go):
        if go.action == "drive" and go.target == goal and places:
            s.robot.pose, s.robot.charging = places.pop(0), False
            return False, None
        return usual(go)
    s.robot._end = end
    return places


def test_short_stops_further_and_further_on_are_counted_each_for_itself(s):
    """A crowded corridor: more stops than Wren may try at one blockage, but it gets on after every one."""
    start, goal, stops = PLACES.staging, PLACES.stops[108], RULES.retries_on_blocked_path + 3
    between = [Pose(start.x + part * (goal.x - start.x), start.y + part * (goal.y - start.y))
               for part in (n / (stops + 1) for n in range(1, stops + 1))]
    assert PLACES.road(between[0], between[1]) > m.GOT_ON
    left = stops_on_the_way(s, goal, between)
    order_id = arrive(s, 108)
    assert not left and s.status(order_id) == o.ARRIVED


def test_shuffling_in_front_of_one_blockage_comes_to_an_end(s):
    """To and fro is movement, and staff read that Wren is on its way again, but it is still the same blockage."""
    goal, spots = PLACES.stops[105], [Pose(9.0, 0.0), Pose(7.6, 0.0)] * 20
    left = stops_on_the_way(s, goal, spots)
    order_id = s.send(105)
    s.until(m.RETURNING)
    assert len(spots) - len(left) == RULES.retries_on_blocked_path + 1
    assert s.status(order_id) == o.NEEDS_STAFF and "stayed blocked" in s.machine.view()["detail"]


@pytest.mark.parametrize("fault", ["fail", "reject", "hang"])
def test_way_home_stays_blocked(s, fault):
    order_id = arrive(s)
    tried, here = s.robot.count("drive"), s.robot.pose
    s.robot.script["drive"] = [fault] * (RULES.retries_on_blocked_path + 1)
    s.machine.act(order_id, "collected")
    s.until(m.NEEDS_HELP)
    assert s.robot.count("drive") - tried == RULES.retries_on_blocked_path + 1
    assert s.robot.pose == here and "way home is blocked" in s.machine.view()["detail"]
    s.run(600)
    assert s.state == m.NEEDS_HELP
    s.machine.retry_docking()
    assert s.state == m.RETURNING
    s.until(m.DOCKED)
    assert s.status(order_id) == o.DELIVERED


@pytest.mark.parametrize("fault", ["fail", "reject", "hang", "deaf", "lie"])
def test_docking_never_works(s, fault):
    order_id = arrive(s)
    s.machine.act(order_id, "collected")
    s.robot.script["dock"] = [fault] * (RULES.docking_retries + 1)
    s.until(m.NEEDS_HELP)
    assert s.robot.count("dock") == RULES.docking_retries + 1
    assert s.robot.pose == PLACES.staging
    s.machine.retry_docking()
    s.until(m.DOCKED)


def test_docking_works_at_the_last_try(s):
    order_id = arrive(s)
    s.robot.script["dock"] = ["fail"] * RULES.docking_retries
    s.machine.act(order_id, "collected")
    s.until(m.DOCKED)
    assert m.NEEDS_HELP not in s.states


@pytest.mark.parametrize("ending", ["not_collected", "needs_staff"])
@pytest.mark.parametrize("restart", [False, True])
def test_items_that_came_back_stay_on_board(s, ending, restart):
    if ending == "needs_staff":
        s.robot.script["verify"] = ["none"] * 3
    first = s.send(103)
    s.until(m.DOCKED)
    assert s.status(first) == ending
    if restart:
        s.restart()
        s.until(m.DOCKED)
    assert s.machine.trip.bay == first and "103" in s.machine.view()["detail"]
    second = s.order(103)               # the room may order again, and it may be loaded straight away
    s.until(m.WAITING_FOR_LOAD)
    assert s.machine.trip.bay == first
    s.machine.act(second, "loaded")
    assert s.machine.trip.bay == second
    assert [order.id for order in s.log.for_staff()] == [first, second]
    s.machine.act(first, "clear")
    assert s.machine.trip.bay == second
    assert [order.id for order in s.log.for_staff()] == [second]


@pytest.mark.parametrize("when", [m.DOCKED, m.WAITING_FOR_LOAD, m.RETURNING, m.DOCKING])
def test_clearing_empties_the_bay(s, when):
    order_id = arrive(s)
    s.until(m.RETURNING)
    if when == m.WAITING_FOR_LOAD:
        s.order(101)
    s.until(when)
    s.machine.act(order_id, "clear")
    if when in (m.RETURNING, m.DOCKING):
        assert s.machine.trip.bay == order_id      # nobody can have taken them out yet
        s.until(m.DOCKED)
    assert s.machine.trip.bay == ""
    assert order_id not in [order.id for order in s.log.for_staff()]
    s.machine.act(order_id, "clear")               # twice is fine


def test_cancel_until_the_robot_leaves(s):
    waiting, later = s.order(101), s.order(102)
    s.machine.act(later, "cancel")
    assert s.status(later) == o.CANCELLED and s.state == m.WAITING_FOR_LOAD
    s.machine.act(waiting, "cancel")
    s.machine.act(waiting, "cancel")
    assert s.status(waiting) == o.CANCELLED and s.state == m.DOCKED
    order_id = s.send(103)
    for state in (m.UNDOCKING, m.TRAVELLING, m.VERIFYING, m.WAITING_FOR_PICKUP):
        s.until(state)
        assert refused(s.machine.act, order_id, "cancel") == "not_allowed_now"
    assert s.status(order_id) == o.ARRIVED


@pytest.mark.parametrize("fault", ["fail", "reject", "hang", "deaf", "lie"])
def test_cannot_leave_the_dock(s, fault):
    s.robot.script["undock"] = [fault] * RULES.undock_attempts
    order_id = s.send()
    s.until(m.NEEDS_HELP)
    assert s.robot.count("drive") == 0 and s.status(order_id) == o.NEEDS_STAFF
    s.machine.retry_docking()
    assert s.state == m.DOCKED and s.machine.trip.bay == order_id
    assert arrive(s, 101)


@pytest.mark.parametrize("fault", ["fail", "lie", "hang"])
def test_leaves_the_dock_at_the_last_try(s, fault):
    s.robot.script["undock"] = [fault] * (RULES.undock_attempts - 1)
    assert s.status(arrive(s)) == o.ARRIVED


# ---------------------------------------------------------------- requests that make no sense

def test_refusals(s):
    items = lambda *pairs: [{"id": n, "count": c} for n, c in pairs]
    assert refused(s.machine.submit, 105, []) == "empty_order"
    assert refused(s.machine.submit, 105, items(("water_still", 0))) == "empty_order"
    assert refused(s.machine.submit, 105, items(("water_still", True))) == "empty_order"
    assert refused(s.machine.submit, 105, items(("champagne", 1))) == "unknown_item"
    assert refused(s.machine.submit, 105, items(("water_still", 5))) == "too_many_items"
    assert refused(s.machine.submit, 105, items(("water_still", 3), ("water_still", 2))) == "too_many_items"
    assert refused(s.machine.submit, 105, items(("water_still", 4), ("water_sparkling", 3))) == "too_many_items"
    assert refused(s.machine.submit, 999, items(("water_still", 1))) == "not_found"
    first, second = s.order(105), s.order(106)
    assert refused(s.machine.submit, 105, items(("water_still", 1))) == "open_order_exists"
    assert refused(s.machine.act, "nonsense", "cancel") == "not_found"
    assert refused(s.machine.act, second, "loaded") == "not_allowed_now"
    assert refused(s.machine.act, first, "collected") == "not_allowed_now"
    assert refused(s.machine.act, first, "clear") == "not_allowed_now"
    assert refused(s.machine.act, first, "dance") == "not_allowed_now"
    assert refused(s.machine.retry_docking) == "not_allowed_now"
    assert s.state == m.WAITING_FOR_LOAD and s.status(first) == o.BEING_PREPARED


def test_loaded_twice_makes_one_trip(s):
    """A tablet that lost the answer asks again: at once, on the way and when everything is over."""
    order = s.order(105)
    waiting = s.order(106)
    s.machine.act(order, "loaded")
    before = s.machine.trip
    s.machine.act(order, "loaded")
    assert s.machine.trip == before and s.status(order) == o.ON_THE_WAY
    assert refused(s.machine.act, waiting, "loaded") == "not_allowed_now"
    s.machine.act(waiting, "cancel")
    assert refused(s.machine.act, waiting, "loaded") == "not_allowed_now"


# ---------------------------------------------------------------- killed and started again

def finish(s, seconds=6000):
    """What patient staff and guests do until everything is over."""
    def step():
        if s.machine.starting:
            return False
        trip = s.machine.trip
        if trip.state == m.WAITING_FOR_LOAD:
            s.machine.act(trip.order_id, "loaded")
        elif trip.state == m.WAITING_FOR_PICKUP:
            s.machine.act(trip.order_id, "collected")
        elif trip.state == m.NEEDS_HELP:
            s.machine.retry_docking()
        return trip.state == m.DOCKED and not s.log.in_line()
    assert s.run(seconds, until=step), f"never finished; in {s.state} with {s.log.in_line()}"


@pytest.mark.parametrize("away", [0.25, 5, 40])
@pytest.mark.parametrize("state", m.STATES)
def test_killed_in_every_state(s, state, away):
    other = None
    if state == m.DOCKED:
        order_id = arrive(s)
        s.until(m.DOCKED)
        expected = o.NOT_COLLECTED
    elif state == m.WAITING_FOR_LOAD:
        order_id, other = s.order(105), s.order(106)
        expected = o.DELIVERED
    elif state == m.NEEDS_HELP:
        s.robot.script["dock"] = ["fail"] * 9
        order_id = arrive(s)
        s.machine.act(order_id, "collected")
        s.until(state)
        s.robot.script.clear()
        expected = o.DELIVERED
    else:
        order_id = s.send()
        expected = o.NOT_COLLECTED if state in (m.RETURNING, m.DOCKING) else o.DELIVERED
        s.until(state)
    s.run(0.5)
    s.restart(away)
    s.run(0.5)
    if state == m.NEEDS_HELP:
        s.run(300)
        assert s.state == m.NEEDS_HELP
    finish(s)
    assert s.status(order_id) == expected
    assert other is None or s.status(other) == o.DELIVERED
    assert s.robot.charging


@pytest.mark.parametrize("state", m.STATES)
def test_the_whole_simulation_restarts(s, state):
    """The robot is back in its dock, whatever the log says."""
    if state == m.NEEDS_HELP:
        s.robot.script["dock"] = ["fail"] * 4
        s.machine.act(arrive(s), "collected")
    elif state == m.WAITING_FOR_LOAD:
        s.order()
    elif state != m.DOCKED:
        s.send()
    s.until(state)
    s.kill()
    s.robot = Robot()
    s.start()
    finish(s)
    assert not [order for order in s.log.for_staff() if order.status not in (o.NOT_COLLECTED,)]


@pytest.mark.parametrize("state", [m.UNDOCKING, m.TRAVELLING, m.VERIFYING, m.WAITING_FOR_PICKUP, m.RETURNING, m.DOCKING])
def test_someone_puts_the_robot_back_in_its_dock(s, state):
    """In the middle of a trip, without telling the service. Whatever it was doing never answers."""
    order_id = s.send()
    s.until(state)
    s.run(0.5)
    s.robot.going.clear()
    s.robot.pose, s.robot.charging = PLACES.docked, True
    if state not in (m.RETURNING, m.DOCKING):
        s.run(1)
        finish(s)
    s.until(m.DOCKED)
    assert s.robot.charging and not s.log.order(order_id).open
    assert s.status(order_id) == (o.NOT_COLLECTED if state in (m.RETURNING, m.DOCKING) else o.DELIVERED)


def test_put_back_in_its_dock_while_it_waits_at_a_door(s):
    """The guest may not go on reading that it is at the door. It goes there again, and they get the whole time."""
    order_id = arrive(s)
    s.run(100)
    s.robot.pose, s.robot.charging = PLACES.docked, True
    s.run(1)
    assert s.status(order_id) == o.ON_THE_WAY and s.state == m.UNDOCKING
    assert refused(s.machine.act, order_id, "collected") == "not_allowed_now"
    reads = s.robot.count("verify")
    s.until(m.WAITING_FOR_PICKUP)
    assert s.robot.count("verify") == reads + 1
    assert s.machine.view()["pickup_seconds_left"] == pytest.approx(RULES.pickup_timeout_s, abs=1)
    s.machine.act(order_id, "collected")
    assert s.status(order_id) == o.DELIVERED


@pytest.mark.parametrize("state", m.STATES)
def test_the_room_is_gone_from_the_floor_plan(s, state):
    """The rooms are numbered anew overnight. Whatever the log says about room 105, the service starts and goes on."""
    if state == m.NEEDS_HELP:
        s.robot.script["dock"] = ["fail"] * (RULES.docking_retries + 1)
    order_id = s.order(105)
    s.run(1)
    if state not in (m.DOCKED, m.WAITING_FOR_LOAD):
        s.machine.act(order_id, "loaded")
        s.until(m.WAITING_FOR_PICKUP if state in (m.RETURNING, m.DOCKING, m.NEEDS_HELP) else state)
    elif state == m.DOCKED:             # another order is being loaded, and this one only waits
        s.machine.act(order_id, "cancel")
        s.order(101)
        order_id = s.order(105)
    if state in (m.RETURNING, m.DOCKING, m.NEEDS_HELP):
        s.run(RULES.pickup_timeout_s + 1)
        s.until(state)
    was_open, on_board = s.log.order(order_id).open, s.machine.trip.bay
    s.kill()
    s.start(replace(PLACES, **{name: {n: v for n, v in getattr(PLACES, name).items() if n != 105} for name in ("stops", "tags")}))
    assert s.machine.view()["state"] and s.status(order_id) == (o.NEEDS_STAFF if was_open else o.NOT_COLLECTED)
    later = s.order(102)
    finish(s)
    assert s.status(later) == o.DELIVERED and refused(s.machine.submit, 105, [{"id": "slippers", "count": 1}]) == "not_found"
    assert order_id in [order.id for order in s.log.for_staff()]
    assert on_board in ("", order_id)
    s.machine.act(order_id, "clear")
    assert s.machine.trip.bay == "" and s.log.for_staff() == []


@pytest.mark.parametrize("state", [m.TRAVELLING, m.VERIFYING, m.WAITING_FOR_PICKUP])
def test_after_a_restart_the_tag_is_read_again(s, state):
    """The log and the position both say "at room 105", but another room's tag is in front of the camera."""
    order_id = s.send(105)
    s.until(state)
    s.kill()
    told, reads = len(s.log_rows(order_id)), s.robot.count("verify")
    s.robot.tags[105] = 103
    s.start()
    assert s.status(order_id) != o.ARRIVED, "still announced before anything was checked"
    s.until(m.DOCKED)
    assert o.ARRIVED not in s.log_rows(order_id)[told:]
    assert s.status(order_id) == o.NEEDS_STAFF and s.robot.count("verify") - reads >= RULES.verify_attempts


def test_countdown_goes_on_after_a_restart(s):
    order_id = arrive(s)
    s.run(60)
    s.restart(away=10)
    s.until(m.WAITING_FOR_PICKUP)
    assert s.machine.view()["pickup_seconds_left"] == pytest.approx(RULES.pickup_timeout_s - 70, abs=2)
    s.run(20)
    s.restart(away=100)                 # longer than was left: the guest still gets a moment
    s.until(m.WAITING_FOR_PICKUP)
    assert s.machine.view()["pickup_seconds_left"] == pytest.approx(RULES.pickup_grace_s, abs=2)
    s.machine.act(order_id, "collected")
    assert s.status(order_id) == o.DELIVERED


def test_requests_while_starting_up(s):
    order_id = arrive(s)
    s.kill()
    s.robot.charging = s.robot.pose = None        # nothing heard from the robot yet
    s.start()
    s.run(30)
    assert s.machine.starting and s.state == m.VERIFYING
    s.machine.act(order_id, "collected")
    later = s.order(101)
    assert s.status(order_id) == o.DELIVERED and s.status(later) == o.RECEIVED
    s.robot.charging, s.robot.pose = False, PLACES.stops[105]
    s.until(m.WAITING_FOR_LOAD)
    assert s.machine.trip.order_id == later


def test_collected_while_the_tag_is_read_again(s):
    order_id = arrive(s)
    s.robot.script["verify"] = ["hang"]
    s.restart()
    s.run(5)
    assert s.state == m.VERIFYING and s.status(order_id) == o.ON_THE_WAY
    s.machine.act(order_id, "collected")
    assert s.status(order_id) == o.DELIVERED
    s.until(m.DOCKED)
    # But not on a trip that has never been announced.
    order_id = s.send(101)
    s.until(m.VERIFYING)
    assert refused(s.machine.act, order_id, "collected") == "not_allowed_now"


def test_position_never_comes_back(s):
    order_id = s.send()
    s.until(m.TRAVELLING)
    s.kill()
    s.robot.charging, s.robot.pose = False, None
    s.start()
    s.until(m.NEEDS_HELP)
    assert s.status(order_id) == o.NEEDS_STAFF


def test_undocking_was_cut_short(s):
    order_id = s.send()
    s.kill()
    s.robot.charging, s.robot.pose = False, Pose(PLACES.docked.x + 0.1, PLACES.docked.y, PLACES.docked.yaw)
    s.start()
    s.until(m.WAITING_FOR_PICKUP)
    assert s.status(order_id) == o.ARRIVED and s.robot.count("undock") == 1


class Trap:
    """Kills the program at the n-th write, just before or just after it reaches the disk."""

    def __init__(self, log, at, after):
        self.log, self.left, self.after, self.real = log, at, after, (log.add, log.save)
        log.add, log.save = self._wrap(log.add), self._wrap(log.save)

    def _wrap(self, write):
        def wrapped(*args, **kwargs):
            self.left -= 1
            if self.left == 0 and not self.after:
                raise Killed
            result = write(*args, **kwargs)
            if self.left == 0:
                raise Killed
            return result
        return wrapped


def busy_hour(s):
    """Three orders with trouble on the way, so that almost every kind of write happens."""
    s.robot.script.update(verify=["wrong", "ok", "none", "none", "none"], undock=["lie"], dock=["fail"], drive=["fail"])
    placed = [s.order(103), s.order(107)]
    s.machine.act(s.order(102), "cancel")
    finish(s)
    placed.append(s.order(101))
    finish(s)
    return placed


@pytest.mark.parametrize("after", [False, True])
def test_killed_at_every_single_write(tmp_path, after):
    kills = 0
    for at in range(1, 200):
        s = Service(tmp_path / f"{after}_{at}")
        s.until(m.DOCKED)
        trap = Trap(s.log, at, after)
        try:
            busy_hour(s)
            assert trap.left > 0
            break
        except Killed:
            kills += 1
        before = {order.id: order.status for order in s.log._orders()}
        s.restart()
        for order_id, status in before.items():
            assert s.log.order(order_id) is not None
        finish(s)
        for order_id, status in before.items():
            now = s.status(order_id)
            assert now in (o.DELIVERED, o.NOT_COLLECTED, o.NEEDS_STAFF, o.CANCELLED)
            if status not in o.OPEN:
                assert now == status        # an ending is never taken back
        assert s.robot.charging and s.state == m.DOCKED
    assert kills > 35, kills


# ---------------------------------------------------------------- anything at any time

@pytest.mark.parametrize("seed", range(150))
def test_random_hours(tmp_path, seed):
    """Random orders, faults, kills and buttons. Whatever happens, orders end and Wren gets home once faults stop."""
    rng = random.Random(seed)
    s = Service(tmp_path, replace(RULES, pickup_timeout_s=30))
    s.robot.time = lambda action: rng.uniform(0.1, 20)
    ways = ["ok"] * rng.choice([1, 4, 12]) + ["fail", "reject", "hang", "deaf", "lie", "wrong", "none"]
    placed, ended, looked_at = [], {}, [None]

    def look():
        if s.machine.trip is looked_at[0]:
            return
        looked_at[0] = s.machine.trip
        for order_id in placed:
            order = s.log.order(order_id)
            assert order is not None, "an order was lost"
            if order_id in ended:
                assert order.status == ended[order_id], "an ending was taken back"
            elif not order.open:
                ended[order_id] = order.status
        serving = [order for order in s.log.in_line() if order.status != o.RECEIVED]
        assert len(serving) <= 1
        trip = s.machine.trip
        for order in serving:
            assert trip.order_id == order.id
            if order.status == o.ARRIVED and not s.machine.starting:
                assert trip.state == m.WAITING_FOR_PICKUP
                assert s.robot.last_read == (order.room, PLACES.tags[order.room]), "announced without the right tag"
        if trip.bay:
            assert s.log.order(trip.bay).status not in (o.RECEIVED, o.BEING_PREPARED, o.DELIVERED, o.CANCELLED)

    for _ in range(300):
        for action in ("drive", "verify", "dock", "undock", "relocalise"):
            s.robot.script[action] = [rng.choice(ways)]
        choice = rng.random()
        try:
            if choice < 0.25:
                placed.append(s.order(rng.choice(sorted(PLACES.stops))))
            elif choice < 0.65 and placed:
                target = s.machine.trip.order_id if s.machine.trip.order_id and rng.random() < 0.7 else rng.choice(placed)
                s.machine.act(target, rng.choice(["loaded", "loaded", "loaded", "collected", "cancel", "clear"]))
            elif choice < 0.72:
                s.machine.retry_docking()
            elif choice < 0.78:
                s.restart(rng.uniform(0.25, 40))
        except Refused:
            pass
        looked_at[0] = None
        look()
        s.run(rng.uniform(0.25, 40), until=look)
    s.robot.script.clear()
    s.robot.time = lambda action: 2.0
    finish(s, 20000)
    look()
    assert s.robot.charging and set(placed) == set(ended)
