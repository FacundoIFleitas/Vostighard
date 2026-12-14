"""The desktop's remote control (what the phone server drives), with no sound and a private channel."""
import socket
import sys
import threading

import pytest

from core import collection as col
from player import system_volume
from tests.test_ui import album_id, artist_id, audio_root, qapp, wait_for, window  # noqa: F401


def test_play_an_album_from_a_track_then_control_it(window):
    r = window.remote
    album = album_id(window, "Almendra II")
    tracks = col.tracks_of_album(window.con, album)
    state = r.handle("play", {"kind": "album", "id": album, "track_id": tracks[1]["id"], "mode": "sequential"})
    assert state["track_id"] == tracks[1]["id"] and state["mode"] == "sequential"
    assert window.mode_combo.currentData() == "sequential"
    assert state["has_next"] and state["collection_id"] is None

    assert r.handle("next", {})["track_id"] == tracks[2]["id"]
    assert wait_for(lambda: not r.state()["paused"])
    assert r.handle("toggle", {})
    assert wait_for(lambda: r.state()["paused"])

    state = r.handle("queue", {"track_ids": [tracks[0]["id"]], "next": True})
    assert state["queued"] == 1
    rows = r.handle("view", {})["rows"]
    assert {"track_id": tracks[0]["id"], "state": "queued"} in rows
    r.handle("dequeue", {"track_id": tracks[0]["id"]})
    assert r.state()["queued"] == 0
    assert r.handle("jump", {"track_id": tracks[3]["id"]})["track_id"] == tracks[3]["id"]


def test_a_collection_keeps_its_id_for_the_decay_weights(window):
    state = window.remote.handle("play", {"kind": "collection", "id": window.cid, "mode": "decay"})
    assert state["collection_id"] == window.cid
    assert state["track_id"] in {t["id"] for t in col.tracks(window.con, window.cid)}


def test_a_handed_over_pool_resumes_at_the_same_second(window):
    album = album_id(window, "Almendra")
    pool = [t["id"] for t in col.tracks_of_album(window.con, album)]
    state = window.remote.handle("play", {"kind": "tracks", "track_ids": pool, "track_id": pool[2],
                                          "queue_ids": [pool[0]], "position": 1.5, "paused": True})
    assert state["track_id"] == pool[2] and state["paused"] and state["queued"] == 1
    assert wait_for(lambda: window.remote.state()["position"] >= 1.4)
    snap = window.remote.handle("snapshot", {})
    assert snap["track_ids"] == pool and snap["queue_ids"] == [pool[0]]


def test_volume_follows_bit_perfect(window, monkeypatch):
    system = {"value": 30}
    monkeypatch.setattr(system_volume, "get", lambda: system["value"])
    monkeypatch.setattr(system_volume, "set", lambda v: system.update(value=v) or True)
    window.remote.handle("bit_perfect", {"on": False})
    assert window.remote.handle("volume", {"value": 55})["volume"] == 55
    assert window.volume.value() == 55
    state = window.remote.handle("bit_perfect", {"on": True})
    assert state["bit_perfect"] and state["volume"] == 30
    assert window.remote.handle("volume", {"value": 70})["volume"] == 70
    assert window.volume.value() == 100   # the app stays bit-perfect


def test_bad_commands_say_why(window):
    for name, args, message in (("dance", {}, "Orden desconocida"), ("play", {"kind": "planet", "id": 1}, "Origen"),
                                ("mode", {"mode": "loud"}, "Modo"), ("seek", {"when": 3}, "mal armada")):
        with pytest.raises(ValueError, match=message):
            window.remote.handle(name, args)


def test_commands_arrive_over_the_local_channel(window):
    from server.desktop import Desktop, DesktopError
    assert window.remote_server.listening
    link = Desktop()
    replies = []

    def client():
        replies.append(link.call("play", {"kind": "collection", "id": window.cid}))
        try:
            link.call("mode", {"mode": "loud"})
        except DesktopError as e:
            replies.append(str(e))

    thread = threading.Thread(target=client)
    thread.start()
    assert wait_for(lambda: not thread.is_alive(), timeout=10)
    assert replies[0]["collection_id"] == window.cid and replies[0]["track_id"] is not None
    assert replies[1] == "Modo desconocido"


@pytest.mark.skipif(sys.platform == "win32", reason="Unix socket file")
def test_a_socket_left_behind_is_replaced(window, tmp_path):
    from ui.remote_control import RemoteServer
    stale = tmp_path / "remote"
    with socket.socket(socket.AF_UNIX) as s:
        s.bind(str(stale))   # bound but never listening, like after a crash
    server = RemoteServer(lambda name, args: {"ok": name}, where=str(stale), parent=window)
    assert server.listening
    server.close()


def test_a_second_app_leaves_the_channel_to_the_first(window):
    from server.desktop import Desktop
    from ui.remote_control import RemoteServer
    assert window.remote_server.listening
    other = RemoteServer(lambda name, args: {}, parent=window)
    assert not other.listening
    other.close()
    replies = []
    thread = threading.Thread(target=lambda: replies.append(Desktop().call("state")))
    thread.start()
    assert wait_for(lambda: not thread.is_alive(), timeout=10)
    assert replies and "track_id" in replies[0]


def test_the_channel_answers_errors_as_text():
    from player import remote
    assert remote.answer(lambda n, a: {"n": n}, b'{"name": "x"}') == b'{"reply": {"n": "x"}}\n'
    assert b"Orden mal armada" in remote.answer(lambda n, a: {}, b"not json")

    def refuse(name, args):
        raise ValueError("Modo desconocido")
    assert b'"error": "Modo desconocido"' in remote.answer(refuse, b'{"name": "mode", "args": {}}')


def test_a_pool_from_a_collection_keeps_counting_for_it(window):
    pool = [t["id"] for t in col.tracks(window.con, window.cid)]
    state = window.remote.handle("play", {"kind": "tracks", "track_ids": pool, "track_id": pool[0], "mode": "decay",
                                          "position": 0.5, "paused": True, "collection_id": window.cid})
    assert state["collection_id"] == window.cid and state["mode"] == "decay"


def test_the_phone_editing_a_collection_refreshes_the_pc(window):
    cid = col.create(window.con, "Desde el celular")
    window.remote.handle("collections_changed", {"id": None})
    names = [window.panel.item(i).text() for i in range(window.panel.count())]
    assert "Desde el celular" in names
    window.remote.handle("collections_changed", {"id": cid})
