import asyncio
import json
import threading

import pytest
import uvicorn

from core import jam_files, stats
from core.jam_files import clean, lent_track
from player.jam_client import JamClient, JamError
from server import jam_upload
from server.app import create_app
from server.desktop import Desktop
from server.jam_upload import UploadRefused, check_size, receive
from tests.test_ui import audio_root, qapp, wait_for, window, write_tone   # noqa: F401 (fixtures)

JPEG = b"\xff\xd8\xff" + b"c" * 500


def message(audio=b"a" * 3000, cover=JPEG, **head):
    head = {"title": "T", "artist": "A", "album": "D", "format": "flac", "cover": len(cover), **head}
    return json.dumps(head).encode() + b"\n" + cover + audio


def arrive(data, folder, piece=700, length=None):
    async def chunks():
        for i in range(0, len(data), piece):
            yield data[i:i + piece]
    return asyncio.run(receive(chunks(), len(data) if length is None else length, folder))


@pytest.mark.parametrize("piece", [1, 7, 700, 100_000])
def test_a_file_arrives_untouched_however_it_is_cut(tmp_path, piece):
    audio = bytes(range(256)) * 12
    path, names = arrive(message(audio), tmp_path, piece)
    assert path.read_bytes() == audio and path.suffix == ".flac"
    assert (path.parent / "cover.jpg").read_bytes() == JPEG and names["title"] == "T"


@pytest.mark.parametrize("data", [
    b"x" * 20_000, b"no es json\n", b"[]\n", message(format="exe"), message(format="../x.flac"), message(cover=b"", **{})[:-3000] + b"",
    message(format="flac").replace(b'"cover": 503', b'"cover": -1'), message()[:200]])
def test_what_is_not_a_track_leaves_nothing_behind(tmp_path, data):
    if data.startswith(b"{") and data.endswith(b"\n"):   # a header and an empty file: refused later, by the desktop
        path, _ = arrive(data, tmp_path)
        with pytest.raises(ValueError):
            lent_track(path, tmp_path, "T", "A", "D")
        return
    with pytest.raises(UploadRefused):
        arrive(data, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_half_a_file_or_too_much_leaves_nothing_behind(tmp_path):
    data = message()
    for length in (len(data) + 1, len(data) - 1):
        with pytest.raises(UploadRefused):
            arrive(data, tmp_path, length=length)
    assert list(tmp_path.iterdir()) == []


def test_sizes_are_checked_before_reading(tmp_path, monkeypatch):
    for length in (None, 0, jam_upload.MAX_FILE + 1):
        with pytest.raises(UploadRefused):
            check_size(length, tmp_path)
    check_size(1000, tmp_path)
    monkeypatch.setattr(jam_upload, "SPARE_SPACE", 1 << 60)
    with pytest.raises(UploadRefused, match="lugar"):
        check_size(1000, tmp_path)


def test_names_and_places_of_lent_tracks(tmp_path):
    assert clean(" <img src=x>\n\x00 b ", "?") == "‹img src=x› b" and clean("\u200b", "?") == "?"
    folder = tmp_path / "jam"
    write_tone(folder / "uno" / "tema.wav")
    t = lent_track(folder / "uno" / "tema.wav", folder, "<b>T", "", None)
    assert t["id"] < 0 and t["title"] == "‹b›T" and t["artist"] == "Artista desconocido" and t["duration"] > 1
    assert lent_track(folder / "uno" / "tema.wav", folder, "T", "A", "D")["id"] < t["id"]
    write_tone(tmp_path / "afuera" / "tema.wav")
    (folder / "dos").mkdir()
    (folder / "dos" / "tema.flac").write_bytes(b"nada")
    for path in (tmp_path / "afuera" / "tema.wav", folder / "uno" / ".." / ".." / "afuera" / "tema.wav",
                 folder / "dos" / "tema.flac"):
        with pytest.raises(ValueError):
            lent_track(path, folder, "T", "A", "D")


@pytest.fixture
def jam(window):   # noqa: F811
    """The real desktop behind the real server; the test is a guest."""
    key = window.remote.handle("jam", {"on": True})["jam"]
    assert window.remote_server.listening
    server = uvicorn.Server(uvicorn.Config(create_app(window.db_path, cover_cache=window.jam_folder.parent / "t",
                                                      desktop=Desktop(window.remote_server.where)),
                                           host="127.0.0.1", port=0, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    assert wait_for(lambda: server.started)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield lambda: JamClient(f"http://127.0.0.1:{port}/jam/{key}")
    server.should_exit = True


def outside(call):
    """Run a guest's call in another thread while the desktop's loop turns."""
    result = []

    def run():
        try:
            result.append(call())
        except JamError as e:
            result.append(e)
    threading.Thread(target=run, daemon=True).start()
    assert wait_for(lambda: result, 15)
    return result[0]


def test_a_lent_track_sounds_and_leaves_no_trace(window, jam, tmp_path):   # noqa: F811
    ana, engine = jam(), window.engine
    outside(lambda: ana.join("Ana"))
    window._play_collection(window.cid)
    write_tone(tmp_path / "mio" / "x.wav", seconds=40)
    mine = tmp_path / "mio" / "x.wav"

    def lend():
        return outside(lambda: ana.lend(mine, "Mi <b>tema", "Yo", "Disco", JPEG, lambda _f: None))
    assert "no se pueden" in str(lend()) and not list(window.jam_folder.glob("*/*"))
    window.remote.jam.lending = True
    assert wait_for(lambda: outside(ana.state)["lending"])
    assert lend() is None
    lent = engine.order.queue[0]
    assert lent["title"] == "Mi ‹b›tema" and open(lent["path"], "rb").read() == mine.read_bytes()
    state = outside(ana.state)
    assert state["queue"][0]["track"]["id"] == lent["id"] and state["queue"][0]["by"] == "Ana" and state["lending"]
    assert "path" not in json.dumps(state) and str(window.jam_folder) not in json.dumps(state)

    engine.next()
    assert engine.current["id"] == lent["id"] and window.np_title.text() == lent["title"]
    window.btn_queue.setChecked(True)   # draws it in the queue
    assert wait_for(lambda: engine.position_now() > 0.3)
    assert outside(lambda: ana.request("GET", f"/tracks/{lent['id']}")[1]) == mine.read_bytes()
    assert window.remote.handle("state", {})["lent_track"]["title"] == lent["title"]
    engine.seek(35)
    assert wait_for(lambda: engine._max_pos > 34)
    engine.next()                       # listened to: it must not reach the statistics
    assert stats.of_tracks(window.con, [lent["id"]]) == {}

    assert lend() is None and len(list(window.jam_folder.iterdir())) == 2
    waiting = engine.order.queue[0]
    window.remote.cmd_jam(False)
    assert engine.order.queue == [] and not window.jam_folder.joinpath(waiting["path"]).exists()
    assert list(window.jam_folder.iterdir()) == []


def test_a_broken_file_is_refused_and_deleted(window, jam, tmp_path):   # noqa: F811
    ana = jam()
    outside(lambda: ana.join("Ana"))
    window.remote.jam.lending = True
    broken = tmp_path / "x.flac"
    broken.write_bytes(b"nada" * 100)
    assert "reproducir" in str(outside(lambda: ana.lend(broken, "T", "A", "D", None, lambda _f: None)))
    assert window.engine.order.queue == [] and list(window.jam_folder.iterdir()) == []
