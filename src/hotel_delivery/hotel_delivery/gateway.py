"""The web gateway without ROS: every page, call and socket. gateway_node.py connects it to the robot.

Rules that hold everywhere:
- Each call and socket is checked before anything else happens. A guest only ever gets the order of the room their key opens;
  another room's order looks exactly like one that does not exist.
- The live updates never wait for a listener. Each socket has its own sender that always takes the newest message, and is
  dropped when it stops reading.
"""
import asyncio
import json
import math
import sys
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request, WebSocket
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.websockets import WebSocketDisconnect

from .orders import CAME_BACK, Refused, as_json
from .rules import Rules

STATUS = {"bad_key": 403, "not_signed_in": 401, "too_many_attempts": 429, "open_order_exists": 409, "unknown_item": 400,
          "too_many_items": 400, "empty_order": 400, "not_allowed_now": 409, "not_found": 404, "robot_unavailable": 503}
COOKIE = "hotel_staff"
BEAT = 0.2              # s between live updates
LOOK = 0.05             # s between looks at the order log
SEND_LIMIT = 5.0        # s for one message to leave, then the socket is given up
MAX_SOCKETS = 300
MAX_BODY = 16 * 1024
BAD_KEY, NOT_SIGNED_IN = 4403, 4401

DRIVING_OUT = ("UNDOCKING", "TRAVELLING", "VERIFYING")
DRIVING_HOME = ("RETURNING", "DOCKING")


def _number(value, digits=2):
    return round(value, digits) if value is not None and math.isfinite(value) else None


class Live:
    """Sends the newest state to everyone who listens."""

    def __init__(self, backend, reader, sessions, menu, ended_shown_s=600.0):
        self.backend, self.reader, self.sessions, self.menu = backend, reader, sessions, menu
        self.ended_shown_s = ended_shown_s
        self.listeners = set()
        self.news = asyncio.Event()

    # ------------------------------------------------ what people are told

    def orders(self):
        line = self.reader.in_line()
        return [as_json(order, line, self.menu) for order in self.reader.for_staff()]

    def order_of(self, room):
        order = self.reader.latest(room)
        return as_json(order, self.reader.in_line(), self.menu) if order and self.still_shown(order) else None

    def still_shown(self, order):
        """Whether the room may still see its order. What one guest had must not be there for the next."""
        if order.open or (order.status in CAME_BACK and not order.cleared):
            return True
        since = self.reader.over_since(order.id)
        # A little below zero, for a clock that is put right by a second or two.
        return since is not None and -5.0 <= time.time() - datetime.fromisoformat(since).timestamp() < self.ended_shown_s

    def for_room(self, room, robot):
        order = self.order_of(room)
        serving = order is not None and order["open"] and order["id"] == robot["order_id"]
        return {"type": "state", "order": order, "robot": {k: robot[k] for k in ("x", "y", "yaw", "state")},
                **{k: robot[k] if serving else None for k in ("distance_remaining", "eta_s", "pickup_seconds_left")}}

    def for_staff(self, robot):
        return {"type": "state", "orders": self.orders(), "robot": robot}

    def robot(self):
        """The robot for staff. Guests get a few of these fields."""
        now = self.backend.robot()
        state = now["state"]
        driving, waiting = state in DRIVING_OUT + DRIVING_HOME, state == "WAITING_FOR_PICKUP"
        return {"x": _number(now["x"], 3), "y": _number(now["y"], 3), "yaw": _number(now["yaw"], 3), "state": state,
                "room": now["room"] or None, "order_id": now["order_id"] or None,
                "distance_remaining": _number(now["distance_remaining"]) if driving else None,
                "eta_s": _number(now["eta"], 1) if driving else None,
                "pickup_seconds_left": _number(now["pickup_seconds_left"], 1) if waiting else None,
                "battery_percent": _number(now["battery_percent"], 0), "detail": now["detail"]}

    # ------------------------------------------------ sending it

    def nudge(self):
        self.news.set()

    async def run(self):
        loop = asyncio.get_running_loop()
        due, broken = 0.0, False
        while True:
            try:
                await asyncio.wait_for(self.news.wait(), LOOK)
            except asyncio.TimeoutError:
                pass
            changed = self.news.is_set()
            self.news.clear()
            try:
                changed = self.reader.changed() or changed
                if self.listeners and (changed or loop.time() >= due):
                    due = loop.time() + BEAT
                    self.tell_all()
                    if broken:
                        broken = False
                        print("web_gateway: live updates work again", file=sys.stderr, flush=True)
            except Exception as error:      # an order log that cannot be read now may be readable again soon
                if not broken:
                    broken = True
                    print(f"web_gateway: live updates have stopped and are tried again: {error!r}", file=sys.stderr, flush=True)
                await asyncio.sleep(BEAT)

    def tell_all(self):
        robot, ready = self.robot(), {}
        for listener in self.listeners:
            if listener.room not in ready:
                ready[listener.room] = self.message(listener.room, robot)
            listener.tell(ready[listener.room])

    def message(self, room, robot):
        return json.dumps(self.for_staff(robot) if room is None else self.for_room(room, robot))

    async def serve(self, socket, room=None, token=None):
        """Keeps one socket up to date until it goes away. `room` None means staff."""
        if len(self.listeners) >= MAX_SOCKETS:
            return await socket.close(1013)
        listener = Listener(socket, room)
        listener.tell(self.message(room, self.robot()))
        self.listeners.add(listener)
        tasks = [asyncio.create_task(listener.send()), asyncio.create_task(listener.listen())]
        if room is None:
            tasks.append(asyncio.create_task(self.until_signed_out(token)))
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            self.listeners.discard(listener)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        if not listener.gone:
            code = NOT_SIGNED_IN if room is None and not self.sessions.valid(token) else 1011
            try:
                await asyncio.wait_for(socket.close(code), SEND_LIMIT)
            except Exception:           # it is going away in any case
                pass

    async def until_signed_out(self, token):
        while self.sessions.valid(token):
            await asyncio.sleep(0.25)


class Listener:
    def __init__(self, socket, room):
        self.socket, self.room, self.gone = socket, room, False
        self.newest, self.news = None, asyncio.Event()

    def tell(self, message):
        self.newest = message
        self.news.set()

    async def send(self):
        while True:
            await self.news.wait()
            self.news.clear()
            await asyncio.wait_for(self.socket.send_text(self.newest), SEND_LIMIT)

    async def listen(self):
        """Nothing is expected from the page; this only notices that it has left."""
        try:
            while (await self.socket.receive())["type"] != "websocket.disconnect":
                pass
        except (WebSocketDisconnect, RuntimeError):
            pass
        self.gone = True


class Headers:
    """Headers for every answer. The room key is in the page's address, so no other site may be told that address."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def with_headers(message):
            if message["type"] == "http.response.start":
                extra = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer")]
                if scope["path"].startswith("/api/"):
                    extra.append((b"cache-control", b"no-store"))
                message["headers"] = [*message.get("headers", []), *extra]
            await send(message)
        await self.app(scope, receive, with_headers if scope["type"] == "http" else send)


def refusal(code, message, status=None, **headers):
    return JSONResponse({"error": code, "message": message}, status or STATUS.get(code, 400), headers=headers)


async def read_json(request):
    """The body as a dict; anything else counts as empty. Large bodies are not read to the end."""
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > MAX_BODY:
            raise Refused("too_many_items", "That is more than we can read.")
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def map_json(layout):
    corner = lambda place, *keys: {key: place[key] for key in keys}
    return {"outline": layout["outline"],
            "rooms": [{"number": number, "wall": room["wall"], "door": corner(room["door"], "x", "y"),
                       "stop": corner(room["stop"], "x", "y", "yaw")} for number, room in sorted(layout["rooms"].items())],
            "dock": corner(layout["dock"]["docked"], "x", "y", "yaw"),
            "solids": [corner(solid, "name", "x0", "x1", "y0", "y1") for solid in layout["solids"]]}


def menu_json(service):
    return {"hotel_name": service["hotel_name"], "robot_name": service["robot_name"],
            "max_items_per_order": service["rules"]["max_items_per_order"],
            "pickup_timeout_s": service["rules"]["pickup_timeout_s"],
            "items": [{key: item[key] for key in ("id", "name", "detail", "max")} for item in service["menu"]]}


def make_app(backend, reader, access, sessions, attempts, service, layout, dist):
    """`backend`: robot() for the newest state, and async submit(room, items), act(order_id, action), act_on_robot(action),
    which raise Refused. `dist`: folder of the built pages; looked at on every request, so it can be built at any time."""
    live = Live(backend, reader, sessions, {item["id"]: item for item in service["menu"]},
                Rules.from_service(service).ended_shown_s)
    dist = Path(dist)

    @asynccontextmanager
    async def lifespan(_):
        backend.listen(live.nudge)
        task = asyncio.create_task(live.run())
        yield
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.live = live
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(Headers)

    @app.exception_handler(Refused)
    async def refused(_, error):
        return refusal(error.code, error.message)

    @app.exception_handler(HTTPException)
    async def not_there(_, error):
        return refusal("not_found", "There is nothing here.", error.status_code)

    @app.exception_handler(Exception)
    async def broken(_, error):
        return refusal("robot_unavailable", "Something went wrong on our side. Please try again in a moment.")

    # -------------------------------------------------------- who is asking

    def guest(request):
        room = access.room(request.headers.get("x-room"), request.headers.get("x-room-key"))
        if room is None:
            raise Refused("bad_key", "This page's link is not right for this room. Please ask at the counter.")
        return room

    def staff(connection):
        token = connection.cookies.get(COOKIE)
        if not sessions.valid(token):
            raise Refused("not_signed_in", "Please sign in with the staff passcode.")
        return token

    def anyone_known(request):
        """The menu and the plan are for both pages."""
        if not sessions.valid(request.cookies.get(COOKIE)):
            guest(request)

    def order_json(order_id):
        order = reader.order(order_id)
        return {"order": as_json(order, reader.in_line(), live.menu) if order else None}

    # -------------------------------------------------------- guests

    @app.get("/api/menu")
    async def menu(request: Request):
        anyone_known(request)
        return menu_json(service)

    @app.get("/api/map")
    async def plan(request: Request):
        anyone_known(request)
        return map_json(layout)

    @app.get("/api/orders/current")
    async def current(request: Request):
        return {"order": live.order_of(guest(request))}

    @app.post("/api/orders")
    async def place(request: Request):
        room = guest(request)
        return order_json(await backend.submit(room, (await read_json(request)).get("items")))

    @app.post("/api/orders/{order_id}/{action}")
    async def guest_action(request: Request, order_id: str, action: str):
        room = guest(request)
        order = reader.order(order_id)
        if action not in ("collected", "cancel") or order is None or order.room != room or not live.still_shown(order):
            raise Refused("not_found", "We could not find that order.")
        await backend.act(order_id, action)
        return order_json(order_id)

    @app.websocket("/ws/room")
    async def room_socket(socket: WebSocket):
        await socket.accept()
        room = access.room(socket.query_params.get("room"), socket.query_params.get("key"))
        if room is None:
            return await socket.close(BAD_KEY)
        await live.serve(socket, room)

    # -------------------------------------------------------- staff

    @app.post("/api/staff/login")
    async def login(request: Request):
        # The body first: from the check to the count nothing may be awaited, or guesses sent together would all pass the check.
        passcode = (await read_json(request)).get("passcode")
        address = request.client.host if request.client else ""
        wait = attempts.wait(address)
        if wait > 0:
            return refusal("too_many_attempts", "Too many wrong tries. Please wait half a minute.",
                           **{"Retry-After": str(math.ceil(wait))})
        if not access.is_passcode(passcode):
            attempts.failed(address)
            raise Refused("bad_key", "That passcode is not right.")
        attempts.passed(address)
        answer = JSONResponse({"ok": True})
        # Not `secure`: the page is served over plain HTTP inside the hotel.
        answer.set_cookie(COOKIE, sessions.begin(), max_age=7 * 24 * 3600, httponly=True, samesite="strict", path="/")
        return answer

    @app.post("/api/staff/logout")
    async def logout(request: Request):
        sessions.end(request.cookies.get(COOKIE))
        answer = JSONResponse({"ok": True})
        answer.delete_cookie(COOKIE, path="/")
        return answer

    @app.get("/api/staff/orders")
    async def staff_orders(request: Request):
        staff(request)
        return {"orders": live.orders()}

    @app.post("/api/staff/orders/{order_id}/{action}")
    async def staff_action(request: Request, order_id: str, action: str):
        staff(request)
        if action not in ("loaded", "cancel", "clear"):
            raise Refused("not_found", "There is nothing here.")
        await backend.act(order_id, action)
        return order_json(order_id)

    @app.post("/api/staff/robot/{action}")
    async def robot_action(request: Request, action: str):
        staff(request)
        if action != "retry_docking":
            raise Refused("not_found", "There is nothing here.")
        await backend.act_on_robot(action)
        return {"ok": True}

    @app.websocket("/ws/staff")
    async def staff_socket(socket: WebSocket):
        await socket.accept()
        try:
            token = staff(socket)
        except Refused:
            return await socket.close(NOT_SIGNED_IN)
        await live.serve(socket, None, token)

    # -------------------------------------------------------- pages

    def page():
        if (dist / "index.html").is_file():
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
        return Response("The web pages have not been built yet. Run tools/build, then reload.\n", 503,
                        media_type="text/plain", headers={"Cache-Control": "no-cache"})

    @app.get("/")
    @app.get("/staff")
    @app.get("/room/{number}")
    async def pages():
        return page()

    @app.get("/{path:path}")
    async def files(path: str):
        try:
            file = (dist / path).resolve()
            found = file.is_relative_to(dist.resolve()) and file.is_file()
        except (OSError, ValueError):
            found = False
        if not found or path.startswith("api/"):
            raise HTTPException(404)
        kept = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        return FileResponse(file, headers={"Cache-Control": kept})

    return app


class Server(uvicorn.Server):
    """Leaves signals to whoever runs it. uvicorn itself treats a second Ctrl+C as a reason to drop everything, and
    under a launch file there is always a second one."""

    def install_signal_handlers(self):      # uvicorn before 0.29
        pass

    @contextmanager
    def capture_signals(self):              # and since
        yield


def make_server(app, port, ping=10.0):
    """Listens on the local network. A socket that stops answering pings is closed after `ping` more seconds."""
    # Addresses hold room keys, so requests are not written to the log.
    return Server(uvicorn.Config(
        app, host="0.0.0.0", port=port, log_level="warning", access_log=False, ws="websockets", ws_max_size=4096,
        ws_ping_interval=ping, ws_ping_timeout=ping, proxy_headers=False, server_header=False, timeout_graceful_shutdown=2))
