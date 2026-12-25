"""Whole orders through the guest and staff pages, in a real browser.

    tools/simrun --time 3000 pages -- .venv/bin/python -m pytest tests/test_pages.py --robot fake
    tools/simrun --time 3600 pages -- .venv/bin/python -m pytest tests/test_pages.py --world plain
"""
import re
import time
from urllib.parse import urlparse

import pytest
from support.hotel import TRIP
from support.plan import RULES
from support.results import at_least, at_most, exactly, true

SIZES = {"iPad": (1180, 820), "small iPad": (1024, 768), "iPad upright": (820, 1180), "small iPad upright": (768, 1024)}
CODES = ["bad_key", "not_signed_in", "open_order_exists", "unknown_item", "too_many_items", "empty_order", "not_allowed_now", "not_found",
         "robot_unavailable", "too_many_attempts", "needs_staff", "not_collected", "being_prepared", "on_the_way", "NEEDS_HELP", "WAITING_FOR"]
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
WATCH = """
window.sounds = 0; window.sockets = 0;
const play = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = function () { window.sounds++; return play.apply(this, arguments); };
const start = AudioScheduledSourceNode.prototype.start; AudioScheduledSourceNode.prototype.start = function () { window.sounds++; return start.apply(this, arguments); };
if (window.AudioBufferSourceNode) { const s = AudioBufferSourceNode.prototype.start; AudioBufferSourceNode.prototype.start = function () { window.sounds++; return s.apply(this, arguments); }; }
const Socket = window.WebSocket; window.WebSocket = class extends Socket { constructor(...a) { super(...a); window.sockets++; } };
"""


@pytest.fixture(scope="module")
def chrome(options):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=not options.headed)
        yield browser
        browser.close()


class Screen:
    """One iPad or one staff screen, with everything that went wrong on it."""

    def __init__(self, chrome, hotel, path, size=(1180, 820), **how):
        self.hotel, self.problems, self.outside = hotel, [], []
        self.context = chrome.new_context(viewport=dict(width=size[0], height=size[1]), has_touch=True, **how)
        self.context.add_init_script(WATCH)
        self.page = self.context.new_page()
        self.page.on("pageerror", lambda e: self.problems.append(str(e)))
        home = urlparse(hotel.base).netloc
        self.page.on("request", lambda r: self.outside.append(r.url) if urlparse(r.url).scheme in ("http", "https", "ws", "wss") and urlparse(r.url).netloc != home else None)
        self.page.goto(hotel.base + path)

    def get(self, name, within=None):
        scope = within or self.page
        return scope.get_by_test_id(name)

    def there(self, name):
        found = self.get(name)
        return found.count() > 0 and found.first.is_visible()

    def until(self, happened, within, what):
        """Waits in simulated seconds, but at least ten real ones, because the page and its network live in real time."""
        r = self.hotel.recorder
        end, real = r.now + within, time.monotonic()
        while not happened():
            self.page.wait_for_timeout(50)
            took = time.monotonic() - real
            assert (r.now < end or took < min(within, 10)) and took < within * 10 + 60, f"waited {within} s for {what}. The page says: {self.text[:300]}"

    def see(self, name, within=10):
        self.until(lambda: self.there(name), within, f"'{name}'")
        return self.get(name).first

    def tap(self, name, within=None):
        (self.get(name, within) if within else self.see(name)).first.tap()

    @property
    def text(self):
        return self.page.locator("body").inner_text()

    def checks(self, name):
        """What must be true of every screen in every state."""
        text = self.text
        small = self.page.evaluate("""() => [...document.querySelectorAll('button, a[href], [role=button], input, select')]
            .filter(e => e.checkVisibility && e.checkVisibility()).map(e => [e.dataset.testid || e.textContent.trim().slice(0, 20), e.getBoundingClientRect()])
            .filter(([, r]) => r.width > 0 && (r.width < 47.5 || r.height < 47.5)).map(([n, r]) => `${n} ${Math.round(r.width)}x${Math.round(r.height)}`)""")
        wide = self.page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        return [exactly(f"{name}: targets under 48 px", ", ".join(small), ""), at_most(f"{name}: wider than the screen by", wide, 0, "px"),
                exactly(f"{name}: codes shown", [c for c in CODES if c in text], []), exactly(f"{name}: emoji shown", EMOJI.findall(text), [])]

    def end(self, name):
        done = [exactly(f"{name}: errors on the page", self.problems, []), exactly(f"{name}: calls to other sites", self.outside, [])]
        self.context.close()
        return done


@pytest.fixture
def screens(chrome, hotel):
    opened = []

    def guest(room, key=None, **how):
        opened.append(Screen(chrome, hotel, f"/room/{room}?key={hotel.keys[room] if key is None else key}", **how))
        s = opened[-1]
        if key is None:
            s.until(lambda: s.there("place-order") or s.there("order-again") or s.there("live"), 20, "the guest page")
            if s.there("order-again"):
                s.tap("order-again")
                s.see("place-order")
        return s

    def staff(signed_in=True, **how):
        opened.append(Screen(chrome, hotel, "/staff", **how))
        s = opened[-1]
        s.see("pin-0", 20)
        if signed_in:
            sign_in(s, hotel.passcode)
            s.see("board")
        return s
    yield type("Screens", (), dict(guest=staticmethod(guest), staff=staticmethod(staff)))
    for s in opened:
        try:
            s.context.close()
        except Exception:                                    # noqa: BLE001  already closed
            pass


def sign_in(screen, passcode):
    for digit in passcode:
        screen.tap(f"pin-{digit}")


def row(board, room):
    return board.page.locator(f"[data-testid=order][data-room='{room}']")


def load(board, room):
    """Staff tap "Loaded, send Wren" when it is this room's turn."""
    board.until(lambda: row(board, room).get_by_test_id("loaded").count() and row(board, room).get_by_test_id("loaded").first.is_visible(), TRIP * 2, f"the button to send room {room}'s order")
    shown = [b for b in board.get("loaded").all() if b.is_visible()]
    board.tap("loaded", row(board, room))
    return exactly("main buttons at a time", len(shown), 1)


def picture(options, screen, name):
    folder = options.results / "pictures"
    folder.mkdir(parents=True, exist_ok=True)
    screen.page.screenshot(path=folder / f"{name}.png")


@pytest.mark.parametrize("room", [101, 102, 103, 104, 105, 106, 107, 108])
def test_a_whole_order(screens, hotel, report, keep, options, room):
    ipad, board = screens.guest(room), screens.staff()
    report.add(ipad.checks("menu"), board.checks("staff, no orders"))
    picture(options, ipad, f"{room}_menu")
    ipad.tap("item-water_still")
    ipad.tap("place-order")                                  # two taps
    ipad.see("live")
    report.add(true("order placed in", True, "2 taps", "3 taps or fewer"), true("one sentence says what happens", len(ipad.get("status-line").first.inner_text().split()) >= 3, ipad.get("status-line").first.inner_text()))
    report.add(ipad.checks("waiting"), true("the order can be cancelled", ipad.there("cancel-order")))
    report.add(load(board, room), board.checks("staff, an order"))
    first_said = ipad.see("time-left", TRIP).inner_text()
    report.add(true("the first time left shown is more than nothing", (clock(first_said) or 0) > 0, first_said, "a time"))
    report.add(true("cannot be cancelled on the way", not ipad.there("cancel-order")), true("a map with Wren on it", ipad.there("map") and ipad.there("wren")))
    where, spots = ipad.get("wren").first, set()

    def moved():
        box = where.bounding_box() if ipad.there("wren") else None        # none when the page is just being drawn
        if box:
            spots.add((round(box["x"]), round(box["y"])))
        return len(spots) >= 4 or ipad.there("arrival")
    ipad.until(moved, TRIP, "Wren to move on the map")
    report.add(at_least("different places of Wren on the map", len(spots), 4), ipad.checks("on the way"), exactly("sounds before arrival", ipad.page.evaluate("window.sounds"), 0))
    ipad.until(lambda: hotel.state in ("TRAVELLING", "VERIFYING", "WAITING_FOR_PICKUP"), TRIP, "Wren to leave its dock")
    ipad.page.wait_for_timeout(500)
    words, asked = ipad.get("time-left").first.inner_text() if ipad.there("time-left") else "", hotel.recorder.now
    said = clock(words)
    picture(options, ipad, f"{room}_on_the_way")
    ipad.see("arrival", TRIP)
    took = hotel.recorder.now - asked
    report.add(true("the time left was honest", said is not None and 0 < said < 600 and abs(said - took) <= max(30, took / 2), f"said '{words}', took {took:.0f} s", "within 30 s or half of it"))
    report.add(exactly("the service agrees", hotel.guests[room].current["status"], "arrived"), exactly("Wren's state", hotel.state, "WAITING_FOR_PICKUP"))
    report.add(true("the menu and the map are gone", not ipad.there("place-order") and not ipad.there("live")), true("Got it is there", ipad.there("collected")))
    ipad.until(lambda: ipad.page.evaluate("window.sounds") > 0 or not ipad.there("arrival"), 10, "a chime")
    report.add(at_least("sounds on arrival", ipad.page.evaluate("window.sounds"), 1))
    first = clock(ipad.get("countdown").first.inner_text())
    hotel.recorder.wait(5)
    second = clock(ipad.get("countdown").first.inner_text())
    report.add(true("the countdown counts down", None not in (first, second) and 0 < first - second < 15 and first <= RULES["pickup_timeout_s"], f"{first} to {second} s"))
    report.add(ipad.checks("arrived"))
    picture(options, ipad, f"{room}_arrived")
    ipad.tap("collected")
    ipad.until(lambda: not ipad.there("arrival"), 10, "the arrival screen to go")
    report.add(exactly("the order", hotel.guests[room].current["status"], "delivered"), true("a last sentence", ipad.there("status-line")), ipad.checks("collected"))
    board.until(lambda: board.get("robot-state").first.get_attribute("data-state") == "DOCKED", TRIP, "Wren to be back on the staff page")
    report.add(exactly("orders left on the staff page", row(board, room).count(), 0))
    run = hotel.recording()
    keep(run)
    report.add(ipad.end("guest"), board.end("staff"), hotel.rules_kept(run))
    report.finish()


NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def clock(text):
    """Seconds in "1:58", "118 s", "2 minutes", "About a minute" or "Less than a minute". None when it names no time."""
    text = re.sub(r"(?<=[\d:])\s+(?=[\d:])", "", text.lower())           # a page may set each digit in a box of its own
    pair = re.search(r"(\d+):(\d\d)", text)
    if pair:
        return int(pair[1]) * 60 + int(pair[2])
    if re.search(r"(half|less than|under) (a|one) minute|half a minute", text):
        return 30
    if re.search(r"moment|few seconds|nearly there|almost there", text):
        return 10
    amount = re.search(r"\b(\d+|" + "|".join(NUMBERS) + r")\s*(min|sec|s\b)", text)
    return None if not amount else (int(amount[1]) if amount[1].isdigit() else NUMBERS[amount[1]]) * (60 if amount[2] == "min" else 1)


def order(ipad, *items):
    for i in items or ("water_still",):
        ipad.tap(f"item-{i}")
    ipad.tap("place-order")


def test_nobody_collects(screens, hotel, report, options):
    room = 105
    ipad, board = screens.guest(room), screens.staff()
    order(ipad)
    load(board, room)
    ipad.see("arrival", TRIP)
    ipad.until(lambda: not ipad.there("arrival"), RULES["pickup_timeout_s"] + 15, "the arrival screen to go when the time is up")
    line = ipad.see("status-line").inner_text()
    report.add(true("says what happens next", len(line.split()) >= 4, line), ipad.checks("not collected"))
    picture(options, ipad, "not_collected")
    board.until(lambda: row(board, room).count() and row(board, room).first.get_attribute("data-status") == "not_collected", 20, "the order on the staff page")
    board.until(lambda: board.get("robot-state").first.get_attribute("data-state") == "DOCKED", TRIP, "Wren to be back")
    report.add(exactly("still on the staff page", row(board, room).count(), 1), board.checks("staff, an order that came back"))
    board.tap("clear", row(board, room))
    board.until(lambda: row(board, room).count() == 0, 10, "the order to be cleared")
    ipad.tap("order-again")
    report.add(true("the guest can order again", ipad.see("place-order").is_visible()), ipad.end("guest"), board.end("staff"))
    report.finish()


def test_the_tag_cannot_be_read(screens, hotel, report, options):
    room = 105
    hotel.hide_tag(room)
    ipad, board = screens.guest(room), screens.staff()
    order(ipad)
    load(board, room)
    ipad.until(lambda: hotel.guests[room].current["status"] == "needs_staff", TRIP * 2, "the robot to give up")
    ipad.page.wait_for_timeout(1000)
    line = ipad.see("status-line").inner_text()
    report.add(true("no arrival screen", not ipad.there("arrival")), exactly("sounds", ipad.page.evaluate("window.sounds"), 0), true("says what happens next", len(line.split()) >= 4, line))
    report.add(ipad.checks("needs staff"), exactly("announcements", len(hotel.recording().announced), 0))
    picture(options, ipad, "needs_staff")
    report.add(ipad.end("guest"), board.end("staff"))
    report.finish()


def test_docking_again_from_the_staff_page(screens, hotel, report, options):
    room = 101
    ipad, board = screens.guest(room), screens.staff()
    report.add(true("not offered while all is well", not board.there("retry-docking")))
    order(ipad)
    load(board, room)
    ipad.see("arrival", TRIP)
    hotel.spoil_docking()
    ipad.tap("collected")
    board.see("retry-docking", 600)
    report.add(exactly("Wren's state on the page", board.get("robot-state").first.get_attribute("data-state"), "NEEDS_HELP"), board.checks("staff, Wren needs help"))
    picture(options, board, "needs_help")
    hotel.mend_docking()
    board.tap("retry-docking")
    board.until(lambda: board.get("robot-state").first.get_attribute("data-state") == "DOCKED", TRIP, "Wren to dock")
    report.add(true("the button is gone", not board.there("retry-docking")), board.end("staff"), ipad.end("guest"))
    report.finish()


def test_cancelling_from_the_ipad(screens, hotel, report):
    ipad = screens.guest(105)
    order(ipad)
    ipad.tap("cancel-order")
    ipad.until(lambda: hotel.guests[105].current["status"] == "cancelled", 10, "the order to be cancelled")
    ipad.see("order-again")
    report.add(ipad.checks("cancelled"), ipad.end("guest"))
    report.finish()


def test_waiting_in_the_queue(screens, hotel, report, options):
    first, second, board = screens.guest(103), screens.guest(106), screens.staff()
    order(first)
    order(second)
    second.see("live")
    line = second.get("status-line").first.inner_text()
    report.add(true("the second guest hears that others come first", line != first.get("status-line").first.inner_text(), line), second.checks("in the queue"))
    report.add(exactly("rooms on the staff page, in order", [o.get_attribute("data-room") for o in board.get("order").all()], ["103", "106"]), true("nothing about the other room", "103" not in second.text))
    picture(options, second, "queue_guest")
    picture(options, board, "queue_staff")
    report.add(load(board, 103))
    report.add(first.end("first"), second.end("second"), board.end("staff"))
    report.finish()


def test_two_ipads_in_one_room(screens, hotel, report):
    """The second iPad was already back at the menu after an earlier order. It must still show what the first one orders."""
    old = hotel.order(105)
    hotel.guests[105].tap("cancel", old["id"])
    one, two, board = screens.guest(105), screens.guest(105), screens.staff()
    order(one)
    two.see("live")
    load(board, 105)
    one.see("arrival", TRIP)
    two.see("arrival", 5)
    two.tap("collected")
    one.until(lambda: not one.there("arrival"), 5, "the first iPad to notice")
    report.add(exactly("the order", hotel.guests[105].current["status"], "delivered"), one.end("first"), two.end("second"), board.end("staff"))
    report.finish()


def test_impatient_taps(screens, hotel, report):
    ipad, sent = screens.guest(105), []
    ipad.page.on("request", lambda r: sent.append(r.url) if r.method == "POST" and r.url.endswith("/api/orders") else None)
    ipad.tap("item-water_still")
    ipad.page.evaluate("() => { const b = document.querySelector('[data-testid=place-order]'); b.click(); b.click(); b.click(); }")
    ipad.see("live")
    report.add(exactly("orders", len(hotel.staff.orders), 1), exactly("times the page sent it", len(sent), 1), true("no complaint on the page", not ipad.there("notice")), ipad.end("guest"))
    report.finish()


def test_a_page_with_the_wrong_key(screens, hotel, report, options):
    ipad = screens.guest(105, key="wrong")
    ipad.see("bad-key")
    before = ipad.page.evaluate("window.sockets")
    ipad.page.wait_for_timeout(6000)
    report.add(exactly("connections it tried again", ipad.page.evaluate("window.sockets") - before, 0), true("nothing to order", not ipad.there("place-order")), ipad.checks("wrong key"))
    picture(options, ipad, "bad_key")
    report.finish()


def test_the_staff_passcode(screens, hotel, report, options):
    board = screens.staff(signed_in=False)
    report.add(board.checks("passcode"), true("no orders before signing in", not board.there("board")))
    sign_in(board, "000000" if hotel.passcode != "000000" else "111111")
    board.see("pin-error")
    report.add(board.checks("wrong passcode"))
    picture(options, board, "wrong_passcode")
    sign_in(board, hotel.passcode)
    board.see("board")
    board.tap("sign-out")
    board.see("pin-0")
    report.add(true("signed out", not board.there("board")), board.end("staff"))
    report.finish()


def test_the_connection_is_lost(screens, hotel, report, options):
    """The hotel's computer restarts while a guest waits. The page says so and comes back by itself."""
    if options.robot == "fake":
        pytest.skip("the fake robot stops with the service: use --robot stand-in or sim")
    ipad = screens.guest(105)
    order(ipad)
    ipad.see("live")
    mine = hotel.guests[105].current["id"]
    hotel.kill_service()
    ipad.page.wait_for_timeout(8000)
    report.add(true("says that the connection is lost", ipad.there("connection-lost")), ipad.checks("connection lost"))
    picture(options, ipad, "connection_lost")
    hotel.start_service()
    end = time.monotonic() + 20
    while ipad.there("connection-lost") and time.monotonic() < end:
        ipad.page.wait_for_timeout(100)
    report.add(true("comes back by itself", not ipad.there("connection-lost") and ipad.there("live")), exactly("with the same order", hotel.guests[105].current["id"], mine))
    report.finish()


@pytest.mark.parametrize("name", SIZES)
def test_screen_sizes(screens, hotel, report, options, name):
    ipad, board = screens.guest(105, size=SIZES[name]), screens.staff(size=SIZES[name])
    tag = name.replace(" ", "_")
    report.add(ipad.checks("menu"))
    picture(options, ipad, f"{tag}_menu")
    order(ipad, "water_still", "slippers", "tea_box")
    ipad.see("live")
    report.add(ipad.checks("waiting"), board.checks("staff"))
    picture(options, ipad, f"{tag}_waiting")
    picture(options, board, f"{tag}_staff")
    report.finish()


def test_reduced_motion(screens, hotel, report):
    ipad = screens.guest(105, reduced_motion="reduce")
    order(ipad)
    ipad.see("live")
    ipad.page.wait_for_timeout(1500)
    going = ipad.page.evaluate("document.getAnimations().filter(a => a.playState === 'running').map(a => a.animationName || a.transitionProperty || 'motion')")
    report.add(exactly("animations that still run", going, []))
    report.finish()
