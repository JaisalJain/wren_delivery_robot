"""A list of measured results. Every number is written down, whether it passed or not."""
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Check:
    name: str
    measured: object
    limit: str
    ok: bool
    note: str = ""


def at_most(name, value, limit, unit="", note=""):
    return Check(name, _round(value), f"at most {limit} {unit}".strip(), bool(value <= limit), note)


def at_least(name, value, limit, unit="", note=""):
    return Check(name, _round(value), f"at least {limit} {unit}".strip(), bool(value >= limit), note)


def more_than(name, value, limit, unit="", note=""):
    return Check(name, _round(value), f"more than {limit} {unit}".strip(), bool(value > limit), note)


def exactly(name, value, wanted, note=""):
    return Check(name, value, f"{wanted}", bool(value == wanted), note)


def true(name, ok, measured=None, limit="yes", note=""):
    return Check(name, ("yes" if ok else "no") if measured is None else measured, limit, bool(ok), note)


def noted(name, value, note=""):
    """A number worth keeping that has no limit."""
    return Check(name, _round(value), "for information", True, note)


def _round(value):
    return round(float(value), 4) if hasattr(value, "__float__") else value


class Report:
    def __init__(self, name, folder, **about):
        self.name, self.folder, self.about, self.checks = name, Path(folder), about, []
        self.complete = False        # only finish() makes it so: a test that was cut off has not passed

    def add(self, *checks):
        for c in checks:
            if isinstance(c, Check):
                self.checks.append(c)
            else:
                self.add(*c)
        return self

    @property
    def failed(self):
        return [c for c in self.checks if not c.ok]

    def write(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{self.name}.json"
        path.write_text(json.dumps({
            "test": self.name, "passed": self.complete and bool(self.checks) and not self.failed, "complete": self.complete, "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
            **self.about, "checks": [asdict(c) for c in self.checks]}, indent=1, default=str))
        return path

    def go_on(self):
        """Stop here if something has failed already, because what follows would only fail for another reason."""
        if self.failed:
            self.finish()

    def finish(self):
        """Write everything down, print it, then fail if anything failed."""
        self.complete = True
        path = self.write()
        print(f"\n{self.name}  ({path})")
        for c in self.checks:
            print(f"  {'ok  ' if c.ok else 'FAIL'} {c.name}: {c.measured}  [{c.limit}]" + (f"  {c.note}" if c.note else ""))
        assert self.checks, f"{self.name}: nothing was measured"
        assert not self.failed, "; ".join(f"{c.name}: {c.measured} (wanted {c.limit}) {c.note}".strip() for c in self.failed)
