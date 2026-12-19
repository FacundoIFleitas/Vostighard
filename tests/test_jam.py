import pytest
from fastapi.testclient import TestClient

from core.database import connect
from core.importer import import_library
from core.jam import HERE_SECONDS, MAX_PEOPLE, MAX_WAITING, JamRefused, JamRoom
from server import devices
from server.app import create_app
from server.desktop import DesktopClosed, DesktopError
from server.jam import Jam, JamOver

KEY = "una-clave-de-jam"


class Desktop:
    """The open app, as the jam sees it."""

    def __init__(self, track_id=1, next_id=2):
        self.reply = {"jam": KEY, "track_id": track_id, "next_id": next_id, "position": 3.0, "heard": 3.02,
                      "at": 100.0, "paused": False, "by": None, "queue": [], "people": [],
                      "control": False, "lending": False, "lent": [], "folder": ""}
        self.calls, self.open, self.orders = 0, True, []

    def call(self, name, args=None):
        self.calls += 1
        if not self.open:
            raise DesktopClosed()
        if name == "jam_state":
            return dict(self.reply)
        self.orders.append((name, args))
        if name == "jam_join":
            n = len(self.reply["people"]) + 1
            self.reply["people"].append({"id": n, "name": args["name"], "token": f"ficha-{n}", "here": True})
            return {"token": f"ficha-{n}", "name": args["name"]}
        if args.get("track_id") == -1:
            raise DesktopError("Ese tema ya está en la cola")
        return {}


@pytest.fixture
def jam(tmp_path, library):
    db = tmp_path / "s.db"
    con = connect(db)
    import_library(con, library)
    ids = [r[0] for r in con.execute("SELECT id FROM tracks ORDER BY id")]
    desktop = Desktop(ids[0], ids[1])
    client = TestClient(create_app(db, cover_cache=tmp_path / "covers", desktop=desktop))
    return client, desktop, ids, con


def forget_last_state(monkeypatch):
    monkeypatch.setattr("server.jam.STATE_SECONDS", 0)


def test_a_guest_sees_what_plays_without_paths(jam):
    client, desktop, ids, _ = jam
    reply = client.get(f"/jam/{KEY}/state")
    state = reply.json()
    assert state["track"]["id"] == ids[0] and state["next"]["id"] == ids[1]
    assert (state["position"], state["at"], state["paused"]) == (3.02, 100.0, False)
    assert "path" not in reply.text and KEY not in reply.text
    before, after = (client.get(f"/jam/{KEY}/clock").json()["now"] for _ in range(2))
    assert after >= before


def test_a_guest_only_gets_the_files_that_are_playing(jam, monkeypatch):
    forget_last_state(monkeypatch)
    client, desktop, ids, _ = jam
    assert client.get(f"/jam/{KEY}/tracks/{ids[0]}").status_code == 401   # not in yet
    client.post(f"/jam/{KEY}/join", json={"name": "Ana"})
    assert client.get(f"/jam/{KEY}/tracks/{ids[0]}").status_code == 200
    assert client.get(f"/jam/{KEY}/tracks/{ids[1]}").status_code == 200
    assert client.get(f"/jam/{KEY}/tracks/{ids[3]}").status_code == 403
    assert client.get(f"/jam/{KEY}/cover/{ids[3]}").status_code == 403
    desktop.reply.update(track_id=ids[1], next_id=ids[2])
    assert client.get(f"/jam/{KEY}/tracks/{ids[0]}").status_code == 200   # still finishing it
    assert client.get(f"/jam/{KEY}/tracks/{ids[2]}").status_code == 200


def test_the_link_opens_nothing_else(jam):
    client, *_ = jam
    for url in ("/api/v1/library", "/api/v1/remote", "/api/v1/tracks/1/stream"):
        assert client.get(url, headers={"Authorization": f"Bearer {KEY}"}).status_code == 401


def test_wrong_or_ended_jams(jam, monkeypatch):
    forget_last_state(monkeypatch)
    client, desktop, ids, con = jam
    assert client.get("/jam/otra/state").status_code == 404
    assert client.get("/jam/contraseña/state").status_code == 404
    desktop.reply["jam"] = None
    assert client.get(f"/jam/{KEY}/state").status_code == 404
    assert client.get(f"/jam/{KEY}/tracks/{ids[0]}").status_code == 404
    desktop.open = False
    assert client.get(f"/jam/{KEY}/state").status_code == 503
    # somebody insisting with an old link does not lock out the phones behind the same address
    desktop.open = True
    for _ in range(12):
        last = client.get("/jam/otra/state").status_code
    assert last == 429
    token = devices.pair(con, "Celular")
    assert client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_many_guests_ask_the_desktop_once():
    now = [0.0]
    desktop = Desktop()
    jam = Jam(desktop, clock=lambda: now[0])
    for _ in range(50):
        jam.state(KEY)
    assert desktop.calls == 1
    now[0] = 1.0
    jam.state(KEY)
    assert desktop.calls == 2
    with pytest.raises(JamOver):
        jam.state("otra")


def test_a_new_jam_forgets_the_tracks_of_the_old_one(monkeypatch):
    forget_last_state(monkeypatch)
    desktop = Desktop(1, 2)
    jam = Jam(desktop)
    assert jam.allows(KEY, 1)
    desktop.reply.update(jam="nueva", track_id=5, next_id=None)
    assert jam.allows("nueva", 5) and not jam.allows("nueva", 1)


def test_the_page_is_locked_down(jam):
    client, *_ = jam
    one, two = client.get(f"/jam/{KEY}"), client.get(f"/jam/{KEY}")
    policy = one.headers["content-security-policy"]
    nonce = policy.split("'nonce-")[1].split("'")[0]
    assert "default-src 'none'" in policy and one.text.count(f'nonce="{nonce}"') == 2
    assert "{{nonce}}" not in one.text and nonce not in two.text
    assert one.headers["referrer-policy"] == "no-referrer"   # the link is the key


def test_entering_searching_and_adding(jam):
    client, desktop, ids, con = jam
    hansen = con.execute("SELECT id FROM tracks WHERE title LIKE '%Hansen'").fetchone()[0]
    base = f"/jam/{KEY}"
    assert client.get(f"{base}/search?q=hansen").status_code == 401
    assert client.post(f"{base}/queue", json={"track_id": ids[0]}).status_code == 401
    reply = client.post(f"{base}/join", json={"name": "Ana"})
    cookie = reply.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and f"Path={base}" in cookie
    assert "ficha" not in reply.text
    found = client.get(f"{base}/search?q=hansen")
    assert [t["id"] for t in found.json()] == [hansen] and "path" not in found.text
    assert client.post(f"{base}/queue", json={"track_id": ids[3]}).status_code == 200
    assert desktop.orders[-1] == ("jam_add", {"key": KEY, "token": "ficha-1", "track_id": ids[3]})
    refused = client.post(f"{base}/queue", json={"track_id": -1})
    assert (refused.status_code, refused.json()["detail"]) == (400, "Ese tema ya está en la cola")
    # waiting in the queue does not open the file
    desktop.reply["queue"] = [{"track_id": ids[3], "entry": 7, "by": "Ana", "person": 1}]
    assert client.get(f"{base}/tracks/{ids[3]}").status_code == 403


def test_everyone_sees_the_queue_and_only_the_owner_can_take_out(jam):
    client, desktop, ids, _ = jam
    client.post(f"/jam/{KEY}/join", json={"name": "Ana"})
    desktop.reply["people"].append({"id": 2, "name": "Beto", "token": "ficha-2", "here": False})
    desktop.reply["queue"] = [{"track_id": ids[2], "entry": 7, "by": "Ana", "person": 1},
                              {"track_id": ids[3], "entry": 8, "by": "Beto", "person": 2},
                              {"track_id": ids[1], "entry": None, "by": None, "person": None}]
    reply = client.get(f"/jam/{KEY}/state")
    state = reply.json()
    assert state["me"] == "Ana" and state["people"] == ["Ana"] and "ficha" not in reply.text
    assert [(q["by"], q["mine"]) for q in state["queue"]] == [("Ana", 7), ("Beto", None), (None, None)]
    client.cookies.clear()
    outside = client.get(f"/jam/{KEY}/state").json()
    assert outside["me"] is None and [q["mine"] for q in outside["queue"]] == [None] * 3


def test_the_desktop_learns_who_is_listening(monkeypatch):
    forget_last_state(monkeypatch)
    desktop, told = Desktop(), []
    desktop.reply["people"] = [{"id": 1, "name": "Ana", "token": "ficha-1", "here": True}]
    monkeypatch.setattr(desktop, "call", lambda name, args=None: told.append(args["present"]) or dict(desktop.reply))
    jam = Jam(desktop)
    jam.state(KEY, "ficha-1")
    jam.state(KEY, "inventada")
    jam.state(KEY)
    assert told == [[], ["ficha-1"], []]


def test_names_are_clean_and_different():
    room = JamRoom()
    assert [room.join(n).name for n in ("  Ana\n\tB ", "ana b", "Ana B")] == ["Ana B", "ana b 2", "Ana B 3"]
    assert len(room.join("x" * 90).name) == 30
    with pytest.raises(JamRefused):
        room.join(" \u200b ")


def test_a_full_jam_makes_room_only_for_who_left():
    now = [0.0]
    room = JamRoom(clock=lambda: now[0])
    people = [room.join(f"P{i}") for i in range(MAX_PEOPLE)]
    with pytest.raises(JamRefused, match="llena"):
        room.join("Otra")
    now[0] = HERE_SECONDS + 1
    room.seen([p.token for p in people[1:]])
    room.join("Otra")
    assert people[0] not in room.people and len(room.people) == MAX_PEOPLE


def test_a_guest_cannot_fill_the_queue_or_touch_others():
    room = JamRoom()
    ana, beto = room.join("Ana"), room.join("Beto")
    queue = []
    for i in range(MAX_WAITING):
        track = {"id": i}
        room.check_adding(ana, track, queue)
        room.add(ana, track, queue)
        queue.append(track)
    with pytest.raises(JamRefused, match="Ya tenés"):
        room.check_adding(ana, {"id": 99}, queue)
    with pytest.raises(JamRefused, match="ya está"):
        room.check_adding(beto, {"id": 0}, queue)
    room.check_adding(beto, {"id": 99}, queue)
    entry = room.describe(queue[0])["entry"]
    assert room.own_track(ana, entry) is queue[0]
    with pytest.raises(JamRefused):
        room.own_track(beto, entry)
    assert room.adder({"id": 0}) is None   # the same track queued by the host is not Ana's


def test_a_closed_door_and_somebody_taken_out():
    room = JamRoom()
    ana = room.join("Ana")
    track = {"id": 1}
    room.add(ana, track, [])
    with pytest.raises(JamRefused, match="maneja"):
        room.check_control(ana.token)
    room.control = True
    room.check_control(ana.token)
    room.open = False
    with pytest.raises(JamRefused, match="gente nueva"):
        room.join("Beto")
    assert room.put_out(ana.id) == [track]
    with pytest.raises(JamRefused, match="primero"):
        room.person(ana.token)


def test_controls_need_to_be_in(jam):
    client, desktop, *_ = jam
    url = f"/jam/{KEY}/control"
    assert client.post(url, json={"action": "next"}).status_code == 401
    client.post(f"/jam/{KEY}/join", json={"name": "Ana"})
    assert client.post(url, json={"action": "next"}).status_code == 200
    assert desktop.orders[-1] == ("jam_control", {"key": KEY, "token": "ficha-1", "action": "next"})
