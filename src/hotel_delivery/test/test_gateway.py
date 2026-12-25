"""The web gateway over real HTTP and real sockets, with a pretend manager behind it instead of ROS."""
import asyncio
import http.client
import json
import socket
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import websockets

sys.path.insert(0, str(Path(__file__).parent))
from pretend import RULES, Service, layout, m, service  # noqa: E402

from hotel_delivery import gateway  # noqa: E402
from hotel_delivery.access import TRIES, TRIES_OF_ALL, Access, Attempts, StaffSessions  # noqa: E402
from hotel_delivery.order_log import OrderReader  # noqa: E402
from hotel_delivery.orders import Refused  # noqa: E402

ROOMS = sorted(layout()["rooms"])


class Backend:
    """The real state machine, stepped inside the server's own loop."""

    def __init__(self, data):
        self.data, self.answering, self.service = data, True, None

    def listen(self, nudge):
        self.service, self.loop = Service(self.data), asyncio.get_running_loop()
        self.service.until(m.DOCKED)
        changed = self.service._changed
        self.service.machine._changed = lambda: (changed(), nudge())

    def robot(self):
        view, pose = self.service.machine.view(), self.service.robot.pose
        return {"x": pose.x, "y": pose.y, "yaw": pose.yaw, "battery_percent": 87.4, **view}

    def _check(self):
        if not self.answering:
            raise Refused("robot_unavailable", "Wren cannot take requests at the moment.")

    async def submit(self, room, items):
        self._check()
        return self.service.machine.submit(room, items).id

    async def act(self, order_id, action):
        self._check()
        self.service.machine.act(order_id, action)

    async def act_on_robot(self, action):
        self._check()
        self.service.machine.retry_docking()

    def until(self, state):
        """Called from the test: lets robot time pass."""
        async def go():
            self.service.until(state)
        asyncio.run_coroutine_threadsafe(go(), self.loop).result(10)


class Web:
    def __init__(self, folder):
        self.folder = folder
        self.dist = folder / "dist"
        self.access = Access(folder / "access.local.yaml", ROOMS)
        self.backend = Backend(folder)
        self.now = [0.0]
        self.sessions = StaffSessions(folder, self.access.passcode_mark())
        self.app = gateway.make_app(self.backend, OrderReader(folder), self.access, self.sessions,
                                    Attempts(lambda: self.now[0]), service(), layout(), self.dist)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.server = gateway.make_server(self.app, self.port, ping=1.0)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        while not self.server.started:
            time.sleep(0.01)

    def key(self, room):
        return self.access._keys[room]

    def call(self, method, path, body=None, room=None, key=None, cookie=None, raw=None):
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if room is not None:
            headers.update({"X-Room": str(room), "X-Room-Key": self.key(room) if key is None else key})
        if cookie:
            headers["Cookie"] = cookie
        link.request(method, path, raw if raw is not None else json.dumps(body) if body is not None else None, headers)
        answer = link.getresponse()
        data = answer.read()
        link.close()
        self.headers = {k.lower(): v for k, v in answer.getheaders()}
        if "json" in self.headers.get("content-type", ""):
            data = json.loads(data)
        return answer.status, data

    def sign_in(self):
        status, _ = self.call("POST", "/api/staff/login", {"passcode": self.access.passcode})
        assert status == 200
        return self.headers["set-cookie"].split(";")[0]

    def order(self, room, items=(("water_still", 1),)):
        return self.call("POST", "/api/orders", {"items": [{"id": n, "count": c} for n, c in items]}, room=room)

    def socket(self, path, cookie=None):
        extra = {"Cookie": cookie} if cookie else {}
        name = "additional_headers" if int(websockets.__version__.split(".")[0]) >= 14 else "extra_headers"
        return websockets.connect(f"ws://127.0.0.1:{self.port}{path}", **{name: extra})

    def room_socket(self, room, key=None):
        return self.socket(f"/ws/room?room={room}&key={self.key(room) if key is None else key}")


@pytest.fixture
def web(tmp_path):
    web = Web(tmp_path)
    yield web
    web.server.should_exit = True
    web.thread.join(10)


def is_refusal(answer, status, code):
    assert answer[0] == status, answer
    assert set(answer[1]) == {"error", "message"} and answer[1]["error"] == code, answer
    assert answer[1]["message"].endswith(".")
    return True


async def newest(ws, want=lambda message: True, seconds=5):
    async def look():
        while True:
            message = json.loads(await ws.recv())
            if want(message):
                return message
    return await asyncio.wait_for(look(), seconds)


async def closed_with(ws, seconds=5):
    """The code the server closed with. A socket that stays open is a failure, however much it says."""
    try:
        async with asyncio.timeout(seconds):
            while True:
                await ws.recv()
    except websockets.ConnectionClosed as end:
        return end.rcvd.code if end.rcvd else 1006


# ---------------------------------------------------------------- who may do what

GUEST_CALLS = [("GET", "/api/menu"), ("GET", "/api/map"), ("GET", "/api/orders/current"), ("POST", "/api/orders"),
               ("POST", "/api/orders/x/collected"), ("POST", "/api/orders/x/cancel")]
STAFF_CALLS = [("GET", "/api/staff/orders"), ("POST", "/api/staff/orders/x/loaded"), ("POST", "/api/staff/orders/x/cancel"),
               ("POST", "/api/staff/orders/x/clear"), ("POST", "/api/staff/robot/retry_docking")]


def test_every_guest_call_needs_the_right_key(web):
    for method, path in GUEST_CALLS:
        is_refusal(web.call(method, path, {}), 403, "bad_key")
        for room, key in ((105, ""), (105, "wrong"), (105, web.key(106)), (999, "wrong"), ("abc", "x"), ("-105", web.key(105)),
                          ("105 ", "x"), ("1" * 5000, "x")):
            is_refusal(web.call(method, path, {}, room=room, key=key), 403, "bad_key")


def test_every_staff_call_needs_the_cookie(web):
    for method, path in STAFF_CALLS:
        is_refusal(web.call(method, path, {}), 401, "not_signed_in")
        is_refusal(web.call(method, path, {}, room=105), 401, "not_signed_in")
        is_refusal(web.call(method, path, {}, cookie="hotel_staff=made-up"), 401, "not_signed_in")
    cookie = web.sign_in()
    assert "HttpOnly" in web.headers["set-cookie"] and "samesite=strict" in web.headers["set-cookie"].lower()
    assert web.call("GET", "/api/staff/orders", cookie=cookie) == (200, {"orders": []})
    assert web.call("GET", "/api/menu", cookie=cookie)[0] == 200
    is_refusal(web.call("GET", "/api/orders/current", cookie=cookie), 403, "bad_key")
    assert web.call("POST", "/api/staff/logout", cookie=cookie)[0] == 200
    is_refusal(web.call("GET", "/api/staff/orders", cookie=cookie), 401, "not_signed_in")


def test_passcode_guessing_is_slowed_down(web):
    wrong = "000000" if web.access.passcode != "000000" else "111111"
    for body in ({"passcode": wrong}, {"passcode": ""}, {}, {"passcode": 123456}, {"passcode": ["x"]}):
        is_refusal(web.call("POST", "/api/staff/login", body), 403, "bad_key")
    for passcode in (wrong, web.access.passcode):
        is_refusal(web.call("POST", "/api/staff/login", {"passcode": passcode}), 429, "too_many_attempts")
        assert 0 < int(web.headers["retry-after"]) <= 30
    web.now[0] += 31
    web.sign_in()
    for _ in range(4):                  # a success starts the count again
        web.call("POST", "/api/staff/login", {"passcode": wrong})
    web.sign_in()


async def together(web, path, bodies, **headers):
    """One connection for each body. All send their headers first, and the bodies only when every connection is waiting."""
    go, waiting = asyncio.Event(), []
    more = "".join(f"{name.replace('_', '-')}: {value}\r\n" for name, value in headers.items())

    async def one(body):
        body = json.dumps(body).encode()
        read, write = await asyncio.open_connection("127.0.0.1", web.port)
        write.write(f"POST {path} HTTP/1.1\r\nHost: x\r\nConnection: close\r\n{more}Content-Length: {len(body)}\r\n\r\n".encode())
        await write.drain()
        waiting.append(1)
        await go.wait()
        write.write(body)
        await write.drain()
        answer = await read.read()
        write.close()
        return int(answer.split()[1])
    tasks = [asyncio.create_task(one(body)) for body in bodies]
    while len(waiting) < len(tasks):
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.3)            # so that the gateway has read all the headers
    go.set()
    return await asyncio.wait_for(asyncio.gather(*tasks), 20)


def test_passcodes_guessed_at_the_same_moment_are_counted_too(web):
    right = web.access.passcode
    wrong = [f"{n:06d}" for n in range(121) if f"{n:06d}" != right][:120]
    answers = asyncio.run(together(web, "/api/staff/login", [{"passcode": code} for code in [*wrong, right]]))
    assert answers.count(403) <= TRIES and answers.count(429) >= len(wrong) - TRIES, "too many guesses were judged"
    is_refusal(web.call("POST", "/api/staff/login", {"passcode": right}), 429, "too_many_attempts")
    web.now[0] += 31
    web.sign_in()


def test_guessing_from_many_addresses():
    now = [0.0]
    tries = Attempts(lambda: now[0])
    judged = 0
    for n in range(200):                # one device that takes a new address for every guess
        if not tries.wait(f"10.0.0.{n}"):
            judged += 1
            tries.failed(f"10.0.0.{n}")
    assert judged == TRIES_OF_ALL and 0 < tries.wait("192.168.1.5") <= 30
    now[0] += 31
    assert tries.wait("10.0.0.1") == tries.wait("192.168.1.5") == 0
    for n in range(60):                 # ordinary mistakes, now and then, never keep anyone waiting
        tries.failed(f"10.0.1.{n}")
        now[0] += 40
        assert tries.wait("192.168.1.5") == 0


def test_room_keys_cannot_be_guessed(web):
    """There is no limit on tries here, because no number of them helps: 128 random bits, checked before the body is read."""
    assert len(set(web.access._keys.values())) == len(ROOMS) and all(len(key) >= 22 for key in web.access._keys.values())
    bodies = [{"items": [{"id": "water_still", "count": 1}]}] * 60
    assert asyncio.run(together(web, "/api/orders", bodies, X_Room=105, X_Room_Key=web.key(106))) == [403] * 60
    assert web.call("GET", "/api/orders/current", room=105) == (200, {"order": None})
    # The right key, sixty times at once, is still one order.
    answers = asyncio.run(together(web, "/api/orders", bodies, X_Room=105, X_Room_Key=web.key(105)))
    assert sorted(answers) == [200] + [409] * 59


def test_the_next_guest_does_not_see_the_last_order(web):
    cookie, log = web.sign_in(), lambda: web.backend.service.log
    seen = lambda: (web.call("GET", "/api/orders/current", room=105)[1]["order"] or {}).get("status")

    async def pushed():
        async with web.room_socket(105) as ws:
            return ((await newest(ws))["order"] or {}).get("status")

    def later(minutes):
        """As if everything about these orders had happened that long ago."""
        async def go():
            at = datetime.now(timezone.utc) - timedelta(minutes=minutes)
            log().db.execute("UPDATE history SET at = ?", (at.isoformat(timespec="seconds"),))
        asyncio.run_coroutine_threadsafe(go(), web.backend.loop).result(5)

    def ends(ending):
        order_id = web.order(105)[1]["order"]["id"]
        assert seen() == "being_prepared", "a new order takes the place of the last one at once"
        if ending == "cancelled":
            web.call("POST", f"/api/orders/{order_id}/cancel", room=105)
            return order_id
        web.call("POST", f"/api/staff/orders/{order_id}/loaded", cookie=cookie)
        web.backend.until(m.WAITING_FOR_PICKUP)
        if ending == "delivered":
            web.call("POST", f"/api/orders/{order_id}/collected", room=105)
        web.backend.until(m.DOCKED)
        return order_id

    for ending in ("cancelled", "delivered", "not_collected"):
        order_id = ends(ending)
        if ending == "not_collected":
            later(600)
            assert seen() == ending, "it stays until staff have seen to it"
            assert web.call("POST", f"/api/staff/orders/{order_id}/clear", cookie=cookie)[0] == 200
        for minutes, status in ((0, ending), (9.8, ending), (10.1, None), (24 * 60, None), (-60, None)):
            later(minutes)
            assert (seen(), asyncio.run(pushed())) == (status, status), f"{ending}, {minutes} minutes later"
        is_refusal(web.call("POST", f"/api/orders/{order_id}/collected", room=105), 404, "not_found")


def test_a_room_cannot_see_or_touch_another_rooms_order(web):
    status, answer = web.order(105, (("towel_bath", 2),))
    order_id = answer["order"]["id"]
    assert status == 200 and answer["order"]["room"] == 105
    assert web.call("GET", "/api/orders/current", room=106) == (200, {"order": None})
    for action in ("cancel", "collected"):
        theirs = web.call("POST", f"/api/orders/{order_id}/{action}", room=106)
        assert theirs == web.call("POST", f"/api/orders/00000000/{action}", room=106)      # no hint that it exists
        is_refusal(theirs, 404, "not_found")
    is_refusal(web.call("POST", f"/api/orders/{order_id}/loaded", room=105), 404, "not_found")
    assert web.call("GET", "/api/orders/current", room=105)[1]["order"]["status"] == "being_prepared"

    async def listen():
        async with web.room_socket(106) as ws:
            return [await newest(ws) for _ in range(8)]
    for state in (m.WAITING_FOR_LOAD, m.TRAVELLING, m.WAITING_FOR_PICKUP):
        if state == m.TRAVELLING:
            web.call("POST", f"/api/staff/orders/{order_id}/loaded", cookie=web.sign_in())
        web.backend.until(state)
        for message in asyncio.run(listen()):
            assert set(message) == {"type", "order", "robot", "distance_remaining", "eta_s", "pickup_seconds_left"}
            assert set(message["robot"]) == {"x", "y", "yaw", "state"} and message["order"] is None
            assert message["distance_remaining"] is message["eta_s"] is message["pickup_seconds_left"] is None
            assert order_id not in json.dumps(message) and "105" not in json.dumps(message)


def test_sockets_are_checked(web):
    async def run():
        for path in ("/ws/room", "/ws/room?room=105", f"/ws/room?room=105&key={web.key(106)}", "/ws/room?room=x&key=y"):
            async with web.socket(path) as ws:
                assert await closed_with(ws) == 4403
        for cookie in (None, "hotel_staff=made-up"):
            async with web.socket("/ws/staff", cookie) as ws:
                assert await closed_with(ws) == 4401
        cookie = web.sign_in()
        async with web.socket("/ws/staff", cookie) as ws:
            assert (await newest(ws))["type"] == "state"
            await asyncio.to_thread(web.call, "POST", "/api/staff/logout", None, None, None, cookie)
            assert await closed_with(ws) == 4401
    asyncio.run(run())


# ---------------------------------------------------------------- shapes

def test_menu_and_map(web):
    _, menu = web.call("GET", "/api/menu", room=101)
    assert set(menu) == {"hotel_name", "robot_name", "max_items_per_order", "pickup_timeout_s", "items"}
    assert [set(item) for item in menu["items"]] == [{"id", "name", "detail", "max"}] * len(RULES.menu)
    assert web.headers["cache-control"] == "no-store" and web.headers["referrer-policy"] == "no-referrer"
    _, plan = web.call("GET", "/api/map", room=101)
    assert set(plan) == {"outline", "rooms", "dock", "solids"}
    assert [r["number"] for r in plan["rooms"]] == ROOMS
    assert set(plan["rooms"][0]) == {"number", "wall", "door", "stop"} and set(plan["dock"]) == {"x", "y", "yaw"}
    assert set(plan["rooms"][0]["stop"]) == {"x", "y", "yaw"} and set(plan["rooms"][0]["door"]) == {"x", "y"}
    assert set(plan["solids"][0]) == {"name", "x0", "x1", "y0", "y1"}


def test_refused_orders(web):
    post = lambda **body: web.call("POST", "/api/orders", room=105, **body)
    for raw in ("", "nonsense", "[]", "null", '{"items": 5}', '{"items": [5]}', '{"items": [{"id": "water_still"}]}',
                '{"items": [{"id": "water_still", "count": 1.5}]}', '{"items": [{"id": "water_still", "count": -1}]}', "[" * 9000):
        is_refusal(post(raw=raw), 400, "empty_order")
    is_refusal(post(body={"items": [{"id": "champagne", "count": 1}]}), 400, "unknown_item")
    is_refusal(post(body={"items": [{"id": ["x"], "count": 1}]}), 400, "unknown_item")
    is_refusal(post(body={"items": [{"id": "water_still", "count": 10 ** 9}]}), 400, "too_many_items")
    is_refusal(post(raw="x" * 100_000), 400, "too_many_items")
    assert web.order(105)[0] == 200
    is_refusal(web.order(105), 409, "open_order_exists")
    order_id = web.call("GET", "/api/orders/current", room=105)[1]["order"]["id"]
    is_refusal(web.call("POST", f"/api/orders/{order_id}/collected", room=105), 409, "not_allowed_now")
    is_refusal(web.call("GET", "/api/nothing", room=105), 404, "not_found")
    is_refusal(web.call("DELETE", "/api/orders", room=105), 405, "not_found")
    web.backend.answering = False
    is_refusal(web.order(106), 503, "robot_unavailable")


def test_one_order_from_start_to_end(web):
    """What a guest page and a staff page receive, step by step."""
    async def run():
        call = lambda *args, **kwargs: asyncio.to_thread(web.call, *args, **kwargs)
        cookie = web.sign_in()
        async with web.room_socket(105) as guest, web.room_socket(106) as other, web.socket("/ws/staff", cookie) as staff:
            assert (await newest(guest))["order"] is None
            order = (await asyncio.to_thread(web.order, 105, (("water_still", 2), ("slippers", 1))))[1]["order"]
            assert set(order) == {"id", "room", "items", "status", "placed_at", "ahead", "open"}
            assert order["items"] == [{"id": "water_still", "name": "Still water", "count": 2},
                                      {"id": "slippers", "name": "Slippers", "count": 1}]
            assert order["open"] and order["ahead"] == 0
            behind = (await asyncio.to_thread(web.order, 106))[1]["order"]
            assert behind["ahead"] == 1 and behind["status"] == "received"
            seen = await newest(staff, lambda s: len(s["orders"]) == 2)
            assert set(seen["robot"]) == {"x", "y", "yaw", "state", "room", "order_id", "distance_remaining", "eta_s",
                                          "pickup_seconds_left", "battery_percent", "detail"}
            assert seen["robot"]["order_id"] == order["id"] and seen["robot"]["battery_percent"] == 87
            status, answer = await call("POST", f"/api/staff/orders/{order['id']}/loaded", cookie=cookie)
            assert status == 200 and answer["order"]["status"] == "on_the_way"
            seen = await newest(guest, lambda s: s["robot"]["state"] == m.UNDOCKING)
            assert seen["order"]["status"] == "on_the_way" and seen["eta_s"] > 10 and seen["distance_remaining"] > 10
            assert seen["pickup_seconds_left"] is None
            await asyncio.to_thread(web.backend.until, m.WAITING_FOR_PICKUP)
            seen = await newest(guest, lambda s: s["order"]["status"] == "arrived")
            assert seen["pickup_seconds_left"] == pytest.approx(RULES.pickup_timeout_s, abs=1)
            assert seen["distance_remaining"] is None
            assert (await call("POST", f"/api/orders/{order['id']}/collected", room=105))[0] == 200
            seen = await newest(guest, lambda s: s["order"]["status"] == "delivered")
            assert not seen["order"]["open"] and seen["pickup_seconds_left"] is None
            seen = await newest(other, lambda s: s["order"] and s["order"]["ahead"] == 0)
            assert seen["order"]["status"] in ("received", "being_prepared")
            assert [o["id"] for o in (await newest(staff, lambda s: len(s["orders"]) == 1))["orders"]] == [behind["id"]]
    asyncio.run(run())


# ---------------------------------------------------------------- live updates

def test_five_times_a_second_and_at_once_on_a_change(web):
    async def run():
        async with web.room_socket(105) as ws:
            await newest(ws)
            begin, count = time.monotonic(), 0
            while time.monotonic() - begin < 3:
                await ws.recv()
                count += 1
            assert 4.5 <= count / 3 <= 5.5
            delays = []
            for _ in range(5):
                begin = time.monotonic()
                answer = asyncio.create_task(asyncio.to_thread(web.order, 105))
                await newest(ws, lambda s: s["order"] and s["order"]["open"])
                delays.append(time.monotonic() - begin)
                order_id = (await answer)[1]["order"]["id"]
                await asyncio.to_thread(web.call, "POST", f"/api/orders/{order_id}/cancel", None, 105)
                await newest(ws, lambda s: not s["order"]["open"])
            assert max(delays) < 0.15, delays
    asyncio.run(run())


def test_live_updates_survive_a_log_that_cannot_be_read(web, capfd):
    reader = web.app.state.live.reader
    web.order(105)

    def unreadable(*_):
        raise sqlite3.DatabaseError("database disk image is malformed")

    async def count(ws, seconds):
        begin, messages = time.monotonic(), 0
        while (left := begin + seconds - time.monotonic()) > 0:
            try:
                await asyncio.wait_for(ws.recv(), left)
                messages += 1
            except asyncio.TimeoutError:
                break
        return messages

    async def run():
        async with web.room_socket(105) as ws:
            assert await count(ws, 1) >= 4
            reader.latest = unreadable
            assert await count(ws, 1.5) <= 1
            del reader.latest
            assert await count(ws, 2) >= 8, "nothing came any more on the open socket"
        async with web.room_socket(105) as ws:
            assert await count(ws, 1) >= 4
    asyncio.run(run())
    said = capfd.readouterr().err
    assert said.count("malformed") == 1 and said.count("work again") == 1, said


def dead_socket(web, room):
    """Says hello like a browser, then never reads or answers again."""
    s = socket.create_connection(("127.0.0.1", web.port))
    s.sendall((f"GET /ws/room?room={room}&key={web.key(room)} HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    return s


def test_dead_sockets_do_not_hold_up_others(web):
    dead = [dead_socket(web, room) for room in ROOMS * 5]
    live = web.app.state.live

    async def run():
        async with web.room_socket(105) as ws:
            await newest(ws)
            assert len(live.listeners) > 30
            gaps, begin = [], time.monotonic()
            last = begin
            while len(live.listeners) > 1 and last - begin < 30:
                await ws.recv()
                gaps.append(time.monotonic() - last)
                last = time.monotonic()
            print(f"{len(dead)} dead sockets given up after {last - begin:.1f} s, longest gap {max(gaps):.3f} s")
            assert max(gaps) < 0.35, max(gaps)
            assert len(live.listeners) == 1         # the dead ones were given up in the meantime
    asyncio.run(run())
    for s in dead:
        s.close()


def test_a_socket_that_stops_taking_messages_is_dropped(monkeypatch):
    monkeypatch.setattr(gateway, "SEND_LIMIT", 0.2)

    class Socket:
        def __init__(self, stuck):
            self.stuck, self.got = stuck, 0

        async def send_text(self, _):
            if self.stuck and self.got:
                await asyncio.sleep(3600)
            self.got += 1

        async def receive(self):
            await asyncio.sleep(3600)

        async def close(self, code):
            if self.stuck:
                await asyncio.sleep(3600)

    async def run():
        live = gateway.Live(None, None, None, {})
        live.robot, live.message = lambda: {}, lambda room, robot: "{}"
        good, bad = Socket(False), Socket(True)
        tasks = [asyncio.create_task(live.serve(s, 105)) for s in (good, bad)]
        for _ in range(40):
            await asyncio.sleep(0.02)
            live.tell_all()
        assert good.got > 35 and bad.got == 1
        assert {listener.socket for listener in live.listeners} == {good}
        await asyncio.sleep(0.3)
        assert tasks[1].done()
        tasks[0].cancel()
    asyncio.run(run())


# ---------------------------------------------------------------- pages

def test_pages(web):
    assert web.call("GET", "/room/105")[0] == 503        # not built yet; everything else works
    (web.dist / "assets").mkdir(parents=True)
    (web.dist / "index.html").write_text("<p>page")
    (web.dist / "assets" / "app-1a2b.js").write_text("code")
    (web.dist / "icon.svg").write_text("<svg/>")
    (web.folder / "secret.txt").write_text("secret")
    (web.dist / "way_out.txt").symlink_to(web.folder / "secret.txt")
    for path in ("/room/105", "/room/105?key=wrong", "/room/999", "/staff"):
        assert web.call("GET", path) == (200, b"<p>page") and web.headers["cache-control"] == "no-cache"
    assert web.call("GET", "/assets/app-1a2b.js") == (200, b"code")
    assert "immutable" in web.headers["cache-control"]
    assert web.call("GET", "/icon.svg")[0] == 200 and web.headers["cache-control"] == "no-cache"
    for path in ("/assets/none.js", "/../access.local.yaml", "/%2e%2e/access.local.yaml", "/assets/../../access.local.yaml",
                 "/way_out.txt", "//etc/passwd", "/%00", "/assets", "/x" * 5000):
        is_refusal(web.call("GET", path), 404, "not_found")


# ---------------------------------------------------------------- keys and sessions

def test_access_file(tmp_path):
    path = tmp_path / "access.local.yaml"
    first = Access(path, ROOMS)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert len(first.passcode) == 6 and first.passcode.isdigit()
    assert len(set(first._keys.values())) == len(ROOMS) and all(len(k) >= 20 for k in first._keys.values())
    again = Access(path, [*ROOMS, 201])
    assert again.passcode == first.passcode and again.room("105", first._keys[105]) == 105
    assert again.room(201, again._keys[201]) == 201 and again.room(105, again._keys[201]) is None
    assert Access(path, ROOMS)._keys == again._keys
    assert [p.name for p in tmp_path.iterdir()] == ["access.local.yaml"]
    path.write_text("staff_passcode: 004200\nrooms: {101: a}\n")
    assert Access(path, [101]).passcode == "004200" and Access(path, [101]).room("101", "a") == 101


def test_many_programs_make_the_access_file_together(tmp_path):
    code = ("import sys; sys.path.insert(0, sys.argv[2]); from hotel_delivery.access import Access; "
            "a = Access(sys.argv[1], [101, 102]); print(a.passcode, a._keys)")
    runs = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path / "access.local.yaml"), str(Path(__file__).parents[1])],
                             stdout=subprocess.PIPE, text=True) for _ in range(12)]
    assert len({run.communicate()[0] for run in runs}) == 1


def test_sessions_survive_a_restart_but_not_a_new_passcode(tmp_path):
    sessions = StaffSessions(tmp_path, "mark")
    token = sessions.begin()
    assert token not in sessions.path.read_text()
    assert StaffSessions(tmp_path, "mark").valid(token) and not StaffSessions(tmp_path, "other").valid(token)
    sessions.path.write_text("damaged")
    assert not StaffSessions(tmp_path, "mark").valid(token)
