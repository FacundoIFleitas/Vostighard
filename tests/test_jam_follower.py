import threading
import time

import pytest
import uvicorn

from player import jam_client
from player.jam_client import JamClient, JamError, parse_link
from server.app import create_app
from server.desktop import DesktopError
from tests.test_ui import audio_root, qapp, wait, wait_for, window   # noqa: F401 (fixtures)

KEY = "k" * 22


@pytest.mark.parametrize("link", [
    "", "hola", f"http://pc.red.ts.net/jam/{KEY}", f"https://otro.com/jam/{KEY}", f"https://malo.com/.ts.net/jam/{KEY}",
    f"https://u@pc.red.ts.net/jam/{KEY}", "https://pc.red.ts.net/jam/corta", f"https://pc.red.ts.net/jam/{KEY}/state",
    f"https://pc.red.ts.net:x/jam/{KEY}", f"file:///jam/{KEY}"])
def test_only_a_jams_link_is_a_link(link):
    with pytest.raises(JamError, match="link"):
        parse_link(link)


def test_the_link_and_the_files_address():
    assert parse_link(f" https://PC.red.ts.net/jam/{KEY}/ \n") == ("https", "pc.red.ts.net", None, KEY)
    assert JamClient(f"http://127.0.0.1:99/jam/{KEY}").track_url(7) == f"http://127.0.0.1:99/jam/{KEY}/tracks/7"


def test_the_quickest_answer_sets_the_clock(monkeypatch):
    client = JamClient(f"https://pc.red.ts.net/jam/{KEY}")
    now = [100.0]
    trips = iter([0.4, 0.02, 0.6])   # the other clock is 1000 s ahead; a slow trip is lopsided

    def answer(*_):
        trip = next(trips)
        now[0] += trip
        return None, {"now": now[0] + 1000 - trip / 10}
    monkeypatch.setattr(client, "json", answer)
    monkeypatch.setattr(jam_client.time, "monotonic", lambda: now[0])
    offsets = [client.read_clock() for _ in range(3)]
    assert abs(offsets[1] - 1000) < 0.01 and offsets[2] == offsets[1]


class Host:
    """A server over a jam that a test moves by hand."""

    def __init__(self, window):
        con = window.con
        self.ids = [r[0] for r in con.execute("SELECT id FROM tracks ORDER BY id")]
        self.began, self.paused, self.stopped_at, self.people = time.monotonic(), False, 0.0, []
        self.track, self.next, self.key, self.orders = self.ids[0], self.ids[1], KEY, []
        self.queue, self.actions, self.control = [], [], False
        app = create_app(window.db_path, desktop=self)
        config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error")
        self.server = uvicorn.Server(config)
        threading.Thread(target=self.server.run, daemon=True).start()
        assert wait_for(lambda: self.server.started)
        port = self.server.servers[0].sockets[0].getsockname()[1]
        self.link = f"http://127.0.0.1:{port}/jam/{KEY}"

    def second(self):
        return self.stopped_at if self.paused else time.monotonic() - self.began

    def call(self, name, args=None):
        self.orders.append(name)
        if name == "jam_join":
            self.people.append({"id": 1, "name": args["name"], "token": "ficha", "here": True})
            return {"token": "ficha", "name": args["name"]}
        if name == "jam_add":
            if any(q["track_id"] == args["track_id"] for q in self.queue):
                raise DesktopError("Ese tema ya está en la cola")
            self.queue.append({"track_id": args["track_id"], "entry": len(self.queue) + 1, "by": "Ana", "person": 1})
            return {}
        if name == "jam_take_out":
            self.queue = [q for q in self.queue if q["entry"] != args["entry"]]
            return {}
        if name == "jam_control":
            self.actions.append(args["action"])
            return {}
        return {"jam": self.key, "track_id": self.track, "next_id": self.next, "heard": self.second(),
                "at": time.monotonic(), "paused": self.paused, "by": None, "control": self.control, "lending": False, "lent": [], "queue": list(self.queue),
                "people": list(self.people)}

    def at(self, second):
        self.began = time.monotonic() - second


@pytest.fixture
def host(window):   # noqa: F811
    h = Host(window)
    yield h
    if window.following is not None:
        window.following.leave()
    h.server.should_exit = True


def in_step(window, host, limit=0.15):   # noqa: F811
    heard, at = window.engine.heard_now()
    return heard is not None and not window.engine.player.pause and abs(heard - (at - host.began)) < limit


def test_following_a_jam_and_coming_back(window, host):   # noqa: F811
    window._play_collection(window.cid)
    engine = window.engine
    assert wait_for(lambda: engine.position_now() > 0.3)
    mine = engine.current["id"]
    window._open_jam()
    dialog = window.jam_dialog
    dialog.friend_link.setText(host.link)
    dialog.name.setText("Ana")
    host.at(0)
    dialog.enter.click()
    assert wait_for(lambda: in_step(window, host))
    assert window.np_title.text() == window.following.track["title"]
    assert engine.current is None and dialog.visiting.isVisible() and not dialog.intro.isVisible()
    assert window.btn_jam.isChecked() and not window.progress.isEnabled()
    with pytest.raises(ValueError, match="Primero"):
        window.remote.handle("jam", {"on": True})

    engine.next()                      # its own controls do not touch the jam
    engine.enqueue([engine.tracks[0]])
    assert window.following is not None and engine.order.queue == []
    assert "no habilitó" in window.toast.text()

    host.stopped_at, host.paused = host.second(), True
    assert wait_for(lambda: engine.player.pause)
    host.at(host.stopped_at)
    host.paused = False
    assert wait_for(lambda: in_step(window, host))

    window._toggle_play()              # only here
    assert wait_for(lambda: engine.player.idle_active) and window.following is not None
    window._toggle_play()
    host.track, host.next = host.ids[2], None
    host.at(0)
    assert wait_for(lambda: in_step(window, host) and window.following.track["id"] == host.ids[2])

    window.following.leave()
    assert window.following is None and engine.current["id"] == mine and engine.is_paused()
    assert not engine.player["http-header-fields"]
    assert window.progress.isEnabled() and not window.btn_jam.isChecked() and dialog.intro.isVisible()


def test_playing_something_of_ones_own_leaves_the_jam(window, host):   # noqa: F811
    window._follow_jam(host.link, "Ana")
    assert wait_for(lambda: in_step(window, host) or host.second() > 4)
    window._play_collection(window.cid)
    assert window.following is None and window.engine.current is not None
    assert wait_for(lambda: window.engine.position_now() > 0.2) and not window.engine.is_paused()


def test_the_jam_ends_there(window, host):   # noqa: F811
    window._open_jam()
    window.jam_dialog.friend_link.setText(host.link)
    window.jam_dialog.name.setText("Ana")
    window.jam_dialog.enter.click()
    assert wait_for(lambda: window.following.track is not None)
    host.key = "otra"
    assert wait_for(lambda: window.following is None)
    assert "terminó" in window.jam_dialog.entering.text() and window.jam_dialog.enter.isEnabled()
    assert window.np_title.text() == "Nada sonando"


def test_searching_queueing_and_controlling_from_the_window(window, host):   # noqa: F811
    window._open_jam()
    dialog = window.jam_dialog
    dialog.friend_link.setText(host.link)
    dialog.name.setText("Ana")
    dialog.enter.click()
    assert wait_for(lambda: dialog.visiting.isVisible() and dialog.visit_queue.count() == 1)   # what comes next
    assert not dialog.controls.isVisible() and not dialog.take_out.isEnabled()
    window._next()
    assert host.actions == []

    dialog.query.setText("tema 3 artaud")
    assert wait_for(lambda: dialog.results.count() == 1)
    dialog.results.selectAll()
    dialog.add.click()
    assert wait_for(lambda: len(host.queue) == 1 and dialog.visit_queue.count() == 2)
    assert "Agregaste" in dialog.answer.text()
    dialog.add.click()
    assert wait_for(lambda: "ya está" in dialog.answer.text())
    dialog.visit_queue.setCurrentRow(0)
    assert not dialog.take_out.isEnabled()     # nobody added that one
    dialog.visit_queue.setCurrentRow(1)
    dialog.take_out.click()
    assert wait_for(lambda: host.queue == [] and dialog.visit_queue.count() == 1)
    dialog.query.setText("zzzz")
    assert wait_for(lambda: "No hay temas" in dialog.answer.text()) and dialog.results.count() == 0

    host.control = True
    assert wait_for(lambda: dialog.controls.isVisible())
    window._next()
    dialog.pause_all.click()
    assert wait_for(lambda: host.actions == ["next", "pause"])
    dialog.leave.click()
    assert window.following is None and dialog.visit_queue.count() == 0 and dialog.query.text() == ""
