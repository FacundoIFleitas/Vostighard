import locale

import mpv
from PySide6.QtCore import QObject, Signal

from core import weights
from core.modes import MODES, DecayShuffle, Sequential

MIN_LISTEN_SECONDS = 30   # or half the track, if it is shorter
MAX_FAILURES = 5
MAX_HISTORY = 200


class Engine(QObject):
    """mpv + playback modes + weights + explicit queue."""

    track_changed = Signal(object)
    position = Signal(float, float)
    paused = Signal(bool)
    stopped = Signal()
    error = Signal(str)
    queue_changed = Signal()

    # Emitted from mpv's thread, delivered on the GUI thread.
    _ended = Signal()
    _pos = Signal(float)
    _pause = Signal(bool)

    def __init__(self, con):
        super().__init__()
        self.con = con
        self.tracks = []
        self.collection_id = None
        self.mode_name = "decay"
        self.mode = None
        self.current = None
        self.history = []
        self.hpos = -1
        self.queue = []
        self.upcoming = None
        self._max_pos = 0.0
        self._started = False
        self._failures = 0

        # Qt switches LC_NUMERIC to the system locale; libmpv crashes unless it is "C".
        locale.setlocale(locale.LC_NUMERIC, "C")
        self.player = mpv.MPV(vid="no", idle="yes")
        self._ended.connect(self._on_end)
        self._pos.connect(self._on_position)
        self._pause.connect(self.paused.emit)

        @self.player.property_observer("time-pos")
        def _observe_pos(_name, value):
            if value is not None:
                self._pos.emit(float(value))

        @self.player.property_observer("pause")
        def _observe_pause(_name, value):
            self._pause.emit(bool(value))

        @self.player.property_observer("idle-active")
        def _observe_idle(_name, value):
            if value:
                self._ended.emit()

    def play(self, track, tracks, collection_id=None):
        """Start playing 'tracks'. If track is None, the mode picks the first one."""
        self._close_track(False)
        self.tracks = list(tracks)
        self.collection_id = collection_id
        self._failures = 0
        self.current = None
        self.queue = []
        self.upcoming = None
        self._create_mode()
        if track is None:
            track = self.tracks[0] if isinstance(self.mode, Sequential) else self.mode.next()
        self.history = [track]
        self.hpos = 0
        self._start(track)

    def play_next(self, tracks):
        tracks = list(tracks)
        if not tracks:
            return
        if self.current is None or self.mode is None:
            self.play(tracks[0], tracks)
            return
        self.queue[0:0] = tracks
        self.queue_changed.emit()

    def enqueue(self, tracks):
        tracks = list(tracks)
        if not tracks:
            return
        if self.current is None or self.mode is None:
            self.play(tracks[0], tracks)
            return
        self.queue.extend(tracks)
        self.queue_changed.emit()

    def dequeue(self, track):
        for i, t in enumerate(self.queue):
            if t["id"] == track["id"]:
                del self.queue[i]
                self.queue_changed.emit()
                return

    def next(self, finished=False):
        if not self.tracks or self.mode is None:
            return
        self._close_track(finished)
        if self.hpos < len(self.history) - 1:
            self.hpos += 1
            self._start(self.history[self.hpos])
            return
        pin = True
        if self.queue:
            track = self.queue.pop(0)
            pin = False   # queued tracks don't move the sequential position
            self.queue_changed.emit()
        elif self.upcoming is not None:
            track, self.upcoming = self.upcoming, None
        else:
            track = self._pick()
        self._push_history(track)
        self._start(track, pin)

    def previous(self):
        if self.current is None:
            return
        pos = self.player.time_pos or 0
        if pos > 3 or self.hpos <= 0:
            self.player.seek(0, reference="absolute")
            return
        self._close_track(False)
        self.hpos -= 1
        self._start(self.history[self.hpos])

    def toggle_pause(self):
        if self.current is not None:
            self.player.pause = not self.player.pause

    def pause(self):
        if self.current is not None:
            self.player.pause = True

    def resume(self):
        if self.current is not None:
            self.player.pause = False

    def jump_to(self, track, from_queue=False):
        if self.mode is None:
            return
        if from_queue:
            self.dequeue(track)
        self._close_track(False)
        if self.upcoming is not None and self.upcoming["id"] == track["id"]:
            self.upcoming = None
        self._push_history(track)
        self._start(track)

    def seek(self, seconds):
        if self.current is not None:
            self.player.seek(seconds, reference="absolute")

    def set_volume(self, volume):
        self.player.volume = volume

    def set_mode(self, name):
        self.mode_name = name
        self.upcoming = None
        if self.tracks:
            self._create_mode()
        self._ensure_upcoming()

    def update_tracks(self, tracks):
        """The playing collection changed: keep the current track, refresh the pool."""
        self.tracks = list(tracks)
        ids = {t["id"] for t in self.tracks}
        if self.upcoming is not None and self.upcoming["id"] not in ids:
            self.upcoming = None
        if self.tracks:
            self._create_mode()
        else:
            self.mode = None
        self._ensure_upcoming()
        self.queue_changed.emit()

    def close(self):
        self._close_track(False)
        self.player.terminate()

    def queue_view(self):
        """[(track or header text, state)].

        states: 'past', 'current', 'next', 'queued' (added by hand), 'header'.
        """
        if self.current is None or self.mode is None:
            return []
        rows = []

        if isinstance(self.mode, Sequential):
            rows += [(t, "past") for t in self.history[max(0, self.hpos - 3):self.hpos]]
            rows.append((self.current, "current"))
            ahead = self.history[self.hpos + 1:][:10]
            rows += [(t, "next") for t in ahead]
            if self.queue:
                rows.append(("En cola", "header"))
                rows += [(t, "queued") for t in self.queue[:20]]
            ids = [t["id"] for t in self.tracks]
            n = len(ids)
            if ahead and ahead[-1]["id"] in ids:
                start = ids.index(ahead[-1]["id"]) + 1
            else:
                start = self.mode.i
            count = min(max(0, 10 - len(ahead)), n)
            rest = [self.tracks[(start + k) % n] for k in range(count)]
            if rest:
                rows.append(("Después", "header"))
                rows += [(t, "next") for t in rest]
            return rows

        self._ensure_upcoming()
        top = [(t, "next") for t in self.history[self.hpos + 1:]]
        top += [(t, "queued") for t in self.queue[:20]]
        if self.upcoming is not None:
            top.append((self.upcoming, "next"))
        if top:
            rows.append(("A continuación", "header"))
            rows += top
        rows.append(("Historial", "header"))
        rows.append((self.current, "current"))
        rows += [(t, "past") for t in reversed(self.history[:self.hpos])][:40]
        return rows

    def _push_history(self, track):
        self.history.append(track)
        if len(self.history) > MAX_HISTORY:
            del self.history[0]
        self.hpos = len(self.history) - 1

    def _pick(self):
        track = self.mode.next()
        if self.current is not None and len(self.tracks) > 1 and track["id"] == self.current["id"]:
            track = self.mode.next()
        return track

    def _ensure_upcoming(self):
        if (self.upcoming is None and self.mode is not None and self.tracks
                and not isinstance(self.mode, Sequential)):
            self.upcoming = self._pick()

    def _create_mode(self):
        if self.mode_name == "decay":
            saved = weights.load(self.con, self.collection_id) if self.collection_id is not None else None
            self.mode = DecayShuffle(self.tracks, weights=saved)
        else:
            self.mode = MODES[self.mode_name](self.tracks)
        if self.current is not None:
            self.mode.pin(self.current)

    def _start(self, track, pin=True):
        self.current = track
        self._max_pos = 0.0
        self._started = False
        if pin:
            self.mode.pin(track)
        self.player.play(track["path"])
        self.player.pause = False
        self._ensure_upcoming()
        self.track_changed.emit(track)

    def _close_track(self, finished):
        """Decide whether the track that was playing counts as listened."""
        t = self.current
        if t is None or self.mode is None:
            return
        if finished:
            listened = self._started
        else:
            duration = t["duration"] or 0
            needed = min(MIN_LISTEN_SECONDS, duration * 0.5) if duration else MIN_LISTEN_SECONDS
            listened = self._max_pos >= needed
        if listened:
            self.mode.register(t)
            if self.collection_id is not None and isinstance(self.mode, DecayShuffle):
                weights.save(self.con, self.collection_id, self.mode.weights)

    def _on_end(self):
        if self.current is None or not self.player.idle_active:
            return
        if not self._started:
            self._failures += 1
            self.error.emit(f"No se pudo reproducir: {self.current['path']}")
            if self._failures >= MAX_FAILURES:
                self.current = None
                self.stopped.emit()
                return
        else:
            self._failures = 0
        self.next(finished=True)

    def _on_position(self, seconds):
        if self.current is None:
            return
        if not self._started:
            if seconds > 2:   # late event from the previous track
                return
            self._started = True
        self._max_pos = max(self._max_pos, seconds)
        duration = self.player.duration or self.current["duration"] or 0
        self.position.emit(seconds, float(duration))
