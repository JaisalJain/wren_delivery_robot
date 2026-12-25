"""Twenty-four trips, three to every door in mixed order. Does every one arrive, touch nothing and move calmly?

    tools/simrun --time 3000 trips -- python3 -m pytest tests/test_trips.py --world plain
"""
import random

from support import measure
from support.plan import ROOMS
from support.results import at_least, exactly


def mixed(times=3, seed=7):
    """Every room so many times, never the same one twice running."""
    order, dice = ROOMS * times, random.Random(seed)
    while True:
        dice.shuffle(order)
        if all(a != b for a, b in zip(order, order[1:])):
            return order


def test_every_trip_arrives(simulation, report, keep):
    r, arrivals, failed = simulation.recorder, [], []
    out = simulation.undock()
    report.add(exactly("leaving the dock", str(out), "succeeded"))
    for number, room in enumerate(mixed(), 1):
        out = simulation.go_to_room(room)
        t = r.mark("arrived", room)
        arrivals.append((number, room, t))
        if not out.ok:
            failed.append(f"trip {number} to {room}: {out}")
        print(f"trip {number:2} to {room}: {out}, {out.ended - out.started:.0f} s", flush=True)
    r.wait(0.5)
    run = r.run()
    keep(run)
    report.add(exactly("trips that did not arrive", len(failed), 0, "; ".join(failed)), exactly("trips", len(arrivals), 24))
    worst = {}
    for number, room, t in arrivals:
        for c in measure.arrival(run, room, t - 0.2, f"trip {number} to {room}"):
            report.add(c)
            kind = c.name.split(": ")[1]
            worst[kind] = max(worst.get(kind, 0), c.measured)
    report.add([measure.noted(f"worst {k}", v) for k, v in worst.items()])
    report.add(measure.everything(run))
    report.add(at_least("distance driven for 24 trips", measure.motion(run)[:, 1].__abs__().sum() * measure.STEP, 60, "m"))
    report.finish()
