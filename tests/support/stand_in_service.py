#!/usr/bin/env python3
"""A small imitation of the delivery service: orders, states and web calls, as agreed, and nothing more.

It exists to prove the tests. Without a fault every service test must pass against it. With STAND_IN_FAULT set to one of
the names below, it makes that one mistake, and a test must notice.
"""
import asyncio
import json
import math
import os
import re
import secrets
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import rclpy
import uvicorn
import yaml
from action_msgs.msg import GoalStatus
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from hotel_interfaces.action import VerifyRoom
from hotel_interfaces.msg import Cargo, CargoItem, DeliveryState
from nav2_msgs.action import DockRobot, NavigateToPose, UndockRobot
from rclpy.action import ActionClient
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.time import Time
from sensor_msgs.msg import BatteryState
from std_srvs.srv import Trigger
from tf2_ros import Buffer, TransformListener

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support.plan import DOCK, LAYOUT, MENU, ROOMS, RULES, SERVICE  # noqa: E402
from support.recorder import LATCHED, heading  # noqa: E402

FAULTS = {
    "two_open_orders": "a room may have several open orders",
    "any_key_opens": "a room key opens every room",
    "tells_other_rooms": "a guest is sent other rooms' orders",
    "staff_page_open": "staff calls work without signing in",
    "endless_guessing": "the passcode may be tried for ever",
    "no_item_limit": "any number of items is accepted",
    "bare_errors": "refusals carry no code or sentence",
    "slow_updates": "live updates come once a second",
    "refuses_repeats": "a second tap is refused although the first one worked",
    "menu_for_all": "menu and map need no key",
    "announces_unchecked": "announces arrival without asking for the tag at all",
    "trusts_old_arrival": "after a restart at a door it does not read the tag again",
    "announces_unread": "announces arrival although the tag is wrong",
    "waits_for_ever": "never takes uncollected items back",
    "late_cancel": "an order can be cancelled on the way",
    "newest_first": "serves the newest order first",
    "empties_bay_early": "forgets returned items at the dock",
    "keeps_bay_full": "keeps showing items after they were collected",
    "sends_twice": "a second tap on Loaded sends the robot again",
    "forgets_orders": "loses the orders when it restarts",
    "announces_after_restart": "says 'arrived' when it restarts on the way",
    "never_gives_up": "waits for ever in front of a blocked corridor",
    "gives_up_at_once": "does not wait when the path is blocked",
    "silent_when_stuck": "stuck on the way home, but does not ask for help",
    "docks_in_theory": "says DOCKED although docking failed",
    "leaves_unloaded": "drives off before staff confirm",
    "forgets_failed_orders": "orders that need staff vanish from the staff page",
    "no_chime": "the arrival screen is silent",
    "shows_codes": "the page shows error codes",
    "small_buttons": "buttons are 30 px high",
    "knocks_again": "the page keeps trying after a bad key",
    "stays_quiet_offline": "the page does not say that the connection is lost",
    "fetches_font": "the page loads a font from another site",
    "ignores_other_ipad": "the page hides an order that the room's other iPad placed",
    "says_no_time_left": "the page says 0:00 while Wren is still leaving its dock",
    "double_button": "the page sends the order once for every tap",
}
FAULT = os.environ.get("STAND_IN_FAULT", "")
DATA = Path(os.environ.get("HOTEL_DATA_DIR", "generated/tests"))
LOG, ACCESS = DATA / "stand_in_orders.json", DATA / "stand_in_access.yaml"
OPEN = ("received", "being_prepared", "on_the_way", "arrived")
WORDS = {
    "bad_key": "This page does not belong to a room. Please call the front desk.", "not_signed_in": "Please sign in first.",
    "open_order_exists": "Your last order is still on its way.", "unknown_item": "That item is not on the menu.",
    "too_many_items": "That is more than Wren can carry in one trip.", "empty_order": "Please choose at least one item.",
    "not_allowed_now": "That is not possible at the moment.", "not_found": "We could not find that order.",
    "robot_unavailable": "Wren is not available just now.", "too_many_attempts": "Too many tries. Please wait half a minute.",
}
STATUS = {"bad_key": 403, "not_signed_in": 401, "open_order_exists": 409, "unknown_item": 400, "too_many_items": 400, "empty_order": 400,
          "not_allowed_now": 409, "not_found": 404, "robot_unavailable": 503, "too_many_attempts": 429}


class Refusal(Exception):
    pass


class Service:
    def __init__(self):
        self.node = Node("stand_in_service", parameter_overrides=[Parameter("use_sim_time", value=True)])
        n = self.node
        self.state_out, self.cargo_out = n.create_publisher(DeliveryState, "/delivery/state", LATCHED), n.create_publisher(Cargo, "/delivery/cargo", LATCHED)
        self.go, self.dock = ActionClient(n, NavigateToPose, "/navigate_to_pose"), ActionClient(n, DockRobot, "/dock_robot")
        self.undock, self.verify = ActionClient(n, UndockRobot, "/undock_robot"), ActionClient(n, VerifyRoom, "/verify_room")
        self.relocalise = n.create_client(Trigger, "/relocalise")
        self.tf = Buffer(node=n)
        self.listener = TransformListener(self.tf, n)
        self.battery = 0
        n.create_subscription(BatteryState, "/battery", lambda m: setattr(self, "battery", round(100 * m.percentage)), 10)
        self.lock, self.version, self.again = threading.RLock(), 0, threading.Event()
        self.was_at_the_door = False
        self.orders, self.state, self.serving, self.cargo, self.detail, self.until, self.goal = [], "DOCKED", "", ["", {}], "Resting.", None, None
        if LOG.exists() and FAULT != "forgets_orders":
            old = json.loads(LOG.read_text())
            self.orders, self.state, self.serving, self.cargo = old["orders"], old["state"], old["serving"], old["cargo"]
            self.until = old.get("until")
            if self.state == "WAITING_FOR_PICKUP" and FAULT != "trusts_old_arrival":      # nothing proves that it is still at the door
                self.state, self.find(self.serving)["status"] = "VERIFYING", "on_the_way"
                self.was_at_the_door = True
        self.say()
        n.create_timer(0.5, lambda: self.say(log=False))

    # ---- telling everyone
    def say(self, state=None, log=True, **change):
        with self.lock:
            self.state = state or self.state
            for k, v in change.items():
                setattr(self, k, v)
            if log:
                self.version += 1
                part = LOG.with_suffix(".part")
                part.write_text(json.dumps(dict(orders=self.orders, state=self.state, serving=self.serving, cargo=self.cargo, until=self.until)))
                part.replace(LOG)
            order = self.find(self.serving) or {}
            m = DeliveryState(state=self.state, order_id=self.serving, room=order.get("room", 0), detail=self.detail)
            m.stamp = self.node.get_clock().now().to_msg()
            m.distance_remaining, m.eta, m.pickup_seconds_left = (float(v or 0) for v in self.progress())
            self.state_out.publish(m)
            if log:
                self.cargo_out.publish(Cargo(order_id=self.cargo[0], items=[CargoItem(id=i, count=c) for i, c in self.cargo[1].items()]))

    def find(self, order_id):
        return next((o for o in self.orders if o["id"] == order_id), None)

    @property
    def now(self):
        return self.node.get_clock().now().nanoseconds * 1e-9

    def where(self):
        try:
            t = self.tf.lookup_transform("map", "base_footprint", Time()).transform
            return t.translation.x, t.translation.y, heading(t.rotation)
        except Exception:                                    # noqa: BLE001
            return DOCK["docked"]["x"], DOCK["docked"]["y"], DOCK["docked"]["yaw"]

    def progress(self):
        left = math.dist(self.where()[:2], self.goal) if self.goal else None
        return left, None if left is None else left / 0.5, None if self.until is None else max(self.until - self.now, 0)

    # ---- the robot
    def act(self, client, goal):
        client.wait_for_server(10)
        done, box = threading.Event(), {}

        def accepted(f):
            box["handle"] = f.result()
            f.result().get_result_async().add_done_callback(lambda r: (box.update(end=r.result()), done.set()))
        client.send_goal_async(goal).add_done_callback(accepted)
        done.wait()
        return box["end"].status == GoalStatus.STATUS_SUCCEEDED, box["end"].result

    def rest(self, seconds, stop=lambda: False):
        end = self.now + seconds
        while self.now < end and not stop():
            time.sleep(0.01)

    def drive(self, p):
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = "map"
        goal.pose.pose.position.x, goal.pose.pose.position.y = p["x"], p["y"]
        goal.pose.pose.orientation.z, goal.pose.pose.orientation.w = math.sin(p["yaw"] / 2), math.cos(p["yaw"] / 2)
        self.goal = (p["x"], p["y"])
        tries = 0 if FAULT == "gives_up_at_once" else 10 ** 6 if FAULT == "never_gives_up" else RULES["retries_on_blocked_path"]
        for attempt in range(tries + 1):
            began = self.now
            if self.act(self.go, goal)[0]:
                self.goal = None
                return True
            if attempt < tries:
                self.say(detail="The path is blocked. Waiting.")
                self.rest(RULES["blocked_path_wait_s"] - (self.now - began))        # the time it stood there trying counts
        self.goal = None
        return False

    def home(self):
        self.say("RETURNING", detail="On the way back.", until=None)
        while not self.drive(DOCK["staging"]):
            self.ask_for_help("The way home is blocked.")
            self.say("RETURNING", detail="On the way back.")
        while True:
            self.say("DOCKING", detail="Docking.")
            if any(self.act(self.dock, DockRobot.Goal(use_dock_id=True, dock_id="home", dock_type="wren_dock"))[0] for _ in range(4)):
                break
            if FAULT == "docks_in_theory":
                break
            self.ask_for_help("Docking did not work.")
        if FAULT == "empties_bay_early":
            self.cargo = ["", {}]
        self.say("DOCKED", serving="", detail="Resting.")

    def ask_for_help(self, why):
        self.again.clear()
        self.say("RETURNING" if FAULT == "silent_when_stuck" else "NEEDS_HELP", detail=why)
        self.again.wait()

    # ---- the work
    def work(self):
        order = self.find(self.serving)
        if order and self.was_at_the_door:
            until = self.until
            if self.act(self.verify, VerifyRoom.Goal(room=order["room"]))[1].verified:
                self.wait_for_guest(order, until)
            else:
                order["status"] = "needs_staff"
                self.home()
        elif order and self.state in ("UNDOCKING", "TRAVELLING", "VERIFYING"):
            order["status"] = "needs_staff"
            if FAULT == "announces_after_restart":
                order["status"] = "arrived"
                self.say("WAITING_FOR_PICKUP")
                self.rest(3)
                order["status"] = "needs_staff"
            self.home()
        elif order and self.state == "WAITING_FOR_PICKUP":
            self.wait_for_guest(order)
        elif self.state in ("RETURNING", "DOCKING"):
            self.home()
        elif self.state == "NEEDS_HELP":
            self.ask_for_help("Restarted while stuck.")
            self.home()
        while True:
            time.sleep(0.02)
            with self.lock:
                waiting = [o for o in self.orders if o["status"] in ("received", "being_prepared")
                           or (o.get("loaded") and o["id"] == self.serving and self.state == "WAITING_FOR_LOAD")]
                order = (waiting[-1] if FAULT == "newest_first" else waiting[0]) if waiting else None
                if order is None:
                    if self.state == "WAITING_FOR_LOAD":
                        self.say("DOCKED", serving="", detail="Resting.")
                    continue
                if order.get("loaded"):
                    pass
                elif order["status"] == "received" or self.serving != order["id"]:
                    order["status"] = "being_prepared"
                    self.say("WAITING_FOR_LOAD", serving=order["id"], detail="Please load the order.")
                if not order.get("loaded") and FAULT != "leaves_unloaded":
                    continue
                order["status"] = "on_the_way"
                self.cargo = [order["id"], {i["id"]: i["count"] for i in order["items"]}]
                self.say("UNDOCKING", detail="Leaving the dock.")
            self.trip(order)

    def trip(self, order):
        stop = LAYOUT["rooms"][order["room"]]["stop"]
        self.act(self.undock, UndockRobot.Goal(dock_type="wren_dock"))
        self.say("TRAVELLING", detail="On the way.")
        found = False
        for attempt in range(RULES["verify_attempts"]):
            if attempt:
                self.relocalise.wait_for_service(5)
                future = self.relocalise.call_async(Trigger.Request())
                while not future.done():
                    time.sleep(0.01)
                self.say("TRAVELLING", detail="Trying the door again.")
            if not self.drive(stop):
                break
            self.say("VERIFYING", detail="Reading the tag.")
            found = FAULT == "announces_unchecked" or self.act(self.verify, VerifyRoom.Goal(room=order["room"]))[1].verified or FAULT == "announces_unread"
            if found:
                break
        if not found:
            order["status"] = "needs_staff"
            return self.home()
        self.wait_for_guest(order)

    def wait_for_guest(self, order, until=None):
        order["status"] = "arrived"
        until = max(until, self.now + 30) if until else self.now + RULES["pickup_timeout_s"]
        self.say("WAITING_FOR_PICKUP", until=until, detail="Waiting for the guest.")
        self.rest(1e9 if FAULT == "waits_for_ever" else until - self.now, lambda: order["status"] != "arrived")
        if order["status"] == "delivered":
            if FAULT != "keeps_bay_full":
                self.cargo = ["", {}]
        else:
            order["status"] = "not_collected"
        self.home()

    # ---- what people may do
    def show(self, order):
        before = [o for o in self.orders[: self.orders.index(order)] if o["status"] in OPEN]
        return {"id": order["id"], "room": order["room"], "items": order["items"], "status": order["status"], "placed_at": order["placed_at"],
                "ahead": len(before) if order["status"] in ("received", "being_prepared") else 0, "open": order["status"] in OPEN}

    def last(self, room):
        mine = [o for o in self.orders if o["room"] == room]
        return self.show(mine[-1]) if mine else None

    def place(self, room, items):
        with self.lock:
            if FAULT != "two_open_orders" and any(o["room"] == room and o["status"] in OPEN for o in self.orders):
                raise Refusal("open_order_exists")
            if not isinstance(items, list) or not items:
                raise Refusal("empty_order")
            count = {}
            for i in items:
                if not isinstance(i, dict) or i.get("id") not in MENU:
                    raise Refusal("unknown_item")
                if type(i.get("count")) is not int or i["count"] < 1:
                    raise Refusal("empty_order")
                count[i["id"]] = count.get(i["id"], 0) + i["count"]
            if FAULT != "no_item_limit" and (sum(count.values()) > RULES["max_items_per_order"] or any(c > MENU[i]["max"] for i, c in count.items())):
                raise Refusal("too_many_items")
            order = {"id": secrets.token_hex(4), "room": room, "status": "received", "placed_at": datetime.now(timezone.utc).isoformat(),
                     "items": [{"id": i, "name": MENU[i]["name"], "count": min(c, 255)} for i, c in count.items()]}
            self.orders.append(order)
            self.say()
            return self.show(order)

    def change(self, order_id, what, room=None):
        with self.lock:
            order = self.find(order_id)
            if order is None or (room and order["room"] != room and FAULT != "any_key_opens"):
                raise Refusal("not_found")
            may = {"loaded": order["status"] == "being_prepared" and self.serving == order_id and self.state == "WAITING_FOR_LOAD" and not order.get("loaded"),
                   "cancel": order["status"] in ("received", "being_prepared") and not order.get("loaded"), "collected": order["status"] == "arrived",
                   "clear": order["status"] in ("not_collected", "needs_staff") and not order.get("cleared")}[what]
            if what == "cancel" and FAULT == "late_cancel" and order["status"] in OPEN:
                may = True
            if what == "loaded" and FAULT == "sends_twice" and order["status"] in OPEN:
                self.orders.append(dict(order, id=secrets.token_hex(4), status="received"))
                may = True
            done = {"loaded": order.get("loaded") and order["status"] != "cancelled", "cancel": order["status"] == "cancelled",
                    "collected": order["status"] == "delivered", "clear": order.get("cleared")}[what]
            if done and not may and FAULT != "refuses_repeats":
                return self.show(order)
            if not may:
                raise Refusal("not_allowed_now")
            if what == "loaded":
                order.update(loaded=True, status="on_the_way")
            elif what == "clear":
                order["cleared"] = True
                if self.cargo[0] == order_id:
                    self.cargo = ["", {}]
            else:
                order["status"] = {"cancel": "cancelled", "collected": "delivered"}[what]
            self.say()
            return self.show(order)

    def board(self):
        listed = ("not_collected", "needs_staff") if FAULT != "forgets_failed_orders" else ()
        return [self.show(o) for o in self.orders if o["status"] in OPEN or (o["status"] in listed and not o.get("cleared"))]


def access():
    if not ACCESS.exists():
        ACCESS.write_text(yaml.safe_dump({"rooms": {n: secrets.token_urlsafe(9) for n in ROOMS}, "staff_passcode": f"{secrets.randbelow(10 ** 6):06d}"}))
    return yaml.safe_load(ACCESS.read_text())


def web(service):
    app, keys, signed, wrong = FastAPI(), access(), set(), []

    @app.exception_handler(Refusal)
    async def refuse(_, problem):
        code = str(problem)
        return JSONResponse({"detail": "error"} if FAULT == "bare_errors" else {"error": code, "message": WORDS[code]}, STATUS[code])

    def room_of(number, key):
        try:
            number = int(number)
        except (TypeError, ValueError):
            raise Refusal("bad_key") from None
        if number not in keys["rooms"] or not (keys["rooms"][number] == key or (FAULT == "any_key_opens" and key in keys["rooms"].values())):
            raise Refusal("bad_key")
        return number

    guest = lambda r: room_of(r.headers.get("x-room"), r.headers.get("x-room-key"))

    def staff(r):
        if r.cookies.get("staff") not in signed and FAULT != "staff_page_open":
            raise Refusal("not_signed_in")

    async def body(r):
        try:
            return await r.json()
        except (ValueError, RecursionError):
            return {}

    def anyone(r):
        """A guest with a key or staff who have signed in."""
        if r.cookies.get("staff") not in signed and FAULT != "menu_for_all":
            guest(r)

    @app.get("/api/menu")
    def menu(r: Request):
        anyone(r)
        return {"hotel_name": SERVICE["hotel_name"], "robot_name": SERVICE["robot_name"], "max_items_per_order": RULES["max_items_per_order"],
                "pickup_timeout_s": RULES["pickup_timeout_s"], "items": [{k: i[k] for k in ("id", "name", "detail", "max")} for i in SERVICE["menu"]]}

    @app.get("/api/map")
    def plan(r: Request):
        anyone(r)
        return {"outline": LAYOUT["outline"], "dock": DOCK["docked"], "solids": [{k: s[k] for k in ("name", "x0", "x1", "y0", "y1")} for s in LAYOUT["solids"]],
                "rooms": [{"number": n, "wall": r["wall"], "door": r["door"], "stop": r["stop"]} for n, r in LAYOUT["rooms"].items()]}

    @app.post("/api/orders")
    async def place(r: Request):
        room, sent = guest(r), await body(r)
        return {"order": service.place(room, sent.get("items") if isinstance(sent, dict) else None)}

    @app.get("/api/orders/current")
    def current(r: Request):
        return {"order": service.last(guest(r))}

    @app.post("/api/orders/{order_id}/{what}")
    def by_guest(order_id: str, what: str, r: Request):
        room = guest(r)
        if what not in ("collected", "cancel"):
            raise Refusal("not_found")
        return {"order": service.change(order_id, what, room)}

    @app.post("/api/staff/login")
    async def login(r: Request):
        now, sent = time.monotonic(), await body(r)
        recent = [t for t in wrong if now - t < 30]
        if len(recent) >= 5 and FAULT != "endless_guessing":
            raise Refusal("too_many_attempts")
        if sent.get("passcode") != keys["staff_passcode"]:
            wrong.append(now)
            raise Refusal("bad_key")
        wrong.clear()
        token = secrets.token_hex(16)
        signed.add(token)
        answer = JSONResponse({"ok": True})
        answer.set_cookie("staff", token, httponly=True, samesite="strict")
        return answer

    @app.post("/api/staff/logout")
    def logout(r: Request):
        signed.discard(r.cookies.get("staff"))
        return {"ok": True}

    @app.get("/api/staff/orders")
    def board(r: Request):
        staff(r)
        return {"orders": service.board()}

    @app.post("/api/staff/robot/retry_docking")
    def retry(r: Request):
        staff(r)
        if service.state != "NEEDS_HELP":
            raise Refusal("not_allowed_now")
        service.again.set()
        return {"ok": True}

    @app.post("/api/staff/orders/{order_id}/{what}")
    def by_staff(order_id: str, what: str, r: Request):
        staff(r)
        if what not in ("loaded", "cancel", "clear"):
            raise Refusal("not_found")
        if what == "loaded" and not service.undock.server_is_ready():
            raise Refusal("robot_unavailable")
        return {"order": service.change(order_id, what)}

    async def stream(socket, picture):
        version = None
        try:
            while True:
                version = service.version
                await socket.send_json(picture())
                next_one = time.monotonic() + (1.0 if FAULT == "slow_updates" else 0.19)
                while time.monotonic() < next_one:
                    await asyncio.sleep(0.01)
                    if service.version != version and FAULT != "slow_updates":
                        break
        except (WebSocketDisconnect, RuntimeError):
            pass

    @app.websocket("/ws/room")
    async def room_socket(socket: WebSocket, room: str = "", key: str = ""):
        await socket.accept()
        try:
            number = room_of(room, key)
        except Refusal:
            return await socket.close(4403)

        def picture():
            order, (x, y, yaw) = service.last(number), service.where()
            mine = bool(order and order["id"] == service.serving and order["open"])
            left, eta, wait = service.progress() if mine else (None, None, None)
            data = {"type": "state", "order": order, "robot": {"x": x, "y": y, "yaw": yaw, "state": service.state},
                    "distance_remaining": left, "eta_s": eta, "pickup_seconds_left": wait}
            if FAULT == "tells_other_rooms":
                data["orders"] = service.board()
            return data
        await stream(socket, picture)

    @app.websocket("/ws/staff")
    async def staff_socket(socket: WebSocket):
        await socket.accept()
        if socket.cookies.get("staff") not in signed and FAULT != "staff_page_open":
            return await socket.close(4401)

        def picture():
            (x, y, yaw), (left, eta, wait) = service.where(), service.progress()
            order = service.find(service.serving) or {}
            return {"type": "state", "orders": service.board(), "robot": {
                "x": x, "y": y, "yaw": yaw, "state": service.state, "room": order.get("room", 0), "order_id": service.serving, "distance_remaining": left,
                "eta_s": eta, "pickup_seconds_left": wait, "battery_percent": service.battery, "detail": service.detail}}
        await stream(socket, picture)

    def page():
        text = (Path(__file__).parent / "stand_in_page.html").read_text()
        return HTMLResponse(re.sub(r"const FAULT = .*;", f"const FAULT = {json.dumps(FAULT)};", text), headers={"Cache-Control": "no-cache"})
    app.get("/room/{number}")(lambda number: page())
    app.get("/staff")(page)
    return app


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    rclpy.init()
    service = Service()
    executor = MultiThreadedExecutor(4)
    executor.add_node(service.node)
    threading.Thread(target=executor.spin, daemon=True).start()
    threading.Thread(target=service.work, daemon=True).start()
    uvicorn.run(web(service), host="127.0.0.1", port=int(os.environ.get("HOTEL_WEB_PORT", 8080)), log_level="warning")


if __name__ == "__main__":
    main()
