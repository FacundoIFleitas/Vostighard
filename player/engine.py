import locale

import mpv
from PySide6.QtCore import QObject, Signal

from core import loudness, stats, weights
from core.modes import DecayShuffle
from player.equalizer import filter_graph
from player.play_order import PlayOrder

MIN_LISTEN_SECONDS = 30   # or half the track, if it is shorter
MAX_FAILURES = 5


class Engine(QObject):
    """Plays what PlayOrder decides. The next track is always preloaded in mpv's playlist,
    so mpv moves to it with no gap."""

    track_changed = Signal(object)
    position = Signal(float, float)
    paused = Signal(bool)
    stopped = Signal()
    error = Signal(str)
    queue_changed = Signal()
    queued = Signal(int)   # how many tracks were just added to the queue
    listened = Signal(object)

    # Emitted from mpv's thread, delivered on the GUI thread.
    _file_started = Signal(int)
    _file_ended = Signal(int, int)
    _went_idle = Signal()
    _pos = Signal(float)
    _pause = Signal(bool)

    def __init__(self, con):
        super().__init__()
        self.con = con
        self.order = PlayOrder()
        self.collection_id = None
        self._entries = {}          # mpv playlist entry id -> track
        self._playing_id = None
        self._preloaded_id = None
        self._failed_id = None
        self._max_pos = 0.0
        self._offset = 0.0          # where the current track started (resumed sessions)
        self._started = False
        self._failures = 0
        self.normalization = "off"

        # Qt switches LC_NUMERIC to the system locale; libmpv crashes unless it is "C".
        locale.setlocale(locale.LC_NUMERIC, "C")
        # gapless-audio=weak: gapless when consecutive files share the audio format,
        # reopening the device (never resampling) when they don't.
        self.player = mpv.MPV(vid="no", idle="yes", gapless_audio="weak", prefetch_playlist="yes")
        self._file_started.connect(self._on_file_started)
        self._file_ended.connect(self._on_file_ended)
        self._went_idle.connect(self._on_idle)
        self._pos.connect(self._on_position)
        self._pause.connect(self.paused.emit)

        @self.player.event_callback("start-file")
        def _start_event(event):
            self._file_started.emit(event.data.playlist_entry_id)

        @self.player.event_callback("end-file")
        def _end_event(event):
            self._file_ended.emit(event.data.playlist_entry_id, event.data.reason)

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
                self._went_idle.emit()

    @property
    def current(self):
        return self.order.current

    @property
    def tracks(self):
        return self.order.tracks

    @property
    def upcoming(self):
        return self.order.upcoming

    def play(self, track, tracks, collection_id=None):
        """Start playing 'tracks'. If track is None, the mode picks the first one."""
        self._close_track(False)
        self.collection_id = collection_id
        self._failures = 0
        first = self.order.start(tracks, track, self._saved_weights())
        self._load(first)

    def restore(self, track, tracks, collection_id, position):
        """Load a previous session's track paused at 'position'; nothing sounds until play."""
        self.collection_id = collection_id
        self._failures = 0
        self.order.start(tracks, track, self._saved_weights())
        self._load(track, start=position, paused=True)

    def position_now(self):
        return self.player.time_pos or 0.0

    def next(self):
        if self.order.mode is None and not self.order.queue:
            return
        self._close_track(False)
        track = self.order.advance()
        if track is not None:
            self._load(track)

    def previous(self):
        if self.current is None:
            return
        if (self.player.time_pos or 0) > 3 or self.order.hpos <= 0:
            self.player.seek(0, reference="absolute")
            return
        self._close_track(False)
        self._load(self.order.back())

    def jump_to(self, track, from_queue=False):
        if self.current is None:
            return
        self._close_track(False)
        self.order.jump(track, from_queue)
        self._load(track)
        self.queue_changed.emit()

    def play_next(self, tracks):
        tracks = list(tracks)
        if not tracks:
            return
        if self.current is None:
            self.play(tracks[0], tracks)
            return
        self.order.play_next(tracks)
        self._queue_edited()
        self.queued.emit(len(tracks))

    def enqueue(self, tracks):
        tracks = list(tracks)
        if not tracks:
            return
        if self.current is None:
            self.play(tracks[0], tracks)
            return
        self.order.enqueue(tracks)
        self._queue_edited()
        self.queued.emit(len(tracks))

    def dequeue(self, track):
        if self.order.dequeue(track):
            self._queue_edited()

    def move_queued(self, source, target):
        if self.order.move_queued(source, target):
            self._queue_edited()

    def set_mode(self, name):
        self.order.set_mode(name, self._saved_weights() if name == "decay" else None)
        self._queue_edited()

    def update_tracks(self, tracks):
        """The playing collection changed: keep the current track, refresh the pool."""
        self.order.update_tracks(tracks, self._saved_weights())
        self._queue_edited()

    def queue_view(self):
        return self.order.view()

    def toggle_pause(self):
        if self.current is not None:
            self.player.pause = not self.player.pause

    def pause(self):
        if self.current is not None:
            self.player.pause = True

    def resume(self):
        if self.current is not None:
            self.player.pause = False

    def seek(self, seconds):
        if self.current is not None:
            self.player.seek(seconds, reference="absolute")

    def set_volume(self, volume):
        self.player.volume = volume

    def set_normalization(self, mode):
        """'off', 'track' or 'album'. Applies to the current track now and to the next one."""
        self.normalization = mode
        if self.current is None:
            return
        self.player.volume_gain = self._gain(self.current) or 0.0
        if self._preloaded_id is not None:
            self._remove_entry(self._preloaded_id)
            self._preloaded_id = None
        self._sync_preload()

    def current_gain(self):
        return self._gain(self.current) if self.current is not None else None

    def _gain(self, track):
        return loudness.gain_for(self.con, track, self.normalization)

    def set_equalizer(self, gains):
        """gains: dB per band (player.equalizer.BANDS), or None to turn it off."""
        self.player.af = filter_graph(gains) if gains is not None else ""

    def close(self):
        self._close_track(False)
        self.player.terminate()

    # ----- mpv playlist -----

    def _append(self, track, mode, start=0.0):
        options = [f"start={start:.3f}"] if start else []
        gain = self._gain(track)
        if gain:
            options.append(f"volume-gain={gain:.2f}")
        extra = {"options": ",".join(options)} if options else {}
        result = self.player.command("loadfile", url=track["path"], flags=mode, **extra)
        entry_id = result["playlist_entry_id"]
        self._entries[entry_id] = track
        return entry_id

    def _load(self, track, start=0.0, paused=False):
        """Play 'track' right now, replacing whatever mpv had."""
        self._entries.clear()
        self._preloaded_id = None
        self.player.pause = paused
        self._playing_id = self._append(track, "replace", start)
        self._begin(track, start)
        self._sync_preload()

    def _begin(self, track, start=0.0):
        self._max_pos = self._offset = start
        self._started = False
        self.track_changed.emit(track)

    def _sync_preload(self):
        """Keep exactly the track that PlayOrder will play next after the current one."""
        wanted = self.order.peek() if self.current is not None else None
        preloaded = self._entries.get(self._preloaded_id)
        if preloaded is not None and wanted is not None and preloaded["id"] == wanted["id"]:
            return
        if self._preloaded_id is not None:
            self._remove_entry(self._preloaded_id)
            self._preloaded_id = None
        if wanted is not None:
            self._preloaded_id = self._append(wanted, "append")

    def _remove_entry(self, entry_id):
        self._entries.pop(entry_id, None)
        for index, entry in enumerate(self.player.playlist):
            if entry.get("id") == entry_id:
                self.player.playlist_remove(index)
                return

    def _queue_edited(self):
        self._sync_preload()
        self.queue_changed.emit()

    def _on_file_started(self, entry_id):
        if entry_id == self._playing_id or entry_id != self._preloaded_id:
            return
        # mpv moved on by itself to the preloaded track.
        previous_id = self._playing_id
        failed = self._failed_id == previous_id
        self._close_track(finished=True)
        expected = self._entries[entry_id]
        track = self.order.advance()
        if track is None or track["id"] != expected["id"]:
            if track is not None:
                self._load(track)
            return
        self._playing_id, self._preloaded_id = entry_id, None
        if previous_id is not None:
            self._remove_entry(previous_id)
        if failed and not self._count_failure():
            return
        self._begin(track)
        self._sync_preload()
        self.queue_changed.emit()

    def _on_file_ended(self, entry_id, reason):
        if reason == mpv.MpvEventEndFile.ERROR and entry_id == self._playing_id:
            self._failed_id = entry_id
            track = self._entries.get(entry_id)
            self.error.emit(f"No se pudo reproducir: {track['path'] if track else '?'}")

    def _on_idle(self):
        """mpv ran out of files (nothing preloaded, or the preloaded one failed too)."""
        if self.current is None or not self.player.idle_active:
            return
        if not self._started and not self._count_failure():
            return
        self._close_track(finished=True)
        track = self.order.advance()
        if track is None:
            self.order.current = None
            self.stopped.emit()
            return
        self._load(track)

    def _count_failure(self):
        """False when too many files in a row failed and playback stopped."""
        self._failures += 1
        if self._failures >= MAX_FAILURES:
            self.player.stop()
            self.order.current = None
            self.stopped.emit()
            return False
        return True

    # ----- listening and weights -----

    def _saved_weights(self):
        if self.collection_id is None:
            return None
        return weights.load(self.con, self.collection_id)

    def _close_track(self, finished):
        """Decide whether the track that was playing counts as listened."""
        t = self.current
        mode = self.order.mode
        if t is None or mode is None:
            return
        if finished:
            listened = self._started
        else:
            duration = t["duration"] or 0
            needed = min(MIN_LISTEN_SECONDS, duration * 0.5) if duration else MIN_LISTEN_SECONDS
            listened = self._max_pos - self._offset >= needed
        if listened:
            stats.record(self.con, t["id"])
            self.listened.emit(t)
            mode.register(t)
            if self.collection_id is not None and isinstance(mode, DecayShuffle):
                weights.save(self.con, self.collection_id, mode.weights)

    def _on_position(self, seconds):
        if self.current is None:
            return
        if not self._started:
            if abs(seconds - self._offset) > 2:   # late event from the previous track
                return
            self._started = True
            self._failures = 0
        self._max_pos = max(self._max_pos, seconds)
        duration = self.player.duration or self.current["duration"] or 0
        self.position.emit(seconds, float(duration))
