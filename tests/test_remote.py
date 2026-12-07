"""The desktop's remote control (what the phone server drives), with no sound and a private D-Bus."""
import asyncio
import json
import os
import subprocess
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


@pytest.fixture
def private_bus():
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--print-address=1", "--nofork"],
                              stdout=subprocess.PIPE, text=True)
    address = daemon.stdout.readline().strip()
    old = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = address
    yield address
    daemon.terminate()
    daemon.wait()
    if old is None:
        os.environ.pop("DBUS_SESSION_BUS_ADDRESS")
    else:
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = old


def test_commands_arrive_over_dbus(window, private_bus):
    pytest.importorskip("dbus_next")
    from dbus_next.aio import MessageBus
    from dbus_next.errors import DBusError
    from player import remote
    from player.mpris import Mpris

    mpris = Mpris(window.remote.call)
    replies = []

    async def client():
        bus = await MessageBus(bus_address=private_bus).connect()
        for _ in range(100):
            try:
                proxy = bus.get_proxy_object(remote.BUS_NAME, remote.OBJECT_PATH,
                                             await bus.introspect(remote.BUS_NAME, remote.OBJECT_PATH))
                break
            except DBusError:
                await asyncio.sleep(0.05)
        iface = proxy.get_interface(remote.INTERFACE)
        replies.append(json.loads(await iface.call_call("play", json.dumps({"kind": "collection", "id": window.cid}))))
        try:
            await iface.call_call("mode", json.dumps({"mode": "loud"}))
        except DBusError as e:
            replies.append(e.text)

    thread = threading.Thread(target=lambda: asyncio.run(client()))
    thread.start()
    assert wait_for(lambda: not thread.is_alive(), timeout=10)
    assert mpris.error is None
    assert replies[0]["collection_id"] == window.cid and replies[0]["track_id"] is not None
    assert replies[1] == "Modo desconocido"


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
