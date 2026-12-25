"""The web gateway: shapes, keys, passcode, refusals and live updates.

    tools/simrun web-api -- .venv/bin/python -m pytest tests/test_web_api.py --robot stand-in
"""
import math
import time
from datetime import datetime

import pytest
import requests
from support.people import STATUSES, Guest, Staff, accepted, refused
from support.plan import DOCK, LAYOUT, RULES, SERVICE
from support.results import at_least, at_most, exactly, true

ORDER_KEYS = {"id", "room", "items", "status", "placed_at", "ahead", "open"}
GUEST_KEYS = {"type", "order", "robot", "distance_remaining", "eta_s", "pickup_seconds_left"}
ROBOT_KEYS = {"x", "y", "yaw", "state"}
STAFF_ROBOT_KEYS = ROBOT_KEYS | {"room", "order_id", "distance_remaining", "eta_s", "pickup_seconds_left", "battery_percent", "detail"}


def order_shape(name, o):
    good = isinstance(o, dict) and set(o) == ORDER_KEYS and o["status"] in STATUSES and isinstance(o["ahead"], int) and isinstance(o["open"], bool)
    good = good and isinstance(o["room"], int) and all(set(i) == {"id", "name", "count"} for i in o["items"])
    try:
        aware = datetime.fromisoformat(o["placed_at"].replace("Z", "+00:00")).tzinfo is not None
    except (TypeError, ValueError, KeyError):
        aware = False
    return [true(f"{name}: shape of an order", good, str(sorted(o) if isinstance(o, dict) else o)), true(f"{name}: time with its zone", aware)]


def test_menu_and_map(hotel, report):
    menu, plan = (hotel.guests[105].call("GET", p).body for p in ("/api/menu", "/api/map"))
    wanted = {"hotel_name": SERVICE["hotel_name"], "robot_name": SERVICE["robot_name"], "max_items_per_order": RULES["max_items_per_order"],
              "pickup_timeout_s": RULES["pickup_timeout_s"], "items": [{k: i[k] for k in ("id", "name", "detail", "max")} for i in SERVICE["menu"]]}
    report.add(exactly("menu", menu, wanted))
    rooms = {r["number"]: r for r in plan["rooms"]}
    near = lambda a, b: all(math.isclose(a[k], b[k], abs_tol=1e-3) for k in b)
    report.add(exactly("rooms on the map", sorted(rooms), sorted(LAYOUT["rooms"])), true("dock on the map", near(plan["dock"], DOCK["docked"])),
               true("stops and doors on the map", all(near(rooms[n]["stop"], r["stop"]) and near(rooms[n]["door"], r["door"]) for n, r in LAYOUT["rooms"].items())),
               exactly("corners of the outline", len(plan["outline"]), len(LAYOUT["outline"])),
               exactly("solids on the map", len(plan["solids"]), len(LAYOUT["solids"])))
    for path in ("/api/menu", "/api/map"):
        report.add(refused(f"{path} without a key", Guest(hotel.base, "", "").call("GET", path), "bad_key"), accepted(f"{path} for staff", hotel.staff.call("GET", path)))
    report.finish()


def test_pages_are_served(hotel, report):
    for path in ("/room/105?key=wrong", "/room/105", "/staff"):
        a = requests.get(hotel.base + path, timeout=5)
        report.add(exactly(f"{path}: status", a.status_code, 200), true(f"{path}: not cached", "no-cache" in a.headers.get("Cache-Control", "")),
                   true(f"{path}: a page", "<html" in a.text.lower()))
    report.finish()


@pytest.mark.parametrize("number, key, why", [
    (105, "", "no key"), (105, "nonsense", "wrong key"), (105, 104, "another room's key"), (999, 105, "a room that does not exist"),
    ("1e2", 105, "a room that is not a number"), ("", "", "nothing at all")])
def test_a_bad_key_opens_nothing(hotel, report, number, key, why):
    key = hotel.keys[key] if isinstance(key, int) else key
    stranger = Guest(hotel.base, number, key)
    report.add(refused(f"{why}, ordering", stranger.order(water_still=1), "bad_key"),
               refused(f"{why}, looking", stranger.call("GET", "/api/orders/current"), "bad_key"))
    socket = stranger.listen()
    socket.thread.join(5)
    report.add(exactly(f"{why}, live updates end with", socket.closed, 4403), exactly(f"{why}, messages before that", len(socket.messages), 0))
    report.add(exactly("orders placed", len(hotel.staff.orders), 0))
    report.finish()


def test_another_rooms_order_is_out_of_reach(hotel, report):
    order = hotel.order(104)
    hotel.until_turn(order)
    for what in ("cancel", "collected"):
        report.add(refused(f"{what} from room 105", hotel.guests[105].tap(what, order["id"]), "not_found", "bad_key", "not_allowed_now"))
    report.add(exactly("room 104's order is untouched", hotel.guests[104].current["status"], "being_prepared"),
               true("room 105 does not see it", order["id"] not in str(hotel.guests[105].current)))
    report.finish()


@pytest.mark.parametrize("items, code", [
    ([], "empty_order"), (None, "empty_order"), ([{"id": "champagne", "count": 1}], "unknown_item"),
    ([{"id": "tea_box", "count": 2}], "too_many_items"), ([{"id": "water_still", "count": 4}, {"id": "water_sparkling", "count": 3}], "too_many_items"),
    ([{"id": "water_still", "count": 3}, {"id": "water_still", "count": 3}], "too_many_items"), ([{"id": "water_still", "count": 300}], "too_many_items"),
    ([{"id": "water_still", "count": 0}], None), ([{"id": "water_still", "count": -2}], None), ([{"id": "water_still", "count": 1.5}], None),
    ([{"id": "water_still", "count": "2"}], None), ([{"id": "water_still"}], None), ([{"count": 1}], None), (["water_still"], None), ("water", None)])
def test_orders_that_make_no_sense(hotel, report, items, code):
    a = hotel.guests[105].call("POST", "/api/orders", {"items": items})
    report.add(refused(f"{items}", a, *([code] if code else ["empty_order", "unknown_item", "too_many_items"])))
    report.add(exactly("orders placed", len(hotel.staff.orders), 0))
    report.finish()


@pytest.mark.parametrize("raw", ["", "{", "[]", "null", "\x00\xff", "[" * 20000 + "]" * 20000], ids=["nothing", "half", "list", "null", "bytes", "nested"])
def test_garbage_is_refused_politely(hotel, report, raw):
    a = hotel.guests[105].call("POST", "/api/orders", raw=raw.encode("latin-1"), headers={"Content-Type": "application/json"})
    report.add(refused(repr(raw)[:20], a, "empty_order", "unknown_item", "too_many_items"))
    report.add(exactly("orders placed", len(hotel.staff.orders), 0))
    report.finish()


def test_a_full_order_is_accepted(hotel, report):
    a = hotel.guests[105].order(water_still=4, tea_box=1, slippers=1)
    report.add(accepted("six items", a), order_shape("answer", a.order), order_shape("current", hotel.guests[105].current))
    report.add(exactly("order", {i["id"]: i["count"] for i in a.order["items"]}, {"water_still": 4, "tea_box": 1, "slippers": 1}),
               true("status", a.order["status"] in ("received", "being_prepared"), a.order["status"]), exactly("orders in front", a.order["ahead"], 0))
    report.finish()


def test_orders_that_do_not_exist(hotel, report):
    for what in ("cancel", "collected"):
        report.add(refused(f"guest: {what}", hotel.guests[105].tap(what, "nothing"), "not_found"))
    for what in ("loaded", "cancel", "clear"):
        report.add(refused(f"staff: {what}", hotel.staff.tap(what, "nothing"), "not_found"))
    report.add(refused("try docking again while all is well", hotel.staff.retry_docking(), "not_allowed_now"))
    report.finish()


def test_staff_calls_need_the_passcode(hotel, report):
    order = hotel.order(105)
    stranger, guest = Staff(hotel.base, ""), Staff(hotel.base, "")
    guest.headers = hotel.guests[105].headers
    calls = {"orders": lambda who: who.call("GET", "/api/staff/orders"), "retry": lambda who: who.retry_docking(),
             **{w: (lambda who, w=w: who.tap(w, order["id"])) for w in ("loaded", "cancel", "clear")}}
    for name, call in calls.items():
        report.add(refused(f"{name}, not signed in", call(stranger), "not_signed_in"), refused(f"{name}, with a room key", call(guest), "not_signed_in"))
    socket = stranger.listen()
    socket.thread.join(5)
    report.add(exactly("live updates end with", socket.closed, 4401))
    a = stranger.sign_in(hotel.passcode)
    report.add(accepted("the right passcode", a), true("the cookie cannot be read by scripts", "httponly" in a.headers.get("Set-Cookie", "").lower()),
               accepted("orders, signed in", calls["orders"](stranger)))
    stranger.call("POST", "/api/staff/logout")
    report.add(refused("orders, signed out", calls["orders"](stranger), "not_signed_in"),
               true("the passcode has six digits", len(hotel.passcode) == 6 and hotel.passcode.isdigit()),
               true("the order is untouched", hotel.guests[105].current["status"] in ("received", "being_prepared")))
    report.finish()


def test_live_updates(hotel, report):
    """Five in every real second, at once on any change, and only this room's own business."""
    mine, other, board = hotel.guests[105].listen(), hotel.guests[104].listen(), hotel.staff.listen()
    try:
        for one in (mine, other, board):
            assert one.until(lambda m: True), f"no live updates: closed {one.closed}, {one.refused}"
        start = time.monotonic()
        time.sleep(10)
        for name, one in (("guest", mine), ("staff", board)):
            times = [start, *[t for t, _ in one.messages if t > start]]
            report.add(at_least(f"{name}: updates a second", (len(times) - 1) / 10, 4.75), at_most(f"{name}: longest gap", max(b - a for a, b in zip(times, times[1:])), 0.5, "s"))
        before = {o["id"] for o in board.latest["orders"]} | {(mine.latest["order"] or {}).get("id")}
        order = hotel.order(105, water_still=1)
        placed = time.monotonic()
        for name, one, there in (("guest", mine, lambda m: m["order"] and m["order"]["id"] not in before), ("staff", board, lambda m: any(o["id"] not in before for o in m["orders"]))):
            one.until(there, 5)
            first = next((t for t, m in one.messages if there(m)), math.inf)
            report.add(at_most(f"{name}: a change arrives after", max(first - placed, 0), 0.15, "s"))
        hotel.send(order)
        hotel.until_status(105, "arrived")
        mine.until(lambda m: m["pickup_seconds_left"] is not None, 5)
        m, o, b = mine.latest, other.latest, board.latest
        report.add(exactly("guest: names in a message", sorted(m), sorted(GUEST_KEYS)), exactly("guest: what is told about Wren", sorted(m["robot"]), sorted(ROBOT_KEYS)))
        report.add(order_shape("guest", m["order"]), order_shape("staff", b["orders"][0]))
        report.add(exactly("staff: names in a message", sorted(b), ["orders", "robot", "type"]), exactly("staff: what is told about Wren", sorted(b["robot"]), sorted(STAFF_ROBOT_KEYS)))
        report.add(true("guest: countdown", 0 < (m["pickup_seconds_left"] or 0) <= RULES["pickup_timeout_s"], m["pickup_seconds_left"]))
        report.add(true("another room is told nothing about this order", order["id"] not in str(other.messages) and set(o) == GUEST_KEYS and set(o["robot"]) == ROBOT_KEYS))
        report.add(exactly("another room's distance, time and countdown", [o["distance_remaining"], o["eta_s"], o["pickup_seconds_left"]], [None, None, None]))
        x, y, _ = hotel.recorder.pose
        report.add(at_most("Wren on the map is off by", math.hypot(m["robot"]["x"] - x, m["robot"]["y"] - y), 0.15, "m"))
        left = [q["distance_remaining"] for _, q in mine.messages if q["order"] and q["order"]["status"] == "on_the_way" and q["distance_remaining"] is not None]
        report.add(true("the distance left goes down", len(left) > 5 and left[-1] < left[0], f"{left[:1]} to {left[-1:]}"))
    finally:
        for one in (mine, other, board):
            one.stop()
    report.finish()


def test_zz_guessing_the_passcode_is_slowed_down(hotel, report):
    """Last in this file, because it locks the staff page for half a minute."""
    thief = Staff(hotel.base, "")
    wrong = [f"{n:06d}" for n in range(8) if f"{n:06d}" != hotel.passcode]
    for n in range(5):
        report.add(refused(f"wrong passcode {n + 1}", thief.sign_in(wrong[n]), "bad_key"))
    report.add(refused("the sixth try", thief.sign_in(wrong[5]), "too_many_attempts"),
               refused("even the right one, straight after", thief.sign_in(hotel.passcode), "too_many_attempts"),
               accepted("staff who were already signed in", hotel.staff.call("GET", "/api/staff/orders")))
    time.sleep(31)
    report.add(accepted("the right one after half a minute", thief.sign_in(hotel.passcode)))
    report.finish()
