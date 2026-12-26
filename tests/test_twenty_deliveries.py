"""Twenty deliveries in a row to mixed rooms, with something in the way each time, and nobody helps.

    tools/simrun --time 5400 twenty -- .venv/bin/python -m pytest tests/test_twenty_deliveries.py --world plain
    tools/simrun --full --quiet --time 5400 twenty -- .venv/bin/python -m pytest tests/test_twenty_deliveries.py --world hotel
    ... --deliveries 10        fewer of them; 8 touch every door

Every order goes in from the room's iPad and through the delivery service, and is over when the robot rests in its dock again. One that goes
wrong is written down with its reason. Then the hotel is put in order, so that the others are still tested; the test has failed all the same.
"""
import random

import numpy as np
from support import measure
from support.hotel import TRIP
from support.plan import mixed
from support.results import at_least, exactly, noted, true
from support.scene import places

ITEMS = [dict(water_still=2), dict(tea_box=1, slippers=2), dict(towel_bath=1, kit_dental=1)]


def story(recorder, began):
    """What the robot did and said since then: the reason for a delivery that went wrong."""
    return f"States: {', '.join(s[1] for s in recorder.states if s[0] >= began)}. It said: {' / '.join(said for t, said in recorder.said if t >= began)}"


def deliver(hotel, room, dice, told, docked):
    """One order from the request until the robot is back in its dock. Returns what went wrong, or nothing."""
    r, began = hotel.recorder, hotel.recorder.now
    order = hotel.order(room, **dice.choice(ITEMS))
    hotel.send(order)
    end = hotel.until_status(room, "arrived", "needs_staff", "not_collected", within=TRIP * 3)
    if end["status"] == "arrived":
        told.append((order["id"], room, r.now))
        r.wait(dice.uniform(1, 15))
        hotel.collect(room, order)
    hotel.until_now("DOCKED", "NEEDS_HELP", within=TRIP * 3)
    status, state = (hotel.guests[room].current or {}).get("status"), hotel.state
    if status != "delivered" or state != "DOCKED":
        return f"{status}, robot {state}. {story(r, began)}"
    r.wait(1)
    docked.append(r.now)
    return None


def test_deliveries_in_a_row_without_help(hotel, report, keep, options):
    r, dice, told, docked, names = hotel.recorder, random.Random(20), [], [], {}
    rooms, helped = mixed(options.deliveries, seed=20), 0
    for number, room in enumerate(rooms, 1):
        names[number] = []
        for n, (kind, x, y) in enumerate(places(dice, room, dice.choice([1, 2])) if hotel.scene else []):
            names[number].append(f"{kind}_{number}_{n}")
            hotel.scene.add(names[number][-1], kind, x, y)
        began = r.now
        try:
            wrong = deliver(hotel, room, dice, told, docked)
        except Exception as problem:                       # noqa: BLE001  whatever went wrong here must not hide the other deliveries
            wrong = f"{type(problem).__name__}: {problem}, robot {hotel.state}. {story(r, began)}"
        report.add(exactly(f"delivery {number} to {room}", wrong or "delivered", "delivered", f"{r.now - began:.0f} s, {len(names[number])} in the way"))
        report.write()                                     # so that something is left if the whole run is cut off
        print(f"delivery {number:2} to {room}: {wrong or 'delivered'}, {r.now - began:.0f} s, {len(names[number])} in the way", flush=True)
        if not wrong:
            [hotel.scene.remove(name) for name in names[number]]
            continue
        helped += 1
        try:
            hotel.settle(forget=False)
        except Exception as problem:                       # noqa: BLE001
            report.add(true("the hotel could be put in order for the next delivery", False, str(problem)))
            break
    r.wait(1)
    run = hotel.recording()
    keep(run)
    whose = {order: room for order, room, _ in told}
    astray = [f"room {int(room)} was told about {order}" for _, room, order in run.announced if whose.get(order) != int(room)]
    report.add(exactly("deliveries made", number, options.deliveries), exactly("times somebody had to help", helped, 0),
               exactly("wrong rooms", len(astray), 0, "; ".join(astray)), exactly("rooms told that their order is there", len(run.announced), len(told)))
    if hotel.scene:
        near = [n for n in names if any(measure.thing_distance(run, name).min() < 1.0 for name in names[n])]
        report.add(exactly("deliveries that passed something in the way", len(near), number))
    for label, moments, judge in (("arrival", [(room, t) for _, room, t in told], lambda q: measure.arrival(run, *q)), ("docked", docked, lambda t: measure.docked(run, t, "it"))):
        worst = {}
        for n, moment in enumerate(moments, 1):
            for c in judge(moment):
                c.name = f"{label} {n}, {c.name}"
                report.add(c)
                kind = c.name.split(": ")[1]
                worst[kind] = (min if "current" in kind else max)(worst.get(kind, c.measured), c.measured)
        report.add([noted(f"worst {label}: {kind}", v) for kind, v in worst.items()])
    report.add(at_least("distance driven, m", np.abs(measure.motion(run)[:, 1]).sum() * measure.STEP, 15 * number), measure.everything(run), hotel.rules_kept(run))
    report.finish()
