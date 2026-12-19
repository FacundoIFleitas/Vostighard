import pytest
from fastapi.testclient import TestClient

from core.database import connect
from core.importer import import_library
from server import devices
from server.app import create_app
from server.desktop import DesktopClosed
from server.jam import Jam, JamOver

KEY = "una-clave-de-jam"


class Desktop:
    """The open app, as the jam sees it."""

    def __init__(self, track_id=1, next_id=2):
        self.reply = {"jam": KEY, "track_id": track_id, "next_id": next_id, "position": 3.0, "heard": 3.02,
                      "at": 100.0, "paused": False}
        self.calls, self.open = 0, True

    def call(self, name, args=None):
        self.calls += 1
        if not self.open:
            raise DesktopClosed()
        return dict(self.reply)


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
