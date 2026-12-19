"""Commands from the phone (through the server and the local channel, player/remote.py), run on
the GUI thread as if the user had clicked: the window, the queue panel and the saved settings
stay in step."""
import secrets
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QLocalServer

from core import collection as col
from core.modes import MODES
from core.sources import tracks_by_ids, tracks_of
from player import remote, system_volume

CONNECTION_SECONDS = 30


class RemoteServer(QObject):
    """Listens on the local channel; each request runs through handle(name, args) on the GUI thread."""

    def __init__(self, handle, where=None, parent=None):
        super().__init__(parent)
        self.handle = handle
        self.where = where or remote.address()
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self._accept)
        self.connections = set()
        self.listening = self._listen()

    def _listen(self):
        # Qt would take the name over from a running app (and delete it on closing): ask first.
        if remote.alive(self.where):
            print("Control remoto desactivado: Vostighard ya está abierto")
            return False
        if self.server.listen(self.where):
            return True
        QLocalServer.removeServer(self.where)   # left behind by an app that did not close well
        if self.server.listen(self.where):
            return True
        print("Control remoto desactivado:", self.server.errorString())
        return False

    def _accept(self):
        while (connection := self.server.nextPendingConnection()) is not None:
            buffer = bytearray()
            self.connections.add(connection)
            connection.readyRead.connect(lambda c=connection, b=buffer: self._read(c, b))
            connection.disconnected.connect(lambda c=connection: self._forget(c))
            QTimer.singleShot(CONNECTION_SECONDS * 1000, connection, connection.abort)

    def _read(self, connection, buffer):
        if b"\n" in buffer:
            return   # already answered; the client closes
        buffer += bytes(connection.readAll().data())
        if b"\n" in buffer:
            connection.write(remote.answer(self.handle, bytes(buffer.split(b"\n", 1)[0])))
            connection.flush()
        elif len(buffer) > remote.MAX_LINE:
            connection.abort()

    def _forget(self, connection):
        self.connections.discard(connection)
        connection.deleteLater()

    def close(self):
        """Also ends open connections at once: on Windows each one keeps the pipe's name alive."""
        for connection in list(self.connections):
            connection.abort()
        self.connections.clear()
        if self.listening:
            self.server.close()
            self.listening = False


class RemoteControl(QObject):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.jam = None   # the running jam's key

    def handle(self, name, args):
        command = getattr(self, f"cmd_{name}", None)
        if command is None:
            raise ValueError("Orden desconocida")
        try:
            command(**args)
        except TypeError:
            raise ValueError("Orden mal armada")
        if name == "snapshot":
            return self.snapshot()
        if name == "view":
            return {"rows": self.view()}
        return self.state()

    # ----- state -----

    @property
    def engine(self):
        return self.w.engine

    def bit_perfect(self):
        return self.w.btn_bit_perfect.isChecked()

    def state(self):
        e = self.engine
        t = e.current
        upcoming = e.order.peek() if t is not None else None
        heard, at = e.heard_now() if t is not None else (None, time.monotonic())
        return {
            "jam": self.jam,
            "track_id": t["id"] if t is not None else None,
            "next_id": upcoming["id"] if upcoming is not None else None,
            "position": e.position_now() if t is not None else 0.0,
            "heard": heard,
            "at": at,
            "duration": (t["duration"] or 0.0) if t is not None else 0.0,
            "paused": t is None or e.is_paused(),
            "mode": e.order.mode_name,
            "collection_id": e.collection_id,
            "queued": len(e.order.queue),
            "has_next": upcoming is not None,
            "bit_perfect": self.bit_perfect(),
            "volume": system_volume.get() if self.bit_perfect() else self.w.volume.value(),
        }

    def cmd_state(self):
        pass

    def cmd_snapshot(self):
        pass

    def snapshot(self):
        """Everything needed to carry on elsewhere: the pool, mode, queue, track and second."""
        e = self.engine
        return {**self.state(), "track_ids": [t["id"] for t in e.order.tracks],
                "queue_ids": [t["id"] for t in e.order.queue]}

    def view(self):
        return [{"header": item} if state == "header" else {"track_id": item["id"], "state": state}
                for item, state in self.engine.queue_view()]

    # ----- commands -----

    def cmd_play(self, kind, id=None, track_id=None, mode=None, track_ids=None, queue_ids=None,
                 position=None, paused=False, collection_id=None):
        """Play a source like the phone's sessions do; with position, also a pool handed over
        from another device (track_ids), loaded at that second."""
        con = self.w.con
        if mode is not None:
            self.cmd_mode(mode)
        pool = tracks_by_ids(con, track_ids or []) if kind == "tracks" else tracks_of(con, kind, id)
        if pool is None:
            raise ValueError("Origen desconocido")
        if not pool:
            raise ValueError("No hay temas para reproducir")
        first = None
        if track_id is not None:
            first = next((t for t in pool if t["id"] == track_id), None)
            if first is None:
                raise ValueError("Ese tema no está en lo que querés reproducir")
        if kind == "collection":
            collection_id = id
        e = self.engine
        if position is not None and first is not None:
            e.restore(first, pool, collection_id, position)
            if not paused:
                e.resume()
            self.w._show_paused(paused)
        else:
            e.play(first, pool, collection_id)
        queued = tracks_by_ids(con, queue_ids or [])
        if queued:
            e.order.enqueue(queued)
            e.queue_changed.emit()

    def cmd_toggle(self):
        self.engine.toggle_pause()

    def cmd_pause(self):
        self.engine.pause()

    def cmd_resume(self):
        self.engine.resume()

    def cmd_next(self):
        self.engine.next()

    def cmd_previous(self):
        self.engine.previous()

    def cmd_seek(self, seconds):
        self.engine.seek(float(seconds))

    def cmd_mode(self, mode):
        if mode not in MODES:
            raise ValueError("Modo desconocido")
        combo = self.w.mode_combo
        combo.setCurrentIndex(combo.findData(mode))

    def cmd_queue(self, track_ids, next=False):
        tracks = tracks_by_ids(self.w.con, track_ids)
        if next:
            self.engine.play_next(tracks)
        else:
            self.engine.enqueue(tracks)

    def cmd_view(self):
        pass

    def cmd_jump(self, track_id):
        order = self.engine.order
        queued = next((t for t in order.queue if t["id"] == track_id), None)
        track = queued or next((t for t in reversed(order.history) if t["id"] == track_id), None)
        track = track or next((t for t in order.tracks if t["id"] == track_id), None)
        if track is None:
            raise ValueError("Ese tema no está en lo que suena")
        self.engine.jump_to(track, from_queue=queued is not None)

    def cmd_dequeue(self, track_id):
        track = next((t for t in self.engine.order.queue if t["id"] == track_id), None)
        if track is None:
            raise ValueError("Ese tema no está en la cola")
        self.engine.dequeue(track)

    def cmd_volume(self, value):
        """With bit-perfect on, the system's (hardware) volume; otherwise the app's."""
        value = max(0, min(100, int(value)))
        if self.bit_perfect():
            if not system_volume.set(value):
                raise ValueError("No pude cambiar el volumen del sistema")
        else:
            self.w.volume.setValue(value)

    def cmd_bit_perfect(self, on):
        self.w.btn_bit_perfect.setChecked(bool(on))

    def cmd_jam(self, on):
        """Start a jam (a running one keeps its key) or end it."""
        self.jam = (self.jam or secrets.token_urlsafe(16)) if on else None

    def cmd_collections_changed(self, id=None):
        """The phone edited a collection: show it here too."""
        self.w._refresh_panel(self.w._panel_id())
        if id is not None:
            self.w._collection_changed(id)

    def cmd_raise(self):
        self.w._bring_to_front()
