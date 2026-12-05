"""Measures loudness in the background: a few silent mpv instances decode as fast as they can
through ffmpeg's ebur128 filter."""
import locale
import queue
import threading
import time

import mpv
from PySide6.QtCore import QThread, Signal

from core import loudness
from core.database import connect

WORKERS = 2
POLL = 0.01
TIMEOUT = 300   # seconds for one file (decoding runs hundreds of times faster than real time)


def measure(player, path, state):
    """(integrated LUFS, sample peak) of one file, or None if it could not be read.
    The player stays open at the end of the file, where the filter holds the final values."""
    # keep-open leaves the previous file paused at its end; the new one must start unpaused.
    entry = player.command("loadfile", url=path, flags="replace", options="pause=no")["playlist_entry_id"]
    deadline = time.monotonic() + TIMEOUT
    # Polled: eof-reached may go true -> true between files, which an observer never reports.
    while not (player._get_property("playlist-current-pos") == 0
               and player.playlist[0].get("id") == entry and player.eof_reached):
        if entry in state["failed"] or time.monotonic() > deadline:
            return None
        time.sleep(POLL)
    meta = player._get_property("af-metadata/m") or {}   # a property, not an option
    try:
        lufs = float(meta["lavfi.r128.I"])
        peak = float(meta.get("lavfi.r128.sample_peak", 0.0))
    except (KeyError, ValueError, TypeError):
        return None
    return (lufs if lufs > -70 else None), peak


def _new_player(state):
    locale.setlocale(locale.LC_NUMERIC, "C")
    player = mpv.MPV(vid="no", ao="null", ao_null_untimed=True, idle="yes", keep_open="always",
                     af="@m:lavfi=[ebur128=metadata=1:peak=sample]")

    @player.event_callback("end-file")
    def _ended(event):
        # Keyed by entry: a broken file can report its error after the next one started.
        if event.data.reason == mpv.MpvEventEndFile.ERROR:
            state["failed"].add(event.data.playlist_entry_id)

    return player


def _work(jobs, results, stop):
    state = {"failed": set()}
    player = _new_player(state)
    try:
        while not stop.is_set():
            try:
                track_id, path, mtime = jobs.get_nowait()
            except queue.Empty:
                return
            results.put((track_id, mtime, measure(player, path, state)))
    finally:
        player.terminate()


class LoudnessAnalyzer(QThread):
    progress = Signal(int, int)
    measured = Signal(int)

    def __init__(self, db_path, workers=WORKERS):
        super().__init__()
        self.db_path, self.workers = db_path, workers

    def run(self):
        con = connect(self.db_path)
        todo = loudness.pending(con)
        jobs, results, stop = queue.Queue(), queue.Queue(), threading.Event()
        for row in todo:
            jobs.put((row["id"], row["path"], row["mtime"]))
        threads = [threading.Thread(target=_work, args=(jobs, results, stop), daemon=True)
                   for _ in range(min(self.workers, len(todo)))]
        for t in threads:
            t.start()
        done = 0
        while done < len(todo):
            if self.isInterruptionRequested():
                break
            try:
                track_id, mtime, result = results.get(timeout=0.2)
            except queue.Empty:
                if not any(t.is_alive() for t in threads):
                    break
                continue
            lufs, peak = result if result else (None, None)
            loudness.save(con, track_id, lufs, peak, mtime)
            done += 1
            self.progress.emit(done, len(todo))
        stop.set()
        for t in threads:
            t.join(TIMEOUT)
        con.close()
        self.measured.emit(done)
