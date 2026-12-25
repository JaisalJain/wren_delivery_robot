"""Twenty deliveries in a row to mixed rooms, with things left in the corridor, and nobody helps.

    tools/simrun --time 3600 twenty -- .venv/bin/python -m pytest tests/test_twenty_deliveries.py --world plain
    tools/simrun --full --quiet --time 3600 twenty -- .venv/bin/python -m pytest tests/test_twenty_deliveries.py --world hotel --people
"""
import math
import random

import numpy as np
from support import geometry as geo
from support import measure
from support.hotel import TRIP
from support.plan import DOCK, LAYOUT, ROBOT, ROOMS
from support.results import exactly, noted

COUNT = 20


def places(dice, count):
    """Spots on the way where a suitcase or a box leaves room to pass, clear of every door, stop position and the dock."""
    found, sizes = [], {"suitcase": (0.25, 0.40), "low_box": (0.40, 0.40)}
    while len(found) < count:
        kind, x, y = dice.choice(sorted(sizes)), dice.uniform(7.5, 20.0), dice.uniform(-0.6, 0.6)
        shape = geo.rectangle(x, y, 0, *sizes[kind])
        keep_clear = [r["stop"] for r in LAYOUT["rooms"].values()] + [DOCK["staging"]]
        if min(math.dist((x, y), (s["x"], s["y"])) for s in keep_clear) < 1.1 or any(abs(x - q[1]) < 2.5 for q in found):
            continue
        across = np.arange(-1.2, 1.2, 0.02)
        solid = [geo.box_corners(b)[None] for b in geo.fixed_boxes()] + [shape]
        body = geo.rectangle(across * 0 + x, across, across * 0, ROBOT["length"] + 0.6, ROBOT["width"] + 0.4)
        if np.min([geo.polygon_distance(body, s) for s in solid], axis=0).max() > 0:
            found.append((kind, x, y))
    return found


def test_twenty_deliveries_without_help(hotel, report, keep):
    r, dice, told, wrong_end = hotel.recorder, random.Random(20), [], []
    rooms = ROOMS * 2 + dice.sample(ROOMS, COUNT - 2 * len(ROOMS))
    while any(a == b for a, b in zip(rooms, rooms[1:])):
        dice.shuffle(rooms)
    for number, room in enumerate(rooms, 1):
        things = places(dice, dice.choice([1, 2])) if hotel.scene else []
        for n, (kind, x, y) in enumerate(things):
            hotel.scene.add(f"{kind}_{number}_{n}", kind, x, y)
        began = r.now
        order = hotel.order(room, **dice.choice([dict(water_still=2), dict(tea_box=1, slippers=2), dict(towel_bath=1, kit_dental=1)]))
        hotel.send(order)
        end = hotel.until_status(room, "arrived", "needs_staff", "not_collected", within=TRIP * 3)
        if end["status"] == "arrived":
            told.append((number, room, r.now))
            r.wait(dice.uniform(1, 15))
            hotel.collect(room, order)
        hotel.until_now("DOCKED", "NEEDS_HELP", within=TRIP * 3)
        end = hotel.guests[room].current["status"]
        if end != "delivered" or hotel.state != "DOCKED":
            wrong_end.append(f"{number} to {room}: {end}, {hotel.state}")
        for n, (kind, *_) in enumerate(things):
            hotel.scene.remove(f"{kind}_{number}_{n}")
        print(f"delivery {number:2} to {room}: {end}, {hotel.state}, {r.now - began:.0f} s, {len(things)} things in the way", flush=True)
        if hotel.state != "DOCKED":
            break
    r.wait(1)
    run = hotel.recording()
    keep(run)
    report.add(exactly("deliveries started", number, COUNT), exactly("deliveries that did not end well", len(wrong_end), 0, "; ".join(wrong_end)),
               exactly("rooms told, in order", [int(a[1]) for a in run.announced], rooms), exactly("contacts", len(run.contacts), 0))
    worst = [0, 0]
    for number, room, t in told:
        checks = measure.arrival(run, room, t, f"delivery {number} to {room}")
        report.add(checks)
        worst = [max(w, c.measured) for w, c in zip(worst, checks)]
    report.add(noted("worst arrival, m", worst[0]), noted("worst arrival, degrees", worst[1]), measure.docked(run, r.now), measure.everything(run), hotel.rules_kept(run))
    report.finish()
