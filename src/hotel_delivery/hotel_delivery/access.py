"""Who may do what: a key for each room, and a passcode for staff.

Both are made on the first start and kept in config/access.local.yaml, which never goes into git. Delete the file and
restart the gateway to change all of them.
"""
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

import yaml

HEADER = """# Room keys and the staff passcode. Private: git ignores this file.
# Guest page: /room/<number>?key=<key>    Staff page: /staff
# To list the links for this computer's address: ros2 run hotel_delivery room_links
"""
SIGNED_IN_FOR = 7 * 24 * 3600.0     # s
TRIES, LOCKED_FOR = 5, 30.0         # wrong passcodes from one address, then s of waiting
TRIES_OF_ALL = 20                   # wrong passcodes from all addresses together, without a pause as long as that


def _same(a, b):
    """Takes equally long for any two values, so the time an answer takes says nothing about the key."""
    digest = lambda text: hashlib.sha256(str(text).encode("utf-8", "surrogatepass")).digest()
    return hmac.compare_digest(digest(a), digest(b))


def _write(path, passcode, keys):
    """A private file that appears complete or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f"{path.name.split('.')[0]}-{os.getpid()}-{secrets.token_hex(3)}.local.yaml")
    with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(HEADER + yaml.safe_dump({"staff_passcode": passcode, "rooms": dict(keys)}, sort_keys=True))
        f.flush()
        os.fsync(f.fileno())
    return draft


class Access:
    def __init__(self, path, rooms):
        """Reads the file, making it first if needed. Several programs may do this at the same moment."""
        path = Path(path)
        if not path.exists():
            draft = _write(path, f"{secrets.randbelow(10 ** 6):06d}", {room: secrets.token_urlsafe(16) for room in rooms})
            try:
                os.link(draft, path)        # fails if another program was first; then its file counts
            except FileExistsError:
                pass
            finally:
                draft.unlink()
        self._read(path)
        missing = [room for room in rooms if room not in self._keys]
        if missing:
            self._keys.update({room: secrets.token_urlsafe(16) for room in missing})
            os.replace(_write(path, self._passcode, self._keys), path)
            self._read(path)
        self._decoy = secrets.token_urlsafe(16)

    def _read(self, path):
        # Everything as text: YAML would read a passcode such as 004200, typed without quotes, as another number.
        data = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        self._passcode = data["staff_passcode"]
        self._keys = {int(room): key for room, key in (data.get("rooms") or {}).items()}

    def room(self, number, key):
        """The room that this key opens, or None."""
        number, key = str(number or ""), str(key or "")
        number = int(number) if number.isascii() and number.isdigit() and len(number) < 6 else -1
        right = _same(key, self._keys.get(number, self._decoy))
        return number if right and number in self._keys else None

    def is_passcode(self, passcode):
        return isinstance(passcode, str) and _same(passcode, self._passcode)

    def links(self, address):
        """For the person who sets up the tablets."""
        return {room: f"{address}/room/{room}?key={key}" for room, key in sorted(self._keys.items())}

    @property
    def passcode(self):
        return self._passcode

    def passcode_mark(self):
        """Changes when the passcode does, which signs everyone out."""
        return hashlib.sha256(f"signed in with {self._passcode}".encode()).hexdigest()


class StaffSessions:
    """Who is signed in. Kept on disk as hashes, so the counter's screen stays signed in when the gateway restarts."""

    def __init__(self, data, mark):
        self.path, self.mark = Path(data) / "staff_sessions.json", mark
        try:
            stored = json.loads(self.path.read_text())
            self.until = {k: float(v) for k, v in stored["until"].items()} if stored["mark"] == mark else {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.until = {}

    @staticmethod
    def _hash(token):
        return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()

    def begin(self):
        token = secrets.token_urlsafe(32)
        self.until = {k: v for k, v in self.until.items() if v > time.time()}
        self.until[self._hash(token)] = time.time() + SIGNED_IN_FOR
        self._store()
        return token

    def valid(self, token):
        return bool(token) and self.until.get(self._hash(token), 0.0) > time.time()

    def end(self, token):
        if token and self.until.pop(self._hash(token), None) is not None:
            self._store()

    def _store(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        draft = self.path.with_suffix(".new")
        with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump({"mark": self.mark, "until": self.until}, f)
        os.replace(draft, self.path)


class Attempts:
    """Slows down guessing. Each address is counted alone, so a few wrong tries elsewhere never keep the staff waiting. All of
    them together are counted too, because one device can take many addresses.

    `wait`, the comparison and `failed` belong together: nothing may be awaited in between, or guesses that arrive at the same
    moment would all be let through."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.wrong, self.of_all = clock, {}, (0, 0.0)

    def wait(self, address):
        """Seconds this address still has to wait, 0 if it may try."""
        now, (count, until) = self.clock(), self.wrong.get(address, (0, 0.0))
        if count >= TRIES and now >= until:
            del self.wrong[address]
        waits = [until] if count >= TRIES else []
        if self.of_all[0] >= TRIES_OF_ALL:
            waits.append(self.of_all[1])
        return max(0.0, max(waits, default=now) - now)

    def failed(self, address):
        now = self.clock()
        if len(self.wrong) > 1000:
            self.wrong = {a: (n, until) for a, (n, until) in self.wrong.items() if until > now}
        self.wrong[address] = (self.wrong.get(address, (0, 0.0))[0] + 1, now + LOCKED_FOR)
        count, until = self.of_all
        self.of_all = (count + 1 if now < until else 1, now + LOCKED_FOR)

    def passed(self, address):
        self.wrong.pop(address, None)
