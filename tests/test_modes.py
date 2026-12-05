import random

import pytest

from core.modes import DECAY, FLOOR, RECOVERY, DecayShuffle, Sequential


def make_tracks(n):
    return [{"id": i, "title": f"Tema {i}"} for i in range(1, n + 1)]


def test_sequential_wraps_around():
    mode = Sequential(make_tracks(3))
    assert [mode.next()["id"] for _ in range(4)] == [1, 2, 3, 1]


def test_sequential_continues_after_pinned_track():
    mode = Sequential(make_tracks(5))
    mode.pin({"id": 3})
    assert mode.next()["id"] == 4


def test_decay_halves_played_track_and_caps_others_at_one():
    mode = DecayShuffle(make_tracks(10))
    mode.register({"id": 1})
    assert mode.weights[1] == pytest.approx(DECAY)
    assert all(mode.weights[i] == 1.0 for i in range(2, 11))


def test_decay_recovers_slowly():
    mode = DecayShuffle(make_tracks(10))
    mode.register({"id": 1})
    mode.register({"id": 2})
    assert mode.weights[1] == pytest.approx(DECAY * RECOVERY)


def test_decay_respects_floor():
    n = 10
    mode = DecayShuffle(make_tracks(n))
    for _ in range(50):
        mode.register({"id": 1})
    assert mode.probabilities()[1] == pytest.approx(FLOOR / n)


def test_decay_loads_saved_weights_ignoring_missing_tracks():
    mode = DecayShuffle(make_tracks(3), weights={2: 0.25, 99: 0.1})
    assert mode.weights == {1: 1.0, 2: 0.25, 3: 1.0}


def test_decay_is_even_in_the_long_run():
    random.seed(1)
    mode = DecayShuffle(make_tracks(10))
    plays = {i: 0 for i in range(1, 11)}
    for _ in range(10000):
        t = mode.next()
        mode.register(t)
        plays[t["id"]] += 1
    assert min(plays.values()) > 800 and max(plays.values()) < 1200


def test_decay_ignores_a_track_that_left_the_pool():
    mode = DecayShuffle(make_tracks(3))
    mode.register({"id": 99})
    assert mode.weights == {1: 1.0, 2: 1.0, 3: 1.0}
