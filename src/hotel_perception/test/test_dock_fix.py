"""Averaging the dock's tag: near readings count for more, and old or impossible ones are forgotten."""
import math
import random

import numpy as np
import pytest

from hotel_perception.dock_fix import DockFix


def drive_in(noise_deg, seed=1, facing=0.3):
    rng, fix, last = random.Random(seed), DockFix(), 0.0
    for i in range(80):
        distance = 1.3 - 0.7 * i / 79
        last = rng.gauss(0, math.radians(noise_deg)) * (distance / 1.3) ** 2
        fix.add(i / 15, 2.0, 1.0, facing + last, distance)
    return abs(math.remainder(fix.facing - facing, math.tau)), abs(last)


def test_average_beats_single_readings():
    results = [drive_in(1.7, seed) for seed in range(200)]
    average, single = (math.sqrt(sum(r[k] ** 2 for r in results) / len(results)) for k in (0, 1))
    assert average < single / 3


@pytest.mark.parametrize("facing", [0.0, 3.1, math.pi, -3.1])
def test_any_heading(facing):
    assert drive_in(1.0, facing=facing)[0] < math.radians(0.3)


def test_near_readings_outweigh_far_ones():
    fix = DockFix()
    for i in range(15):
        fix.add(i / 15, 0.0, 0.05, 0.0, 1.3)
    for i in range(15, 30):
        fix.add(i / 15, 0.0, 0.0, 0.0, 0.6)
    assert fix.y < 0.003


@pytest.mark.parametrize("later, x, facing", [(3.0, 0.02, 0.05), (0.07, 0.5, 0.0), (0.07, 0.0, 0.6), (-1.0, 0.02, 0.05)])
def test_starts_afresh(later, x, facing):
    fix = DockFix()
    for i in range(30):
        fix.add(i / 15, 0.0, 0.0, 0.0, 0.6)
    fix.add(29 / 15 + later, x, 0.0, facing, 1.3)
    assert fix.x == pytest.approx(x) and fix.facing == pytest.approx(facing)


def test_a_long_stay_does_not_freeze_the_average():
    fix = DockFix()
    for i in range(5000):
        fix.add(i / 15, 0.0, 0.0, 0.0, 0.6)
    for i in range(5000, 5150):
        fix.add(i / 15, 0.01, 0.0, 0.0, 0.6)
    assert fix.x > 0.009


def test_published_turn_is_the_tags_own():
    """The quaternion in nodes/dock_tag.py: z out of the wall, y up."""
    facing = 0.7
    c, s = 0.5 * math.cos(facing / 2), 0.5 * math.sin(facing / 2)
    x, y, z, w = c - s, c + s, c + s, c - s
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    assert np.allclose(r[:, 2], [math.cos(facing), math.sin(facing), 0]) and np.allclose(r[:, 1], [0, 0, 1])
