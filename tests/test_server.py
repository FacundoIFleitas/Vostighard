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
    assert client.get("/api/v1/me").json() == {"device": "Celular"}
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
