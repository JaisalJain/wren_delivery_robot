"""Does the robot turn on the spot only where there is room for it? The real nodes, in a pretend hotel; about five minutes."""
import math

import numpy as np
import pytest
from pretend_hotel import ROBOT, Person, Running

from hotel_layout import layout
from hotel_navigation.turning import DISTANCE, circle, steady, way_to_room, with_next_steps

ROOM, STAGING = layout()["rooms"][103]["stop"], layout()["dock"]["staging"]
WIDE, LONG = ROBOT["width"] / 2, ROBOT["length"] / 2
# where, and what is asked for there: who asks makes no difference to the rule, but every one of them is tried
TURNS = {
    "to find itself again": ((ROOM["x"], ROOM["y"], ROOM["yaw"]), (0.0, 0.5)),
    "out of a door": ((ROOM["x"], ROOM["y"], ROOM["yaw"]), (0.0, 0.57)),
    "towards a door": ((ROOM["x"], ROOM["y"], math.pi), (0.0, -0.57)),
    "in front of the dock": ((STAGING["x"], STAGING["y"], 0.0), (0.0, 0.57)),
    "beside a walker's line": ((14.6, -0.5, 0.0), (0.0, 0.3)),
}


@pytest.fixture(scope="module")
def hotel():
    with Running("people_ahead") as h:
        yield h


def beside(pose, surface, bearing, **more):
    """Somebody whose near side is so far from the robot's middle, in that direction from its nose."""
    way = pose[2] + math.radians(bearing)
    return Person(pose[0] + (surface + 0.25) * math.cos(way), pose[1] + (surface + 0.25) * math.sin(way), **more)


@pytest.mark.parametrize("name", TURNS)
def test_walls_dock_and_tag_panel_do_not_hold_a_turn(hotel, name):
    pose, turn = TURNS[name]
    hotel.place(*pose)
    hotel.asked = turn
    assert hotel.until(lambda: hotel.turned > math.tau, 1.5 * math.tau / abs(turn[1])), f"turned only {math.degrees(hotel.turned):.0f} degrees"


@pytest.mark.parametrize("name", TURNS)
def test_somebody_too_near_holds_the_turn_until_they_leave(hotel, name):
    pose, turn = TURNS[name]
    hotel.place(*pose, beside(pose, 0.55, 90 if name != "in front of the dock" else 180), goal=pose[:2])      # it is where it is to be
    hotel.asked = turn
    assert not hotel.until(lambda: hotel.turned > 0.01, 6), "it turned beside somebody"
    assert hotel.cannot, "nobody was told that the turn is not possible"
    assert math.dist(hotel.pose[:2], pose[:2]) < 0.005
    hotel.people = []
    assert hotel.until(lambda: hotel.turned > 0.1, 1.5), "it did not go on once they had gone"


@pytest.mark.parametrize("bearing", [0, 45, 90, 135, 180, -90])
def test_somebody_far_enough_away_holds_nothing(hotel, bearing):
    pose = (14.6, 0.0, 0.0)
    hotel.place(*pose, beside(pose, circle(ROBOT) + 0.03, bearing), goal=pose[:2])
    hotel.asked = (0.0, 0.57)
    assert hotel.until(lambda: hotel.turned > math.pi, 7), "it was held"
    assert hotel.nearest >= DISTANCE


@pytest.mark.parametrize("bearing", [0, 40, 90, 180])
def test_somebody_who_walks_up_while_it_turns(hotel, bearing):
    pose = (14.6, 0.0, 0.0)
    far, near = beside(pose, 2.0 if bearing in (0, 180) else 0.95, bearing), beside(pose, 0.42, bearing)
    hotel.place(*pose, far, goal=pose[:2])
    hotel.asked = (0.0, 0.57)
    assert hotel.until(lambda: hotel.turned > 0.3, 3)
    far.to = (near.x, near.y)
    assert hotel.until(lambda: math.dist((far.x, far.y), far.to) < 0.01, 4)
    hotel.until(lambda: False, 1.0)
    stood = hotel.turned
    hotel.until(lambda: False, 1.0)
    assert hotel.turned == stood, "it still turns"
    assert hotel.nearest >= DISTANCE, f"{hotel.nearest:.3f} m while moving"


IN_CORRIDOR, AT_DOOR = (14.6, -0.45, 0.0), (ROOM["x"], ROOM["y"], ROOM["yaw"])


@pytest.mark.parametrize("name, size, at, pose", [
    ("a trolley beside it", (1.2, 0.5), (0.0, 0.56 + 0.25), IN_CORRIDOR), ("a post beside it", None, (0.0, 0.54 + 0.25), IN_CORRIDOR),
    ("a box before it", (0.4, 0.4), (LONG + 0.35 + 0.2, 0.0), IN_CORRIDOR), ("a box behind it", (0.4, 0.4), (-LONG - 0.35 - 0.2, 0.0), IN_CORRIDOR),
    ("a trolley beside it, and it stands askew", (1.2, 0.6), (-0.2, 0.87), (15.8, -0.51, math.radians(8.4))),      # straight on leads nearer
    ("a trolley east of it at the door", (0.6, 1.2), (0.86, -0.2), AT_DOOR), ("a trolley west of it at the door", (0.6, 1.2), (-0.86, -0.2), AT_DOOR)])
def test_whatever_stays_does_not_lock_it_in(hotel, name, size, at, pose):
    """It goes on, or back, until it can turn, and keeps its distance on the way."""
    hotel.place(*pose, Person(pose[0] + at[0], pose[1] + at[1], size=size), goal=(1.6, -1.2))
    hotel.asked = (0.0, 0.57)
    assert hotel.until(lambda: hotel.turned > math.pi, 25), f"still locked in after 25 s, turned {math.degrees(hotel.turned):.0f} degrees"
    assert hotel.nearest >= DISTANCE, f"{hotel.nearest:.3f} m while moving"
    assert np.abs([k[4] for k in hotel.log]).max() <= 0.15, "faster than it may reverse"


def test_somebody_nearer_than_a_persons_distance_is_not_even_left(hotel):
    """To back away from them would be to move beside them."""
    hotel.place(14.6, 0.0, 0.0, Person(14.6 + LONG + 0.20 + 0.25, 0.0), goal=(1.6, -1.2))
    hotel.asked = (0.0, 0.57)
    hotel.until(lambda: False, 7)
    assert hotel.turned < 0.01 and math.dist(hotel.pose[:2], (14.6, 0.0)) < 0.005 and hotel.cannot


@pytest.mark.parametrize("ask", [(0.6, 0.0), (0.4, 0.1), (-0.15, 0.05)])
def test_driving_past_a_trolley_is_not_a_turn(hotel, ask):
    hotel.place(14.6, -0.45, 0.0, Person(14.6, -0.45 + WIDE + 0.32 + 0.25, size=(1.2, 0.5)))
    hotel.asked = ask
    assert hotel.until(lambda: math.dist(hotel.pose[:2], (14.6, -0.45)) > 0.3, 5), "it was held"


def test_somebody_beside_the_dock_does_not_hold_docking_or_undocking(hotel):
    dock = layout()["dock"]["docked"]
    hotel.place(dock["x"], dock["y"], dock["yaw"], Person(dock["x"] + 0.1, dock["y"] + 0.85))
    hotel.asked = (-0.15, 0.03)
    assert hotel.until(lambda: hotel.pose[0] > dock["x"] + 0.4, 6), "it could not leave"
    hotel.asked = (0.05, 0.05)
    x = hotel.pose[0]
    assert hotel.until(lambda: hotel.pose[0] < x - 0.1, 6), "it could not come in"


def test_a_silent_lidar_holds_the_turn_but_does_not_block_the_way(hotel):
    hotel.place(14.6, 0.0, 0.0)
    hotel.asked = (0.0, 0.5)
    assert hotel.until(lambda: hotel.turned > 0.3, 3)
    hotel.lidar = False
    hotel.until(lambda: False, 1.5)
    stood = hotel.turned
    hotel.until(lambda: False, 2.0)
    assert hotel.turned == stood and not hotel.cannot
    hotel.lidar = True
    assert hotel.until(lambda: hotel.turned > stood + 0.1, 1.5), "it did not go on"


def test_nobody_says_what_stands_there(hotel):
    """Last, because it ends people_ahead."""
    hotel.place(14.6, 0.0, 0.0)
    hotel.running[1].kill()
    hotel.until(lambda: False, 2.0)
    hotel.turned, hotel.asked = 0.0, (0.0, 0.5)
    hotel.until(lambda: False, 2.0)
    assert hotel.turned < 0.01


# ---- the places in reach, without any node
def around(*boxes):
    return np.concatenate([np.stack(np.meshgrid(np.linspace(x0, x1, 60), np.linspace(y0, y1, 60)), -1).reshape(-1, 2) for x0, x1, y0, y1 in boxes])


def room(*boxes, walls=((-9, 9, 5, 5), )):
    things = around(*boxes) if boxes else np.zeros((0, 2))
    return way_to_room(ROBOT, things, np.concatenate([things, around(*walls)]), 0.38, 0.03)


def test_room_is_here_when_nothing_is_near():
    assert room() == (0.0, 0.0)
    assert room((0.8, 1.2, -0.2, 0.2)) == (0.0, 0.0)


def test_room_is_back_from_something_ahead_and_the_other_way_round():
    assert -0.35 < room((0.62, 1.0, -0.2, 0.2))[0] < 0 < room((-1.0, -0.62, -0.2, 0.2))[0] < 0.35


def test_no_room_against_a_wall_or_between_two():
    assert room((0.62, 1.0, -0.2, 0.2), walls=((-9, 9, 5, 5), (-0.66, -0.66, -1, 1))) is None
    assert room((0.62, 1.0, -0.2, 0.2), (-1.0, -0.62, -0.2, 0.2)) is None


def test_two_stray_readings_count_for_nothing():
    stray = np.array([[0.4, 0.0], [0.4, 0.01]])
    assert way_to_room(ROBOT, stray, stray, 0.38, 0.03) == (0.0, 0.0)


def test_room_is_found_past_a_long_trolley():
    """As far as the circle and the spare room need past its end at 0.6 m, in steps of 5 cm."""
    enough = 0.6 + math.sqrt((circle(ROBOT) + 0.15) ** 2 - 0.56 ** 2)
    way, turned = room((-0.6, 0.6, 0.56, 1.0), walls=((-9, 9, 5, 5), (-9, 9, -0.7, -0.7)))         # straight, where there is no room for a curve
    assert abs(way - enough) < 0.05 and turned == 0.0


def test_room_is_found_in_a_curve_where_straight_on_leads_nowhere():
    """A trolley to its right, walls before and behind it, as at a door. The curve leads away from the trolley."""
    way, turned = room((-0.8, 0.4, -1.16, -0.56), walls=((1.03, 1.03, -3, 3), (-1.36, -1.36, -3, 3)))
    assert abs(turned) > 0.3 and abs(way) < 1.0


def test_the_noise_goes_and_the_surface_stays():
    x = np.linspace(-0.5, 0.5, 200)
    wall = np.stack([x, 0.56 + np.random.default_rng(1).normal(0, 0.01, 200)], axis=1)
    out = steady(wall)
    assert wall[:, 1].min() < 0.545 < 0.548 < out[:, 1].min() and abs(out[:, 1].mean() - 0.56) < 0.002
    apart = np.array([[0.0, 0.0], [0.01, 0.0], [1.0, 0.0], [1.01, 0.0]])
    assert np.abs(steady(apart) - apart).max() < 0.01, "two things are not one"


def test_somebody_who_walks_counts_where_they_will_be():
    points = np.array([[2.0, 0.0], [5.0, 0.0]])
    out = with_next_steps(points, [(2.1, 0.0, math.pi, 1.0)])
    assert out[:, 0].min() == pytest.approx(1.5) and len(out) == 4
    assert len(with_next_steps(points, [])) == 2
