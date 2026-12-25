"""A guest and a member of staff, as the web gateway sees them."""
import json
import re
import threading
import time
from dataclasses import dataclass

import requests
from websockets.exceptions import ConnectionClosed, WebSocketException
from websockets.sync.client import connect

from .results import Check, true

FITTING = {"bad_key": {403}, "not_signed_in": {401}, "open_order_exists": {409}, "unknown_item": {400, 404, 422}, "too_many_items": {400, 409, 413, 422},
           "empty_order": {400, 422}, "not_allowed_now": {409}, "not_found": {404}, "robot_unavailable": {503}, "too_many_attempts": {429}}
OPEN = {"received", "being_prepared", "on_the_way", "arrived"}
STATUSES = OPEN | {"delivered", "not_collected", "needs_staff", "cancelled"}


@dataclass
class Answer:
    status: int
    body: object
    headers: dict

    @property
    def ok(self):
        return 200 <= self.status < 300

    @property
    def code(self):
        return self.body.get("error") if isinstance(self.body, dict) else None

    @property
    def order(self):
        return self.body.get("order") if isinstance(self.body, dict) else None

    def __str__(self):
        return f"{self.status} {self.code or ''}".strip()


def readable(message):
    """A sentence for a guest: words, a capital, a full stop, and no code in it."""
    return (isinstance(message, str) and len(message.split()) >= 3 and message[0].isupper() and message.rstrip()[-1] in ".!?"
            and not re.search(r"[a-z]_[a-z]|\{|\bnull\b|Error|Exception|\b[45]\d\d\b", message))


def refused(name, answer, *codes):
    """A refusal has a fitting status, the agreed code and a sentence that a guest can read."""
    fits = any(answer.code == c and answer.status in FITTING[c] for c in codes)
    message = answer.body.get("message") if isinstance(answer.body, dict) else None
    return [Check(f"{name}: refused", str(answer), " or ".join(codes), fits),
            Check(f"{name}: message a guest can read", message, "a sentence without codes", readable(message))]


def harmless(name, answer, status):
    """The same tap once more answers 200 with the order as it is. The caller checks that nothing else happened."""
    order = answer.order or {}
    return true(f"{name}: answers with the order as it is", answer.status == 200 and order.get("status") == status, f"{answer} {order.get('status')}", f"200 {status}")


def accepted(name, answer):
    return true(f"{name}: accepted", answer.ok, str(answer))


class Person:
    def __init__(self, base):
        self.base, self.web = base, requests.Session()
        self.web.headers["Connection"] = "close"        # an idle connection may be closed just as the next call goes out

    def call(self, method, path, body=None, headers=None, raw=None):
        a = self.web.request(method, self.base + path, json=body, data=raw, headers={**self.headers(), **(headers or {})}, timeout=20)
        try:
            data = a.json()
        except ValueError:
            data = a.text
        return Answer(a.status_code, data, a.headers)

    def headers(self):
        return {}


class Guest(Person):
    def __init__(self, base, room, key):
        super().__init__(base)
        self.room, self.key = room, key

    def headers(self):
        return {"X-Room": str(self.room), "X-Room-Key": self.key}

    def order(self, **items):
        return self.call("POST", "/api/orders", {"items": [{"id": i, "count": n} for i, n in items.items()]})

    @property
    def current(self):
        return self.call("GET", "/api/orders/current").order

    def tap(self, what, order_id):
        return self.call("POST", f"/api/orders/{order_id}/{what}")

    def listen(self, on_message=None, again=False):
        return Listener(f"{self.base.replace('http', 'ws', 1)}/ws/room?room={self.room}&key={self.key}", on_message, again=again)


class Staff(Person):
    def __init__(self, base, passcode):
        super().__init__(base)
        self.passcode = passcode

    def sign_in(self, passcode=None):
        return self.call("POST", "/api/staff/login", {"passcode": passcode or self.passcode})

    @property
    def orders(self):
        a = self.call("GET", "/api/staff/orders")
        if a.status == 401:                      # the program was restarted
            self.sign_in()
            a = self.call("GET", "/api/staff/orders")
        return a.body["orders"]

    def find(self, order_id):
        return next((o for o in self.orders if o["id"] == order_id), None)

    def tap(self, what, order_id):
        return self.call("POST", f"/api/staff/orders/{order_id}/{what}")

    def retry_docking(self):
        return self.call("POST", "/api/staff/robot/retry_docking")

    def listen(self, on_message=None):
        cookies = "; ".join(f"{c.name}={c.value}" for c in self.web.cookies)
        return Listener(f"{self.base.replace('http', 'ws', 1)}/ws/staff", on_message, {"Cookie": cookies} if cookies else {})


class Listener:
    """A socket that is kept open, with every message and the moment it came. With again=True it reconnects, like a page."""

    def __init__(self, address, on_message=None, headers=None, again=False):
        self.address, self.on_message, self.headers, self.again = address, on_message, headers or {}, again
        self.messages, self.closed, self.refused, self._stop = [], None, None, False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self._stop:
            try:
                with connect(self.address, additional_headers=self.headers, open_timeout=10, max_size=None) as s:
                    self.closed = None
                    while not self._stop:
                        try:
                            data = json.loads(s.recv(timeout=0.5))
                        except TimeoutError:
                            continue
                        self.messages.append((time.monotonic(), data))
                        if self.on_message:
                            self.on_message(data)
            except ConnectionClosed as end:
                self.closed = end.rcvd.code if end.rcvd else 1006
            except (OSError, WebSocketException) as problem:
                self.refused = repr(problem)
            if not self.again:
                return
            time.sleep(0.3)

    @property
    def latest(self):
        return self.messages[-1][1] if self.messages else None

    def until(self, happened, within=10):
        end = time.monotonic() + within
        while time.monotonic() < end:
            if self.latest is not None and happened(self.latest):
                return self.latest
            time.sleep(0.01)
        return None

    def stop(self):
        self._stop = True
        self.thread.join(3)
