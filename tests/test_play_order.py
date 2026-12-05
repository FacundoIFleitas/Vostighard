import random

import pytest

from player.play_order import PlayOrder


def make_tracks(n, start=1):
    return [{"id": i, "title": f"Tema {i}"} for i in range(start, start + n)]


def ids(tracks):
    return [t["id"] for t in tracks]


def sequential(n=5, first=None):
    order = PlayOrder()
    order.mode_name = "sequential"
    tracks = make_tracks(n)
    order.start(tracks, first if first is None else tracks[first - 1])
    return order


def test_sequential_plays_in_order_from_the_chosen_track():
    order = sequential(5, first=3)
    assert [order.advance()["id"] for _ in range(4)] == [4, 5, 1, 2]


def test_queue_has_priority_and_does_not_move_sequential_position():
    order = sequential(5)
    extra = make_tracks(2, start=100)
    order.enqueue(extra)
    assert [order.advance()["id"] for _ in range(3)] == [100, 101, 2]


def test_play_next_goes_before_the_queue_keeping_its_order():
    order = sequential(5)
    order.enqueue(make_tracks(1, start=100))
    order.play_next(make_tracks(2, start=200))
    assert [order.advance()["id"] for _ in range(3)] == [200, 201, 100]


def test_back_and_forward_replay_history():
    order = sequential(5)
    order.advance()
    order.advance()
    assert order.back()["id"] == 2
    assert order.back()["id"] == 1
    assert order.back() is None
    assert order.advance()["id"] == 2
    assert order.advance()["id"] == 3
    assert order.advance()["id"] == 4


def test_jump_from_history_discards_forward_entries():
    order = sequential(5)
    order.advance()
    order.advance()
    order.back()
    order.jump({"id": 5, "title": "Tema 5"})
    assert ids(order.history) == [1, 2, 5]
    assert order.peek()["id"] == 1


def test_dequeue_when_jumping_to_a_queued_track():
    order = sequential(5)
    extra = make_tracks(2, start=100)
    order.enqueue(extra)
    order.jump(extra[1], from_queue=True)
    assert ids(order.queue) == [100]


def test_shuffle_never_repeats_the_current_track():
    random.seed(3)
    order = PlayOrder()
    order.mode_name = "shuffle"
    order.start(make_tracks(2))
    for _ in range(50):
        before = order.current["id"]
        assert order.advance()["id"] != before


def test_update_tracks_forgets_an_upcoming_track_that_left():
    random.seed(4)
    order = PlayOrder()
    order.start(make_tracks(10))
    gone = order.peek()
    order.update_tracks([t for t in make_tracks(10) if t["id"] != gone["id"]])
    assert order.peek()["id"] != gone["id"]


def test_empty_pool_peeks_nothing():
    order = sequential(3)
    order.update_tracks([])
    assert order.peek() is None and order.advance() is None


@pytest.mark.parametrize("mode", ["decay", "shuffle", "sequential"])
def test_peek_always_matches_what_advance_plays(mode):
    rng = random.Random(mode)
    random.seed(mode)
    pool = make_tracks(30)
    order = PlayOrder()
    order.mode_name = mode
    order.start(pool)
    for _ in range(3000):
        action = rng.random()
        if action < 0.45:
            expected = order.peek()
            played = order.advance()
            assert played is expected or (played and expected and played["id"] == expected["id"])
        elif action < 0.55:
            order.back()
        elif action < 0.65:
            order.enqueue(rng.sample(pool, 2))
        elif action < 0.70:
            order.play_next(rng.sample(pool, 1))
        elif action < 0.75 and order.queue:
            order.dequeue(rng.choice(order.queue))
        elif action < 0.82:
            order.jump(rng.choice(pool), from_queue=False)
        elif action < 0.88:
            order.set_mode(rng.choice(["decay", "shuffle", "sequential"]))
        elif action < 0.94:
            order.update_tracks(rng.sample(pool, rng.randint(1, 30)))
        else:
            order.mode.register(order.current) if order.mode else None


def test_move_queued_reorders_and_changes_what_comes_next():
    order = PlayOrder()
    pool = [{"id": i} for i in range(10)]
    order.start(pool, pool[0])
    order.enqueue([pool[5], pool[6], pool[7]])
    assert order.move_queued(2, 0)
    assert [t["id"] for t in order.queue] == [7, 5, 6]
    assert order.peek()["id"] == 7
    assert order.move_queued(0, 2)
    assert [t["id"] for t in order.queue] == [5, 6, 7]
    assert not order.move_queued(0, 3) and not order.move_queued(-1, 0)
    assert order.advance()["id"] == 5
