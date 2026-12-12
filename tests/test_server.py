import pytest
from fastapi.testclient import TestClient
from PySide6.QtGui import QColor, QImage

from core import collection as col
from core import folders as fo
from core.database import connect
from core.importer import import_library
from server import devices
from server.app import create_app, open_db


@pytest.fixture
def setup(tmp_path, library):
    db = tmp_path / "s.db"
    con = connect(db)
    import_library(con, library)
    token = devices.pair(con, "Celular")
    client = TestClient(create_app(db, cover_cache=tmp_path / "covers"))
    client.headers["Authorization"] = f"Bearer {token}"
    return client, con, library


def ids(con, table, column, value):
    return con.execute(f"SELECT id FROM {table} WHERE {column} = ?", (value,)).fetchone()[0]


def test_everything_but_info_needs_a_paired_device(setup):
    client, con, _ = setup
    stranger = TestClient(client.app)
    assert stranger.get("/api/v1/info").json()["api"] == 1
    for url in ("/api/v1/me", "/api/v1/library", "/api/v1/tracks/1/stream", "/api/v1/covers/artist/1"):
        assert stranger.get(url).status_code == 401
        assert stranger.get(url, headers={"Authorization": "Bearer inventada"}).status_code == 401
    assert client.get("/api/v1/me").json() == {"device": "Celular", "guest": False}
    assert devices.list_all(con)[0]["last_seen"] is not None


def test_revoked_device_is_locked_out(setup):
    client, con, _ = setup
    assert devices.revoke(con, devices.list_all(con)[0]["id"])
    assert client.get("/api/v1/me").status_code == 401


def test_only_a_hash_of_the_token_is_stored(setup):
    client, con, _ = setup
    token = client.headers["Authorization"][7:]
    assert token not in con.execute("SELECT token_hash FROM devices").fetchone()[0]


def test_no_api_docs_are_published(setup):
    client, _, _ = setup
    for url in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(url).status_code == 404


def test_library_with_folders(setup):
    client, con, _ = setup
    pappo = ids(con, "artists", "name", "Pappo")
    folder = fo.create(con, "Blues", [pappo, ids(con, "artists", "name", "Pappo's Blues")])
    data = client.get("/api/v1/library").json()
    assert data["folders"] == [{"id": folder, "name": "Blues"}]
    assert [(a["name"], a["folder_id"]) for a in data["artists"]] == [
        ("Pappo", folder), ("Pappo's Blues", folder), ("Spinetta", None)]

    artist = client.get(f"/api/v1/artists/{pappo}").json()
    assert artist["folder_id"] == folder
    assert [a["title"] for a in artist["albums"]] == ["Pappo's Blues Vol 1"]
    album = client.get(f"/api/v1/albums/{artist['albums'][0]['id']}").json()
    assert album["artist"] == "Pappo"
    assert [(t["title"], t["format"]) for t in album["tracks"]] == [
        ("01 - Algo ha cambiado", "flac"), ("02 - Hansen", "flac")]
    assert client.get("/api/v1/artists/9999").status_code == 404


def test_collections_and_search(setup):
    client, con, _ = setup
    cid = col.create(con, "Blues")
    col.add(con, cid, "artist", ids(con, "artists", "name", "Pappo"))
    col.exclude(con, cid, "track", ids(con, "tracks", "title", "02 - Hansen"))
    assert client.get("/api/v1/collections").json() == [{"id": cid, "name": "Blues", "tracks": 1}]
    data = client.get(f"/api/v1/collections/{cid}").json()
    assert [a["name"] for a in data["artists"]] == ["Pappo"]
    assert data["excluded"] == [{"kind": "track", "id": ids(con, "tracks", "title", "02 - Hansen")}]
    assert client.get("/api/v1/collections/9999").status_code == 404
    found = client.get("/api/v1/search", params={"q": "manana"}).json()   # no accents needed
    assert [a["title"] for a in found["albums"]] == ["Un mañana"]


def test_stream_supports_ranges(setup):
    client, con, library = setup
    path = library / "Pappo/[1971] Pappo's Blues Vol 1/01 - Algo ha cambiado.flac"
    path.write_bytes(bytes(range(256)) * 40)
    track = ids(con, "tracks", "path", str(path))
    whole = client.get(f"/api/v1/tracks/{track}/stream")
    assert whole.status_code == 200
    assert whole.headers["content-type"] == "audio/flac"
    assert whole.headers["accept-ranges"] == "bytes"
    assert whole.content == path.read_bytes()
    part = client.get(f"/api/v1/tracks/{track}/stream", headers={"Range": "bytes=100-199"})
    assert part.status_code == 206
    assert part.content == path.read_bytes()[100:200]
    path.unlink()
    assert client.get(f"/api/v1/tracks/{track}/stream").status_code == 404


def test_covers_are_thumbnails(setup, tmp_path):
    client, con, library = setup
    big = QImage(1200, 800, QImage.Format_RGB32)
    big.fill(QColor("#D9822B"))
    big.save(str(library / "Pappo" / "folder.jpg"))
    pappo = ids(con, "artists", "name", "Pappo")
    response = client.get(f"/api/v1/covers/artist/{pappo}", params={"size": 300})
    assert response.headers["content-type"] == "image/jpeg"
    thumb = QImage.fromData(response.content)
    assert (thumb.width(), thumb.height()) == (320, 213)   # whole image, never cropped
    assert client.get(f"/api/v1/covers/artist/{pappo}", params={"size": 300}).content == response.content
    spinetta = ids(con, "artists", "name", "Spinetta")
    assert client.get(f"/api/v1/covers/artist/{spinetta}").status_code == 404
    assert client.get(f"/api/v1/covers/disco/{pappo}").status_code == 404


def test_a_request_connection_can_be_closed_from_another_thread(tmp_path):
    import threading
    connect(tmp_path / "t.db").close()
    con = open_db(tmp_path / "t.db")
    errors = []

    def close():
        try:
            con.close()
        except Exception as e:
            errors.append(e)

    closer = threading.Thread(target=close)
    closer.start()
    closer.join()
    assert errors == []


def start(client, **body):
    response = client.post("/api/v1/session", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_album_plays_in_order_with_the_next_track_announced(setup):
    client, con, _ = setup
    album = ids(con, "albums", "title", "Pappo's Blues Vol 1")
    state = start(client, kind="album", id=album, mode="sequential")
    assert state["current"]["title"] == "01 - Algo ha cambiado"
    assert state["next"]["title"] == "02 - Hansen"
    assert "path" not in state["current"]
    state = client.post("/api/v1/session/next").json()
    assert state["current"]["title"] == "02 - Hansen"
    assert client.post("/api/v1/session/previous").json()["current"]["title"] == "01 - Algo ha cambiado"
    assert client.post("/api/v1/session/previous").json()["current"] is None   # nothing before: restart


def test_start_from_a_track_and_queue_first(setup):
    client, con, _ = setup
    hansen = ids(con, "tracks", "title", "02 - Hansen")
    state = start(client, kind="artist", id=ids(con, "artists", "name", "Pappo"), mode="sequential", track_id=hansen)
    assert state["current"]["id"] == hansen
    boogie = ids(con, "tracks", "title", "01 - Stratocaster boogie")
    state = client.post("/api/v1/session/queue", json={"track_ids": [boogie], "next": True}).json()
    assert state["next"]["id"] == boogie and state["queued"] == 1
    assert client.post("/api/v1/session/next").json()["current"]["id"] == boogie


def test_decay_in_a_collection_shares_weights_and_plays_with_the_desktop(setup):
    client, con, _ = setup
    cid = col.create(con, "Todo")
    for name in ("Pappo", "Pappo's Blues", "Spinetta"):
        col.add(con, cid, "artist", ids(con, "artists", "name", name))
    state = start(client, kind="collection", id=cid, mode="decay")
    first = state["current"]["id"]
    assert client.post("/api/v1/session/listened", json={"track_id": first}).json() == {"ok": True}
    saved = {r[0]: r[1] for r in con.execute("SELECT track_id, weight FROM track_weights WHERE collection_id = ?", (cid,))}
    assert saved[first] < 1.0 and max(saved.values()) == 1.0
    assert con.execute("SELECT plays FROM play_stats WHERE track_id = ?", (first,)).fetchone()[0] == 1
    other = next(r[0] for r in con.execute("SELECT id FROM tracks") if r[0] != first)
    assert client.post("/api/v1/session/listened", json={"track_id": other}).status_code == 400   # never played here


def test_changing_mode_keeps_the_current_track(setup):
    client, con, _ = setup
    album = ids(con, "albums", "title", "Un mañana")
    state = start(client, kind="album", id=album, mode="sequential")
    current = state["current"]["id"]
    state = client.post("/api/v1/session/mode", json={"mode": "shuffle"}).json()
    assert state["mode"] == "shuffle" and state["current"]["id"] == current
    assert client.post("/api/v1/session/mode", json={"mode": "inventado"}).status_code == 400


def test_session_errors(setup):
    client, con, _ = setup
    assert client.post("/api/v1/session/next").status_code == 404   # nothing playing yet
    assert client.post("/api/v1/session", json={"kind": "disco", "id": 1}).status_code == 400
    assert client.post("/api/v1/session", json={"kind": "album", "id": 9999}).status_code == 400
    cid = col.create(con, "Vacía")
    assert client.post("/api/v1/session", json={"kind": "collection", "id": cid}).status_code == 400
    album = ids(con, "albums", "title", "Un mañana")
    other = ids(con, "tracks", "title", "02 - Hansen")
    assert client.post("/api/v1/session", json={"kind": "album", "id": album, "track_id": other}).status_code == 400


def test_each_device_has_its_own_session(setup):
    client, con, _ = setup
    other = TestClient(client.app)
    other.headers["Authorization"] = f"Bearer {devices.pair(con, 'Tablet')}"
    start(client, kind="album", id=ids(con, "albums", "title", "Un mañana"), mode="sequential")
    assert other.post("/api/v1/session/next").status_code == 404
    assert TestClient(client.app).post("/api/v1/session/next").status_code == 401


def test_queue_view_jump_and_dequeue(setup):
    client, con, _ = setup
    album = ids(con, "albums", "title", "Pappo's Blues Vol 1")
    start(client, kind="album", id=album, mode="sequential")
    boogie = ids(con, "tracks", "title", "01 - Stratocaster boogie")
    hansen = ids(con, "tracks", "title", "02 - Hansen")
    client.post("/api/v1/session/queue", json={"track_ids": [boogie]})
    rows = client.get("/api/v1/session/queue").json()
    assert {"header": "En cola"} in rows
    assert [(r["track"]["title"], r["state"]) for r in rows if "track" in r][:3] == [
        ("01 - Algo ha cambiado", "current"), ("01 - Stratocaster boogie", "queued"), ("02 - Hansen", "next")]
    assert all("path" not in r.get("track", {}) for r in rows)

    state = client.post("/api/v1/session/dequeue", json={"track_id": boogie}).json()
    assert state["queued"] == 0 and state["next"]["id"] == hansen
    assert client.post("/api/v1/session/dequeue", json={"track_id": boogie}).status_code == 400

    client.post("/api/v1/session/queue", json={"track_ids": [boogie]})
    state = client.post("/api/v1/session/jump", json={"track_id": boogie}).json()
    assert state["current"]["id"] == boogie and state["queued"] == 0
    assert client.post("/api/v1/session/jump", json={"track_id": 9999}).status_code == 400
    assert TestClient(client.app).get("/api/v1/session/queue").status_code == 401


def test_playing_tracks_carry_their_normalization_gains(setup):
    from core import loudness
    client, con, _ = setup
    album = ids(con, "albums", "title", "Pappo's Blues Vol 1")
    first, second = [r[0] for r in con.execute("SELECT id FROM tracks WHERE album_id = ? ORDER BY path", (album,))][:2]
    loudness.save(con, first, -12.0, 0.5, None)
    state = start(client, kind="album", id=album, mode="sequential")
    assert state["current"]["track_gain"] == -6.0
    assert state["current"]["album_gain"] == -6.0
    assert state["next"]["id"] == second and state["next"]["track_gain"] is None


class FakeDesktop:
    def __init__(self, con):
        self.first = con.execute("SELECT id FROM tracks ORDER BY id").fetchone()[0]
        self.calls, self.open = [], False

    def call(self, name, args=None):
        from server.desktop import DesktopClosed, DesktopError
        if not self.open:
            raise DesktopClosed()
        self.calls.append((name, args))
        if name == "mode" and args["mode"] == "loud":
            raise DesktopError("Modo desconocido")
        first = self.first
        if name == "view":
            return {"rows": [{"header": "En cola"}, {"track_id": first, "state": "queued"}]}
        if name == "snapshot":
            return {**self.snap, "track_id": self.snap["track_ids"][1], "position": 42.5, "paused": False}
        return {"track_id": first, "paused": False, "volume": 40}


@pytest.fixture
def remote(tmp_path, library):
    db = tmp_path / "r.db"
    con = connect(db)
    import_library(con, library)
    fake = FakeDesktop(con)
    fake.con = con
    client = TestClient(create_app(db, cover_cache=tmp_path / "covers", desktop=fake))
    client.headers["Authorization"] = f"Bearer {devices.pair(con, 'Celular')}"
    return client, fake


def test_remote_says_when_the_pc_app_is_closed(remote):
    client, fake = remote
    reply = client.get("/api/v1/remote")
    assert reply.status_code == 503 and "no tiene Vostighard abierto" in reply.json()["detail"]


def test_remote_commands_reach_the_desktop(remote):
    client, fake = remote
    fake.open = True
    state = client.post("/api/v1/remote/play", json={"kind": "album", "id": 1, "mode": "sequential"}).json()
    assert state["track"]["title"] and "path" not in state["track"]
    client.post("/api/v1/remote/next")
    client.post("/api/v1/remote/volume", json={"value": 70})
    assert client.post("/api/v1/remote/volume", json={"value": 170}).status_code == 422
    assert [c[0] for c in fake.calls] == ["play", "next", "volume"]
    assert fake.calls[0][1] == {"kind": "album", "id": 1, "mode": "sequential", "track_id": None}
    rows = client.get("/api/v1/remote/queue").json()
    assert rows[0] == {"header": "En cola"} and rows[1]["state"] == "queued" and rows[1]["track"]["id"]
    reply = client.post("/api/v1/remote/mode", json={"mode": "loud"})
    assert reply.status_code == 400 and reply.json()["detail"] == "Modo desconocido"


def test_remote_needs_a_paired_device(remote):
    client, fake = remote
    fake.open = True
    del client.headers["Authorization"]
    assert client.get("/api/v1/remote").status_code == 401
    assert client.post("/api/v1/remote/open").status_code == 401
    assert fake.calls == []


def test_desktop_link_over_a_private_dbus(tmp_path):
    import asyncio
    import json
    import subprocess
    import threading
    pytest.importorskip("dbus_next")
    from dbus_next.aio import MessageBus
    from player import remote as rem
    from server.desktop import Desktop, DesktopClosed, DesktopError

    daemon = subprocess.Popen(["dbus-daemon", "--session", "--print-address=1", "--nofork"],
                              stdout=subprocess.PIPE, text=True)
    address = daemon.stdout.readline().strip()
    try:
        link = Desktop(bus_address=address)
        with pytest.raises(DesktopClosed):
            link.call("state")

        async def handler(name, args):
            if name == "mode":
                raise ValueError("Modo desconocido")
            return {"echo": name, "args": args}

        ready = threading.Event()

        async def serve():
            bus = await MessageBus(bus_address=address).connect()
            bus.export(rem.OBJECT_PATH, rem.RemoteInterface(handler))
            await bus.request_name(rem.BUS_NAME)
            ready.set()
            await asyncio.sleep(10)

        threading.Thread(target=lambda: asyncio.run(serve()), daemon=True).start()
        assert ready.wait(5)
        assert link.call("seek", {"seconds": 3}) == {"echo": "seek", "args": {"seconds": 3}}
        with pytest.raises(DesktopError, match="Modo desconocido"):
            link.call("mode", {"mode": "x"})
        assert link.is_open()
    finally:
        daemon.terminate()
        daemon.wait()


def test_handoff_between_phone_and_pc(remote):
    client, fake = remote
    fake.open = True
    album = client.get("/api/v1/library").json()["artists"][0]
    album_id = client.get(f"/api/v1/artists/{album['id']}").json()["albums"][0]["id"]
    tracks = client.get(f"/api/v1/albums/{album_id}").json()["tracks"]
    ids = [t["id"] for t in tracks]
    assert client.post("/api/v1/handoff/to_pc", json={"position": 10}).status_code == 404   # nothing on the phone

    client.post("/api/v1/session", json={"kind": "album", "id": album_id, "mode": "sequential", "track_id": ids[1]})
    client.post("/api/v1/session/queue", json={"track_ids": [ids[0]]})
    client.post("/api/v1/handoff/to_pc", json={"position": 12.5, "playing": True})
    name, args = fake.calls[-1]
    assert name == "play" and args["kind"] == "tracks" and args["track_ids"] == ids
    assert args["track_id"] == ids[1] and args["queue_ids"] == [ids[0]] and args["position"] == 12.5
    assert args["mode"] == "sequential" and args["paused"] is False and args["collection_id"] is None

    fake.snap = {"track_ids": ids, "collection_id": None, "mode": "sequential", "queue_ids": [ids[0]]}
    reply = client.post("/api/v1/handoff/to_phone").json()
    assert reply["position"] == 42.5 and reply["playing"] is True
    assert reply["session"]["current"]["id"] == ids[1] and reply["session"]["next"]["id"] == ids[0]   # the queue first
    assert "track_gain" in reply["session"]["current"]
    assert reply["source"] == {"kind": "album", "id": album_id}
    assert fake.calls[-1][0] == "pause"
    assert client.post("/api/v1/session/next").json()["current"]["id"] == ids[0]


def test_collections_are_edited_from_the_phone_and_the_pc_hears_of_it(remote):
    client, fake = remote
    fake.open = True
    library = client.get("/api/v1/library").json()
    artist = library["artists"][0]["id"]
    albums = client.get(f"/api/v1/artists/{artist}").json()["albums"]
    tracks = client.get(f"/api/v1/albums/{albums[0]['id']}").json()["tracks"]

    assert client.post("/api/v1/collections", json={"name": "  "}).status_code == 400
    new = client.post("/api/v1/collections", json={"name": "Viaje"}).json()
    assert new["name"] == "Viaje" and ("collections_changed", {"id": None}) in fake.calls
    cid = new["id"]

    album_ref = {"kind": "album", "id": albums[0]["id"]}
    assert client.post(f"/api/v1/collections/{cid}/check", json={"refs": [album_ref]}).json()["already"] == 0
    added = client.post(f"/api/v1/collections/{cid}/add", json={"refs": [album_ref]}).json()
    assert added == {"added": len(tracks), "name": "Viaje"}
    assert fake.calls[-1] == ("collections_changed", {"id": cid})

    check = client.post(f"/api/v1/collections/{cid}/check", json={"refs": [{"kind": "track", "id": tracks[0]["id"]}]}).json()
    assert check["already"] == 1 and check["nothing_new"] and not check["direct"]
    artist_ref = {"kind": "artist", "id": artist}
    again = client.post(f"/api/v1/collections/{cid}/add", json={"refs": [artist_ref], "skip_repeated": True}).json()
    assert again["added"] == sum(len(client.get(f"/api/v1/albums/{a['id']}").json()["tracks"]) for a in albums) - len(tracks)

    client.post(f"/api/v1/collections/{cid}/take_out", json={"kind": "track", "id": tracks[0]["id"]})
    detail = client.get(f"/api/v1/collections/{cid}").json()
    assert {"kind": "track", "id": tracks[0]["id"]} in detail["excluded"]
    assert client.post(f"/api/v1/collections/{cid}/add", json={"refs": [{"kind": "album", "id": 99999}]}).status_code == 400
    assert client.post("/api/v1/collections/99999/add", json={"refs": [album_ref]}).status_code == 404


def test_editing_collections_works_with_the_pc_app_closed(remote):
    client, fake = remote
    cid = client.post("/api/v1/collections", json={"name": "Sin PC"}).json()["id"]
    artist = client.get("/api/v1/library").json()["artists"][0]["id"]
    assert client.post(f"/api/v1/collections/{cid}/add", json={"refs": [{"kind": "artist", "id": artist}]}).json()["added"] > 0

    album = client.get(f"/api/v1/artists/{artist}").json()["albums"][0]["id"]
    client.post(f"/api/v1/collections/{cid}/take_out", json={"kind": "album", "id": album})
    detail = client.get(f"/api/v1/collections/{cid}").json()
    assert detail["artists"] and {"kind": "album", "id": album} in detail["excluded"]
    client.post(f"/api/v1/collections/{cid}/include", json={"kind": "album", "id": album})
    assert {"kind": "album", "id": album} not in client.get(f"/api/v1/collections/{cid}").json()["excluded"]


def test_most_played_can_be_listed_and_played(setup):
    from core import stats
    client, con, _ = setup
    ids = [r[0] for r in con.execute("SELECT id FROM tracks ORDER BY id LIMIT 3")]
    for _ in range(3):
        stats.record(con, ids[2])
    stats.record(con, ids[0])
    rows = client.get("/api/v1/most_played").json()
    assert [(r["track"]["id"], r["plays"]) for r in rows] == [(ids[2], 3), (ids[0], 1)]
    state = start(client, kind="most_played", id=0, mode="sequential")
    assert state["current"]["id"] == ids[2] and state["next"]["id"] == ids[0]


def test_a_guest_listens_but_does_not_edit_control_the_pc_or_count_plays(remote):
    client, fake = remote
    fake.open = True
    con = fake.con
    guest = TestClient(client.app)
    guest.headers["Authorization"] = f"Bearer {devices.pair(con, 'Invitado', guest=True)}"
    assert guest.get("/api/v1/me").json() == {"device": "Invitado", "guest": True}

    cid = col.create(con, "Todo")
    col.add(con, cid, "artist", ids(con, "artists", "name", "Pappo"))
    state = start(guest, kind="collection", id=cid, mode="decay")
    assert guest.post("/api/v1/session/listened", json={"track_id": state["current"]["id"]}).json() == {"ok": True}
    assert con.execute("SELECT COUNT(*) FROM play_stats").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM track_weights").fetchone()[0] == 0
    assert guest.get(f"/api/v1/collections/{cid}").status_code == 200
    assert guest.get("/api/v1/most_played").status_code == 200

    album = {"kind": "album", "id": ids(con, "albums", "title", "Pappo's Blues Vol 1")}
    refused = [guest.post("/api/v1/collections", json={"name": "Mía"}),
               guest.post(f"/api/v1/collections/{cid}/add", json={"refs": [album]}),
               guest.post(f"/api/v1/collections/{cid}/take_out", json=album),
               guest.get("/api/v1/remote"), guest.post("/api/v1/remote/pause"), guest.post("/api/v1/remote/open"),
               guest.post("/api/v1/handoff/to_phone"), guest.post("/api/v1/handoff/to_pc", json={})]
    assert {r.status_code for r in refused} == {403}
    assert "invitado" in refused[0].json()["detail"]
    assert fake.calls == [] and len(col.list_all(con)) == 1

    devices.set_guest(con, devices.list_all(con)[-1]["id"], False)
    assert guest.get("/api/v1/remote").status_code == 200


def test_wrong_keys_from_one_address_are_slowed_down(setup):
    client, _, _ = setup
    from server import guard
    for _ in range(guard.ALLOWED_FAILURES):
        assert client.get("/api/v1/me", headers={"Authorization": "Bearer inventada"}).status_code == 401
    assert client.get("/api/v1/me", headers={"Authorization": "Bearer inventada"}).status_code == 429
    assert client.get("/api/v1/me").status_code == 429   # even the right key, from that address
    assert client.get("/api/v1/info").status_code == 200


def test_failed_keys_are_counted_per_address_and_forgotten():
    from server.guard import FailedKeys
    now = [0.0]
    keys = FailedKeys(allowed=3, window=60, clock=lambda: now[0])
    for _ in range(3):
        keys.failed("1.2.3.4")
    assert keys.blocked("1.2.3.4") and not keys.blocked("5.6.7.8")
    now[0] = 61
    assert not keys.blocked("1.2.3.4") and not keys.by_address


def test_behind_the_tailscale_proxy_the_forwarded_address_counts():
    from types import SimpleNamespace
    from server.guard import client_address

    def request(host, forwarded=None):
        headers = {"x-forwarded-for": forwarded} if forwarded else {}
        return SimpleNamespace(client=SimpleNamespace(host=host), headers=headers)

    assert client_address(request("127.0.0.1", "203.0.113.9")) == "203.0.113.9"
    assert client_address(request("127.0.0.1", "10.0.0.1, 203.0.113.9")) == "203.0.113.9"
    assert client_address(request("100.64.0.7", "203.0.113.9")) == "100.64.0.7"   # only the local proxy is trusted
    assert client_address(request("127.0.0.1")) == "127.0.0.1"


def test_how_tailscale_publishes_the_server(monkeypatch):
    import json
    import subprocess
    from types import SimpleNamespace
    from server import publish

    def tailscale(config):
        monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=json.dumps(config)))

    web = {"pc.tail.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}}}
    tailscale({})
    assert publish.status() is None
    tailscale({"Web": web})
    assert publish.status() == publish.PRIVATE
    tailscale({"Web": web, "AllowFunnel": {"pc.tail.ts.net:443": True}})
    assert publish.status() == publish.EASY

    assert publish.commands(publish.EASY, None) == [["tailscale", "funnel", "--bg", "--yes", "8765"]]
    assert publish.commands(publish.PRIVATE, None) == [["tailscale", "serve", "--bg", "--yes", "8765"]]
    assert publish.commands(publish.PRIVATE, publish.EASY)[0] == ["tailscale", "funnel", "--https=443", "off"]
    assert publish.CONSENT_LINK.search("visit:\n\n   https://login.tailscale.com/f/funnel?node=abc\n").group() \
        == "https://login.tailscale.com/f/funnel?node=abc"
