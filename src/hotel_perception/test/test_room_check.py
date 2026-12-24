"""The room check's rules, one at a time, without a robot or a simulation."""
import math
from dataclasses import replace

import pytest

from hotel_perception.room_check import RoomCheck, Rules
from hotel_perception.tags import Reading

GOOD = Reading(tag_id=105, hamming=0, margin=90.0, size_px=134.0, border_px=290.0, fit_px=0.1,
               position=(0.0, 0.0, 0.83), rotation=((1, 0, 0), (0, -1, 0), (0, 0, -1)))
START, PERIOD = 100.0, 1 / 15


def feed(check, frames, first=START + 0.02, period=PERIOD, delay=0.03, missed=()):
    """Shows the check one list of readings per picture."""
    for i, readings in enumerate(frames):
        stamp = first + i * period
        check.frame(stamp, stamp + delay, readings, missed=i in missed)
    return check


def new():
    return RoomCheck(105, START)


def other(**changes):
    return replace(GOOD, **changes)


def test_five_clear_pictures_confirm_the_room():
    check = feed(new(), [[GOOD]] * 5)
    assert check.verified and check.frames_agreed == 5 and check.seen_tag_id == 105


def test_four_are_not_enough():
    check = feed(new(), [[GOOD]] * 4)
    assert not check.verified and check.frames_agreed == 4 and check.seen_tag_id == 105


def test_nothing_to_see():
    check = feed(new(), [[]] * 20)
    assert not check.verified and not check.refused and check.seen_tag_id == -1 and check.frames_agreed == 0


def test_wrong_tag_is_refused_and_named():
    check = feed(new(), [[other(tag_id=103)]] * 5)
    assert check.refused and not check.verified and check.seen_tag_id == 103 and check.frames_agreed == 0


@pytest.mark.parametrize("position", [1, 2, 3, 4])
def test_one_bad_picture_starts_the_count_again(position):
    frames = [[GOOD]] * 5
    frames[position] = []
    assert not feed(new(), frames).verified
    assert not feed(new(), frames + [[GOOD]] * position).verified     # now four in a row
    assert feed(new(), frames + [[GOOD]] * (position + 1)).verified


@pytest.mark.parametrize("position", [1, 2, 3, 4])
def test_missed_picture_in_the_middle(position):
    assert not feed(new(), [[GOOD]] * 5, missed=[position]).verified


def test_long_pause_in_the_middle():
    check = feed(new(), [[GOOD]] * 3)
    feed(check, [[GOOD]] * 4, first=START + 1.0)
    assert not check.verified and check.frames_agreed == 4 and check.attempt == 2


@pytest.mark.parametrize("change", [
    {"hamming": 1}, {"margin": 5.0}, {"size_px": 20.0}, {"border_px": 1.0}, {"fit_px": 6.0},
    {"position": (0.0, 0.0, 1.5)}, {"position": (0.9, 0.0, 1.3)}, {"position": (0.0, 0.0, 3.0)},
    {"rotation": ((math.cos(1), 0, math.sin(1)), (0, -1, 0), (math.sin(1), 0, -math.cos(1)))}])
def test_doubtful_readings_never_count(change):
    check = feed(new(), [[other(**change)]] * 20)
    assert not check.verified and check.frames_agreed == 0


def test_just_inside_the_range_counts():
    assert feed(new(), [[other(position=(0.0, 0.0, 1.49))]] * 5).verified


def test_two_tags_nearby_is_not_an_answer():
    assert not feed(new(), [[GOOD, other(tag_id=103, position=(0.4, 0.0, 0.9))]] * 20).verified
    assert not feed(new(), [[GOOD, other(tag_id=103, margin=3.0, position=(0.4, 0.0, 0.9))]] * 20).verified
    assert not feed(new(), [[GOOD, GOOD]] * 20).verified


def test_far_neighbour_does_not_disturb():
    check = feed(new(), [[GOOD, other(tag_id=103, position=(1.6, 0.0, 2.2))]] * 5)
    assert check.verified and check.seen_tag_id == 105


def test_far_neighbour_is_named_when_nothing_is_nearby():
    check = feed(new(), [[other(tag_id=103, position=(1.6, 0.0, 2.2))]] * 10)
    assert not check.verified and not check.refused and check.seen_tag_id == 103


def test_right_tag_too_far_away():
    check = feed(new(), [[other(position=(0.0, 0.0, 2.0))]] * 10)
    assert not check.verified and check.seen_tag_id == 105


def test_pictures_from_before_the_check_do_not_count():
    assert not feed(new(), [[GOOD]] * 8, first=START - 0.75).verified


def test_old_pictures_do_not_count():
    assert not feed(new(), [[GOOD]] * 10, delay=0.8).verified


def test_repeated_picture_does_not_count():
    check = new()
    for _ in range(10):
        check.frame(START + 0.1, START + 0.12, [GOOD])
    assert not check.verified


def test_pictures_out_of_order():
    check = new()
    for stamp in (0.1, 0.2, 0.3, 0.25, 0.35, 0.45, 0.55):
        check.frame(START + stamp, START + stamp + 0.02, [GOOD])
    assert not check.verified and check.frames_agreed == 3


def test_picture_from_the_future():
    assert not feed(new(), [[GOOD]] * 10, delay=-0.5).verified


@pytest.mark.parametrize("speed", [0.1, 0.3, 0.6])
def test_driving_past(speed):
    frames = [[other(position=(0.3 - speed * PERIOD * i, 0.0, 0.83))] for i in range(10)]
    assert not feed(new(), frames).verified


def test_tag_changes_during_the_count():
    check = feed(new(), [[GOOD]] * 3 + [[other(tag_id=103)]] * 3 + [[GOOD]] * 4)
    assert not check.verified and check.frames_agreed == 4 and check.attempt == 3


def test_answer_stays_once_given():
    check = feed(new(), [[GOOD]] * 5)
    feed(check, [[other(tag_id=103)]] * 5, first=START + 1)
    assert check.verified and check.seen_tag_id == 105


def test_rules_match_the_contract():
    assert Rules().frames_needed == 5 and Rules().max_distance == 1.5
