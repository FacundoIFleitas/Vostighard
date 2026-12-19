"""Follows somebody else's jam with this PC's own mpv: the original file, placed so that it sounds
at the same second as there. The playback speed is never touched (it would resample the music)."""
import queue
import statistics
import threading
import time

import mpv
from PySide6.QtCore import QObject, Qt, QTimer, Signal

from player.jam_client import JamClient, JamError
from server.covers import thumbnail

POLL_SECONDS = 1.0
JUMP_LEAD, MAX_LEAD = 0.5, 8.0      # how far ahead of the other PC to load, to have time
READY_MS = 10_000
TICK_MS = 100
SETTLE_SECONDS = 0.8
# A correction is a short silence: be strict right after starting, then only if it gets audible.
FINE, FINE_TRIES, TOLERANCE = 0.02, 2, 0.06
JUMPED = 0.15
READINGS = 7
MAX_FAILURES = 3


class JamFollower(QObject):
    joined = Signal(str)            # the name one got
    news = Signal(dict)             # the jam's state, as the server tells it
    track_changed = Signal(object)  # dict, or None when nothing plays
    cover = Signal(int, bytes)      # track id, JPEG
    paused = Signal(bool)
    position = Signal(float, float)
    drift = Signal(object)          # seconds from the other PC; None while getting in step
    notice = Signal(str)
    sending = Signal(str, int)      # title and percentage of the track being lent
    sent = Signal(str)
    not_sent = Signal(str)
    ended = Signal(str)             # it is over, and why ("" if the user left)

    # from the network's and mpv's threads, delivered on the GUI thread
    _news = Signal(dict, float)
    _failed = Signal(str, bool)
    _file_started = Signal(int)
    _file_ended = Signal(int, int)
    _restarted = Signal()
    _answered = Signal(object, object)

    def __init__(self, engine, link, name):
        """Raises JamError if link is not a jam's."""
        super().__init__()
        self.engine, self.player = engine, engine.player
        self.client = JamClient(link)
        self.name = name
        self.active = False
        self.listening = True
        self.state = None               # the last news it acted on
        self.latest = None              # the last news
        self.track = self.next = None
        self.playing_id = self.next_id = None
        self.offset = self.zero = 0.0
        self.zeros, self.drifts = [], []
        self.duration = 0.0
        self.start_delay = 0.03         # from unpausing until it really moves; learned
        self.lead = JUMP_LEAD
        self.target = 0.0
        self.placing = self.waiting = self.started_now = False
        self.fine_left = 0
        self.settled = self.retry_at = 0.0
        self.failures = 0
        self.left, self.left_at = None, 0.0   # the track that ended here by itself, and when
        self.cover_wanted = None
        self.stop_event = threading.Event()
        self.outbox = queue.SimpleQueue()
        self.sender = None
        self.orders = queue.SimpleQueue()   # for the network thread: (call, done, refused)

        self._news.connect(self._follow)
        self._failed.connect(self._network_failed)
        self._file_started.connect(self._on_file_started)
        self._file_ended.connect(self._on_file_ended)
        self._restarted.connect(self._on_restarted)
        self._answered.connect(lambda reply, value: reply(value) if self.active and reply is not None else None)
        self.ticker = QTimer(self)
        self.ticker.setInterval(TICK_MS)
        self.ticker.timeout.connect(self._tick)
        self.go = QTimer(self)
        self.go.setSingleShot(True)
        self.go.setTimerType(Qt.PreciseTimer)
        self.go.timeout.connect(self._unpause)
        self.late = QTimer(self)
        self.late.setSingleShot(True)
        self.late.timeout.connect(self._took_too_long)

    # ----- coming and going -----

    def start(self):
        self.active = True
        threading.Thread(target=self._network, name="jam", daemon=True).start()

    def _enter(self, name):
        """Already in: from now on mpv is the jam's."""
        self.engine.lend(self._taken_back)
        self.player["http-header-fields"] = [f"Cookie: guest={self.client.token}"]
        self.callbacks = [
            self.player.event_callback("start-file")(lambda e: self._file_started.emit(e.data.playlist_entry_id)),
            self.player.event_callback("end-file")(
                lambda e: self._file_ended.emit(e.data.playlist_entry_id, e.data.reason)),
            self.player.event_callback("playback-restart")(lambda _e: self._restarted.emit())]
        self.ticker.start()
        self.joined.emit(name)

    def leave(self, why=""):
        self._stop(why, give_back=True)

    def _taken_back(self):
        """The user played something of their own."""
        self._stop("", give_back=False)

    def _stop(self, why, give_back):
        if not self.active:
            return
        self.active = False
        self.stop_event.set()
        self.orders.put(None)
        self.outbox.put(None)
        self.ticker.stop()
        self._cancel()
        if self.callbacks:
            for callback in self.callbacks:
                callback.unregister_mpv_events()
            self.player["http-header-fields"] = []   # the token is only for that server
            if give_back:
                self.engine.take_back()
        self.ended.emit(why)

    callbacks = ()

    # ----- network thread -----

    def _network(self):
        client = self.client
        try:
            for _ in range(8):
                self.clock_offset = client.read_clock()
            name = client.join(self.name)
        except JamError as e:
            self._failed.emit(str(e), True)
            client.close()
            return
        self._joined_name = name
        tries, cover_of = 0, None
        while not self.stop_event.is_set():
            try:
                if tries % 5 == 0:
                    self.clock_offset = client.read_clock()
                self._news.emit(client.state(), self.clock_offset)
                wanted = self.cover_wanted
                if wanted is not None and wanted != cover_of:
                    cover_of = wanted
                    self._fetch_cover(wanted)
            except JamError as e:
                if e.status in (404, 429):
                    self._failed.emit(str(e), True)
                    break
                self._failed.emit(str(e), False)
            tries += 1
            self._run_orders(time.monotonic() + POLL_SECONDS)
        client.close()

    def _run_orders(self, until):
        """The user's orders until it is time to ask again; at once if one changed something."""
        while not self.stop_event.is_set():
            try:
                order = self.orders.get(timeout=max(0.0, until - time.monotonic()))
            except queue.Empty:
                return
            if order is None:
                return
            call, done, refused = order
            try:
                self._answered.emit(done, call())
            except JamError as e:
                self._answered.emit(refused, str(e))
            if call.__name__ != "search":
                return

    def _fetch_cover(self, track_id):
        try:
            self.cover.emit(track_id, self.client.cover(track_id))
        except JamError as e:
            if e.status is None:
                raise

    def _network_failed(self, text, final):
        if not self.active:
            return
        if final:
            self._stop(text, give_back=True)
        else:
            self.notice.emit(f"{text}. Reintentando…")

    # ----- orders: done(answer) or refused(text) run later on the GUI thread -----

    def _order(self, name, value, done, refused):
        def call():
            return getattr(self.client, name)(value)
        call.__name__ = name
        self.orders.put((call, done, refused))

    def search(self, text, done, refused):
        self._order("search", text, done, refused)

    def add(self, track_id, done, refused):
        self._order("add", track_id, done, refused)

    def take_out(self, entry, done, refused):
        self._order("take_out", entry, done, refused)

    def may_lend(self):
        return self.latest is not None and self.latest["lending"]

    def lend(self, tracks):
        """Send tracks of one's own library, one after the other."""
        for t in tracks:
            self.outbox.put(dict(t))
        if self.sender is None:
            self.sender = threading.Thread(target=self._send, name="jam-lend", daemon=True)
            self.sender.start()

    def _send(self):
        while (track := self.outbox.get()) is not None and not self.stop_event.is_set():
            title, last = track["title"], [-1]

            def progress(fraction):
                if self.stop_event.is_set():
                    raise JamError("")
                percentage = int(fraction * 100)
                if percentage != last[0]:
                    last[0] = percentage
                    self.sending.emit(title, percentage)
            try:
                cover = thumbnail("album", {"path": track["album_path"]}, 640)
                self.client.lend(track["path"], title, track["artist"], track["album"], cover, progress)
            except JamError as e:
                if not self.stop_event.is_set():
                    self.not_sent.emit(str(e))
            else:
                self.sent.emit(title)

    def may_control(self):
        return self.latest is not None and self.latest["control"]

    def control(self, action, refused):
        self._order("control", action, None, refused)

    # ----- the other PC's news -----

    def expected(self):
        """The second that is coming out of the other PC's speakers right now."""
        return time.monotonic() + self.offset - self.zero

    def _follow(self, news, offset):
        if not self.active:
            return
        if not self.callbacks:
            self._enter(self._joined_name)
        if news["me"] is None:
            self._stop("Ya no estás en la jam", give_back=True)
            return
        self.offset = offset
        self.notice.emit("")
        self.latest = news
        self.news.emit(news)
        track, position = news["track"], news["position"]
        track_id = track and track["id"]
        if track_id is not None and track_id == self.left and time.monotonic() - self.left_at < 3:
            return   # the PC is a moment behind: do not go back to the track that just ended here
        changed = track_id != (self.track and self.track["id"])
        if changed and self._about_to_go_on_to(track_id):
            return
        if track is not None and position is None and not news["paused"]:
            return   # loading or seeking: it will say where in a moment
        was_paused = self.state is not None and self.state["paused"]
        self.state = news
        jumped = False
        if track is not None:
            zero = news["at"] - (position or 0.0)
            jumped = abs(zero - self.zero) > JUMPED
            if changed or jumped or was_paused or news["paused"]:
                self.zeros, self.drifts = [], []
            self.zeros = [*self.zeros[-8:], zero]
            self.zero = statistics.median(self.zeros)
        if changed:
            self._cancel()
            self.failures = 0
            self._show(track)
        if track is None:
            self._silence()
        elif news["paused"]:
            self._cancel()
            self.player.pause = True
        elif changed or jumped or was_paused:
            self.fine_left = FINE_TRIES
            self._place()
        self.paused.emit(self.is_paused())
        self._preload(news["next"])

    def _about_to_go_on_to(self, track_id):
        """The PC changed tracks a few milliseconds before this one: mpv is about to, without a gap."""
        if self.next_id is None or self.next["id"] != track_id or self.placing or self.player.pause:
            return False
        heard, _ = self.engine.heard_now()
        return heard is not None and 0 <= self.duration - heard < 1.0

    def _show(self, track):
        self.track = track
        self.duration = (track["duration"] or 0.0) if track else 0.0
        self.cover_wanted = track and track["id"]
        self.track_changed.emit(track)

    def is_paused(self):
        return not self.listening or self.state is None or self.state["track"] is None or self.state["paused"]

    def listen(self, on):
        """Off: the jam goes on, silent here."""
        if on == self.listening or not self.active:
            return
        self.listening = on
        if on:
            self.fine_left = FINE_TRIES
            if not self.is_paused():
                self._place()
                self._preload(self.state["next"])
        else:
            self._silence()
        self.paused.emit(self.is_paused())

    # ----- mpv -----

    def _load(self, track, mode, start=0.0):
        result = self.player.command("loadfile", url=self.client.track_url(track["id"]), flags=mode,
                                     options=f"start={start:.3f}")
        return result["playlist_entry_id"]

    def _silence(self):
        self._cancel()
        self.playing_id = self.next_id = self.next = None
        self.player.stop()

    def _preload(self, track):
        """What comes next waits in mpv's playlist, so it goes on by itself without a gap."""
        if self.playing_id is None:
            return
        if (track and track["id"]) == (self.next and self.next["id"]) and (self.next_id is None) == (track is None):
            return
        self.player.playlist_clear()   # everything but what plays
        self.next, self.next_id = track, self._load(track, "append") if track else None

    def _cancel(self):
        self.placing = self.waiting = False
        self.go.stop()
        self.late.stop()

    def _place(self, lead=JUMP_LEAD):
        """Go to a point slightly ahead of the other PC; _on_restarted starts it when that gets there."""
        self._cancel()
        if not self.listening or self.track is None:
            return
        self.lead = lead
        self.target = max(0.0, self.expected() + lead)
        if self.duration and self.target > self.duration - 0.3:
            return   # it ends here: the next one is about to come
        self.placing = self.waiting = True
        self.drifts = []
        self.drift.emit(None)
        self.player.pause = True
        if self.playing_id is not None and self.playing_track == self.track["id"]:
            self.player.seek(self.target, reference="absolute", precision="exact")
        else:
            self.next = self.next_id = None
            self.playing_id = self._load(self.track, "replace", self.target)
            self.playing_track = self.track["id"]
            self._preload(self.state["next"])
        self.late.start(READY_MS)

    playing_track = None

    def _on_restarted(self):
        if not self.waiting or self.player.seeking:
            return
        position = self.player.time_pos
        if position is None or abs(position - self.target) > 0.5:
            return   # from an earlier seek
        self.waiting = False
        self.late.stop()
        wait = self.target - self.expected() - self.start_delay
        if wait < 0:   # it took longer than that to load: aim further ahead
            self._place(min(self.lead * 2, MAX_LEAD))
            return
        self.go.start(max(0, int(wait * 1000) - 4))

    def _took_too_long(self):
        self._place(min(self.lead * 2, MAX_LEAD))

    def _unpause(self):
        limit = time.monotonic() + 0.01   # the last milliseconds, without the timer's slack
        while self.target - self.expected() > self.start_delay and time.monotonic() < limit:
            pass
        self.player.pause = False
        self.placing = False
        self.started_now = True
        self.settled = time.monotonic() + SETTLE_SECONDS

    def _on_file_started(self, entry_id):
        if entry_id != self.next_id:
            return
        # mpv went on by itself: the other PC is doing the same right now
        self.left, self.left_at = self.track["id"], time.monotonic()
        self.zero += self.duration
        self.zeros, self.drifts = [], []
        self.playing_id, self.playing_track = entry_id, self.next["id"]
        track, self.next, self.next_id = self.next, None, None
        self.state = {**self.state, "track": track, "next": None}
        self.settled = time.monotonic() + SETTLE_SECONDS
        self.started_now = False
        self.failures = 0
        self._show(track)

    def _on_file_ended(self, entry_id, reason):
        if entry_id != self.playing_id:
            return
        if reason == mpv.MpvEventEndFile.ERROR:
            self.failures += 1
            self.retry_at = time.monotonic() + 2
            self._silence()
            self.notice.emit(f"No se pudo reproducir «{self.track['title']}»" if self.failures >= MAX_FAILURES
                             else "Se cortó la música. Reintentando…")
        elif self.next_id is None and not self.waiting:
            self.playing_id = None

    def _tick(self):
        if self.track is None:
            return
        now = time.monotonic()
        if self.state["paused"]:
            self.position.emit(self.state["position"] or 0.0, self.duration)
            return
        expected = self.expected()
        self.position.emit(min(max(0.0, expected), self.duration or expected), self.duration)
        if not self.listening or self.placing:
            return
        if self.playing_id is None:
            if self.failures < MAX_FAILURES and now > self.retry_at and expected < self.duration - 1:
                self._place()
            return
        self.duration = self.player.duration or self.duration
        heard, at = self.engine.heard_now()
        if now < self.settled or heard is None or self.duration - heard < 1.2:
            self.drifts = []
            return
        self.drifts = [*self.drifts[1 - READINGS:], heard - (at + self.offset - self.zero)]
        if len(self.drifts) == READINGS:
            self._correct(statistics.median(self.drifts))

    def _correct(self, drift):
        if self.started_now:   # how late unpausing really was, for the next time
            self.started_now = False
            if abs(drift) < 0.4:
                self.start_delay = min(0.4, max(0.0, self.start_delay - drift * 0.7))
        self.drift.emit(drift)
        if abs(drift) > TOLERANCE:
            self.fine_left = max(self.fine_left, 1)
            self._place()
        elif abs(drift) > FINE and self.fine_left > 0:
            self.fine_left -= 1
            self._place()
