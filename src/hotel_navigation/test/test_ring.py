"""The floor that is closed around something that could be a person: never less than their distance, and no wider than it must be."""
import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path

import numpy as np
import pytest

from hotel_layout import layout
from hotel_navigation.turning import DISTANCE, around, planned
from hotel_navigation.walkers import close_around

loader = SourceFileLoader("people_ahead", str(Path(__file__).resolve().parents[1] / "scripts" / "people_ahead"))
people_ahead = importlib.util.module_from_spec(importlib.util.spec_from_loader("people_ahead", loader))
loader.exec_module(people_ahead)
CELL, ROBOT = people_ahead.CELL, layout()["robot"]
AROUND, PLANNED = around(ROBOT), planned(ROBOT)


def middles(n):
    return (np.arange(n) + 0.5) * CELL


def test_the_same_cells_as_measured_one_by_one():
    dice = np.random.default_rng(1)
    points, corner = dice.uniform(-0.1, 2.1, (40, 2)), (0.0, 0.0)          # some of them beyond the edge
    grid = np.zeros((100, 100), bool)
    close_around(grid, corner, CELL, points, AROUND)
    x, y = np.meshgrid(middles(100), middles(100))
    wanted = np.hypot(x[..., None] - points[:, 0], y[..., None] - points[:, 1]).min(axis=-1) < AROUND
    assert (grid == wanted).all()


@pytest.mark.parametrize("shift", np.arange(0, 0.05, 0.007))
def test_a_way_stays_free_between_a_box_and_a_cabinet(shift):
    """A gap of 0.94 m, wherever it lies on the grid. The planner keeps the robot's middle `planned` from what is closed."""
    side, cabinet = 0.5 + shift, 0.5 + shift + 0.94
    box = np.stack([np.linspace(0.8, 1.2, 40), np.full(40, side)], axis=1) + np.random.default_rng(2).normal(0, 0.005, (40, 2))
    grid = np.zeros((100, 100), bool)
    close_around(grid, (0.0, 0.0), CELL, box, AROUND)
    y = middles(100)
    closed = y[grid.any(axis=1)].max() + CELL / 2
    free = y[(y - closed > PLANNED) & (cabinet - y > PLANNED + CELL)]
    assert len(free) >= 2
    assert free.min() - side - ROBOT["width"] / 2 >= DISTANCE + 0.03
