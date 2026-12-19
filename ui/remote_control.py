"""Commands from the phone (through the server and the local channel, player/remote.py), run on
the GUI thread as if the user had clicked: the window, the queue panel and the saved settings
stay in step."""
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer

from core import collection as col
from core import jam_files
from core.jam import JamRoom
from core.modes import MODES
from core.sources import tracks_by_ids, tracks_of
from player import remote, system_volume

CONNECTION_SECONDS = 30
JAM_QUEUE_ROWS = 50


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
    jam_changed = Signal()   # it started or ended, or somebody entered or was taken out

    def __init__(self, window):
        super().__init__()
        self.w = window
        self.jam = None   # the running JamRoom
        self.lent_files = []
        window.engine.keep_queued = lambda t: self.jam_adder(t) is not None

    def handle(self, name, args):
        command = getattr(self, f"cmd_{name}", None)
        if command is None:
            raise ValueError("Orden desconocida")
        try:
            reply = command(**args)
        except TypeError:
            raise ValueError("Orden mal armada")
        return self.state() if reply is None else reply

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
            "jam": self.jam.key if self.jam is not None else None,
            "track_id": t["id"] if t is not None else None,
            "lent_track": dict(t) if t is not None and jam_files.is_lent(t) else None,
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
        return self.snapshot()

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
        return {"rows": self.view()}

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
        if on and self.w.following is not None:
            raise ValueError("Primero salí de la jam en la que estás")
        if bool(on) != (self.jam is not None):
            if not on:
                self._forget_lent()
            self.jam = JamRoom() if on else None
            self.jam_changed.emit()

    def _forget_lent(self):
        """The jam is over: what guests lent goes away, except what is sounding."""
        order = self.engine.order
        for track in [t for t in order.queue if jam_files.is_lent(t)]:
            self.engine.dequeue(track)
        self.lent_files.clear()
        playing = order.current
        jam_files.delete_except(self.w.jam_folder, [playing] if playing is not None and jam_files.is_lent(playing) else [])

    def _lent(self):
        """Lent tracks that are queued, playing or just played."""
        order = self.engine.order
        near = [*order.queue, *order.history[max(0, order.hpos - jam_files.KEPT_HISTORY):]]
        return list({t["id"]: t for t in near if jam_files.is_lent(t)}.values())

    def jam_adder(self, track):
        """Name of the guest who added this queued or playing track, or None."""
        person = self.jam.adder(track) if self.jam is not None else None
        return person and person.name

    def put_out_of_jam(self, number):
        """The person and what they had waiting in the queue."""
        for track in self.jam.put_out(number):
            if any(t is track for t in self.engine.order.queue):
                self.engine.dequeue(track)
        self.jam_changed.emit()

    def _room(self, key):
        if self.jam is None or self.jam.key != key:
            raise ValueError("La jam terminó")
        return self.jam

    def cmd_jam_state(self, present=()):
        """The state plus who is in and what they queued; present: tokens of the guests whose
        page asked since the last time."""
        state, room = self.state(), self.jam
        if room is None:
            return state
        room.seen(present)
        order = self.engine.order
        return {**state, "control": room.control, "lending": room.lending, "folder": str(self.w.jam_folder),
                "lent": [dict(t) for t in self._lent()],
                "people": [{"id": p.id, "name": p.name, "token": p.token, "here": room.is_here(p)}
                           for p in room.people],
                "by": room.describe(order.current)["by"] if order.current is not None else None,
                "queue": [{"track_id": t["id"], **room.describe(t)} for t in order.queue[:JAM_QUEUE_ROWS]]}

    def cmd_jam_join(self, key, name):
        person = self._room(key).join(name)
        self.w.toast.show_text(f"{person.name} entró a la jam")
        self.jam_changed.emit()
        return {"token": person.token, "name": person.name}

    def cmd_jam_add(self, key, token, track_id):
        room, order = self._room(key), self.engine.order
        person = room.person(token)
        tracks = tracks_by_ids(self.w.con, [track_id])
        if not tracks:
            raise ValueError("Ese tema ya no está en la biblioteca")
        room.check_adding(person, tracks[0], order.queue)
        room.add(person, tracks[0], [*order.queue, *order.history])
        self.engine.enqueue(tracks)

    def cmd_jam_lend(self, key, token, path, title, artist, album):
        """A guest's own track, already received by the server in jam_folder."""
        room, order = self._room(key), self.engine.order
        person = room.person(token)
        room.check_lending()
        track = jam_files.lent_track(path, self.w.jam_folder, title, artist, album)
        room.check_adding(person, track, order.queue)
        near = {t["id"] for t in self._lent()}
        for old in [t for t in self.lent_files if t["id"] not in near]:   # only known ones: others may be arriving
            jam_files.delete(old)
            self.lent_files.remove(old)
        self.lent_files.append(track)
        room.add(person, track, [*order.queue, *order.history])
        self.engine.enqueue([track])

    def cmd_jam_take_out(self, key, token, entry):
        room = self._room(key)
        track = room.own_track(room.person(token), entry)
        if not any(t is track for t in self.engine.order.queue):
            raise ValueError("Ese tema ya no está en la cola")
        self.engine.dequeue(track)

    def cmd_jam_control(self, key, token, action):
        self._room(key).check_control(token)
        actions = {"pause": self.engine.pause, "resume": self.engine.resume,
                   "next": self.engine.next, "previous": self.engine.previous}
        if action not in actions:
            raise ValueError("Orden desconocida")
        actions[action]()

    def cmd_collections_changed(self, id=None):
        """The phone edited a collection: show it here too."""
        self.w._refresh_panel(self.w._panel_id())
        if id is not None:
            self.w._collection_changed(id)

    def cmd_raise(self):
        self.w._bring_to_front()
