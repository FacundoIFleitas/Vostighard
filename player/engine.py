import locale
import os
import sys
import time

import mpv
from PySide6.QtCore import QElapsedTimer, QObject, QTimer, Signal

from core import loudness, stats, weights
from core.jam_files import is_lent
from core.modes import DecayShuffle
from player.equalizer import filter_graph
from player.play_order import PlayOrder

MIN_LISTEN_SECONDS = 30   # or half the track, if it is shorter
MAX_FAILURES = 5
FADE_IN_SECONDS = 0.5     # resuming
FADE_OUT_SECONDS = 0.3    # pausing
FADE_STEP_MS = 15


class Engine(QObject):
    """Plays what PlayOrder decides. The next track is always preloaded in mpv's playlist,
    so mpv moves to it with no gap."""

    track_changed = Signal(object)
    position = Signal(float, float)
    paused = Signal(bool)
    stopped = Signal()
    error = Signal(str)
    gave_up = Signal(int)   # playback stopped after files failed; how many of them do not exist
    queue_changed = Signal()
    queued = Signal(int)   # how many tracks were just added to the queue
    listened = Signal(object)
    offered = Signal(list)   # tracks queued while mpv is lent: they are for the jam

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
        self._tried = []   # since the last track that played
        self.normalization = "off"
        self.fade = True            # soften pausing and resuming
        self._volume = 100          # the volume asked for; a fade moves mpv's around it
        self._fade_from = self._fade_to = 0.0
        self.keep_queued = lambda track: False   # what stays queued when something else starts playing
        self._lent = None   # (track, position, given_back) while somebody else uses mpv
        self._fade_seconds = 0.0
        self._fade_done = None
        self._pausing = False
        self._fade_clock = QElapsedTimer()
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(FADE_STEP_MS)
        self._fade_timer.timeout.connect(self._fade_step)

        # Qt switches LC_NUMERIC to the system locale; libmpv crashes unless it is "C".
        locale.setlocale(locale.LC_NUMERIC, "C")
        # gapless-audio=weak: gapless when consecutive files share the audio format,
        # reopening the device (never resampling) when they don't.
        self.player = mpv.MPV(vid="no", idle="yes", gapless_audio="weak", prefetch_playlist="yes")
        self._file_started.connect(self._on_file_started)
        self._file_ended.connect(self._on_file_ended)
        self._went_idle.connect(self._on_idle)
        self._pos.connect(self._on_position)
        self._pause.connect(lambda paused: self.paused.emit(paused) if self._lent is None else None)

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
        self._end_loan()
        self._close_track(False)
        self.collection_id = collection_id
        self._failures = 0
        self._tried = []   # since the last track that played
        first = self._start_order(tracks, track)
        self._load(first)

    def restore(self, track, tracks, collection_id, position):
        """Load a previous session's track paused at 'position'; nothing sounds until play."""
        self._end_loan()
        self.collection_id = collection_id
        self._failures = 0
        self._tried = []   # since the last track that played
        self._start_order(tracks, track)
        self._load(track, start=position, paused=True)

    def _start_order(self, tracks, track):
        kept = [t for t in self.order.queue if self.keep_queued(t)]
        first = self.order.start(tracks, track, self._saved_weights())
        self.order.enqueue(kept)
        return first

    # ----- lending mpv (volume, equalizer and device included) to a jam one follows -----

    def lend(self, given_back):
        """Stop and remember where; given_back() is called if the user plays something else."""
        self._cancel_fade()
        track, position = self.current, self.position_now()
        self._close_track(False)
        self._entries.clear()
        self._playing_id = self._preloaded_id = None
        self.order.current = None
        self._lent = (track, position, given_back)
        self.player.stop()
        self.queue_changed.emit()

    def take_back(self):
        """As it was when lent, paused."""
        if self._lent is None:
            return
        track, position, _ = self._lent
        self._lent = None
        self.player.stop()
        if track is None:
            self.stopped.emit()
            return
        self.order.current = track
        self._failures = 0
        self._tried = []
        self._load(track, start=position, paused=True)
        self.paused.emit(True)
        self.queue_changed.emit()

    def _end_loan(self):
        if self._lent is not None:
            given_back, self._lent = self._lent[2], None
            given_back()

    def position_now(self):
        return self.player.time_pos or 0.0

    def heard_now(self):
        """(position, instant): the second coming out of the speakers and the monotonic clock
        at that moment. audio-pts discounts what is still in the device's buffer. The position
        is None while nobody knows it (loading, or halfway through a seek)."""
        position = self.player.audio_pts
        if position is None:
            position = self.player.time_pos
        return None if position is None else max(0.0, position), time.monotonic()

    def next(self):
        if self._lent is not None or (self.order.mode is None and not self.order.queue):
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
        if self._lent is not None:
            self.offered.emit(tracks)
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
        if self._lent is not None:
            self.offered.emit(tracks)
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

    def is_paused(self):
        """Paused, or fading out to pause."""
        return self._pausing or bool(self.player.pause)

    def toggle_pause(self):
        if self.current is not None:
            self.resume() if self.is_paused() else self.pause()

    def pause(self):
        if self.current is None or self.is_paused():
            return
        if not self.fade:
            self.player.pause = True
            return
        self._pausing = True
        self.paused.emit(True)
        self._ramp(self.player.volume, 0, FADE_OUT_SECONDS, self._finish_pause)

    def _finish_pause(self):
        self._pausing = False
        self.player.pause = True
        self.player.volume = self._volume

    def resume(self):
        if self.current is None:
            return
        if self._pausing:   # changed its mind halfway through the fade
            self._pausing = False
            self.paused.emit(False)
            self._ramp(self.player.volume, None, FADE_IN_SECONDS)
        elif self.player.pause:
            if self.fade:
                self._ramp(0, None, FADE_IN_SECONDS)
            self.player.pause = False

    def seek(self, seconds):
        if self.current is not None:
            self.player.seek(seconds, reference="absolute")

    def set_exclusive(self, on):
        """Windows: WASAPI exclusive mode, so the system mixer neither resamples nor mixes
        (Linux goes through PipeWire, which is set up apart). Reopens the device."""
        if sys.platform != "win32":
            return
        self.player["audio-exclusive"] = "yes" if on else "no"
        try:
            self.player.command("ao-reload")
        except Exception:
            pass   # nothing playing yet

    def output_formats(self):
        """[(rate, format)] mpv is sending to the device right now (on Windows, the only
        trustworthy source: in shared mode it is the system mixer's format)."""
        try:
            params = self.player.audio_out_params
        except Exception:
            return []
        if not params or not params.get("samplerate"):
            return []
        return [(int(params["samplerate"]), params.get("format", ""))]

    def set_volume(self, volume):
        self._volume = volume
        if not self._fade_timer.isActive():
            self.player.volume = volume

    # ----- fades: mpv's volume only for a moment; then it is exactly the one asked for -----

    def _ramp(self, start, end, seconds, done=None):
        """end None: the volume asked for, even if it changes during the fade."""
        self._fade_from, self._fade_to, self._fade_seconds, self._fade_done = start, end, seconds, done
        self.player.volume = start
        self._fade_clock.start()
        self._fade_timer.start()

    def _fade_step(self):
        t = min(1.0, self._fade_clock.elapsed() / 1000 / self._fade_seconds)
        end = self._volume if self._fade_to is None else self._fade_to
        self.player.volume = self._fade_from + (end - self._fade_from) * t
        if t >= 1.0:
            self._fade_timer.stop()
            done, self._fade_done = self._fade_done, None
            if done is not None:
                done()
            else:
                self.player.volume = self._volume

    def _cancel_fade(self):
        if self._fade_timer.isActive() or self._pausing:
            self._fade_timer.stop()
            self._fade_done = None
            self._pausing = False
            self.player.volume = self._volume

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
        self._fade_timer.stop()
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
        self._cancel_fade()
        self.player.pause = paused
        self._playing_id = self._append(track, "replace", start)
        self._begin(track, start)
        self._sync_preload()

    def _begin(self, track, start=0.0):
        self._max_pos = self._offset = start
        self._started = False
        self._tried.append(track)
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
            if track is not None and not os.path.exists(track["path"]):
                self.error.emit(f"No encuentro el archivo de «{track['title']}»")
            else:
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
            if self._failures:
                self.gave_up.emit(self._missing())
            return
        self._load(track)

    def _missing(self):
        """How many of the tracks tried since the last one that played have no file."""
        return len({t["id"] for t in self._tried if not os.path.exists(t["path"])})

    def _count_failure(self):
        """False when too many files in a row failed and playback stopped."""
        self._failures += 1
        if self._failures >= MAX_FAILURES:
            self.player.stop()
            self.order.current = None
            self.stopped.emit()
            self.gave_up.emit(self._missing())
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
            if not is_lent(t):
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
            self._tried = []   # since the last track that played
        self._max_pos = max(self._max_pos, seconds)
        duration = self.player.duration or self.current["duration"] or 0
        self.position.emit(seconds, float(duration))
