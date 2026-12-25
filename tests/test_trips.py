"""Trips to every door in mixed order, 24 unless --trips says otherwise. Does every one arrive, touch nothing and move calmly?

    tools/simrun --time 3000 trips -- python3 -m pytest tests/test_trips.py --world plain --trips 12
"""
import random

from support import measure
from support.plan import ROOMS
from support.results import at_least, exactly


def mixed(trips=24, seed=7):
    """So many trips, spread evenly over all the doors, never the same one twice running."""
    dice = random.Random(seed)
    order = ROOMS * (trips // len(ROOMS)) + dice.sample(ROOMS, trips % len(ROOMS))
    while True:
        dice.shuffle(order)
        if all(a != b for a, b in zip(order, order[1:])):
            return order


def test_every_trip_arrives(simulation, report, keep, options):
    assert options.trips >= len(ROOMS), "too few trips to touch every door"
    r, arrivals, failed = simulation.recorder, [], []
    out = simulation.undock()
    report.add(exactly("leaving the dock", str(out), "succeeded"))
    for number, room in enumerate(mixed(options.trips), 1):
        out = simulation.go_to_room(room)
        t = r.mark("arrived", room)
        arrivals.append((number, room, t))
        if not out.ok:
            failed.append(f"trip {number} to {room}: {out}")
        print(f"trip {number:2} to {room}: {out}, {out.ended - out.started:.0f} s", flush=True)
    r.wait(0.5)
    run = r.run()
    keep(run)
    report.add(exactly("trips that did not arrive", len(failed), 0, "; ".join(failed)), exactly("trips", len(arrivals), options.trips),
               exactly("doors that were visited", len({room for _, room, _ in arrivals}), len(ROOMS)))
    worst = {}
    for number, room, t in arrivals:
        for c in measure.arrival(run, room, t - 0.2, f"trip {number} to {room}"):
            report.add(c)
            kind = c.name.split(": ")[1]
            worst[kind] = max(worst.get(kind, 0), c.measured)
    report.add([measure.noted(f"worst {k}", v) for k, v in worst.items()])
    report.add(measure.everything(run))
    report.add(at_least(f"distance driven for {options.trips} trips", measure.motion(run)[:, 1].__abs__().sum() * measure.STEP, 2.5 * options.trips, "m"))
    report.finish()
