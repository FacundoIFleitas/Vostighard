"""What each paired device is playing. The order comes from the same PlayOrder the desktop
uses, so modes, decay weights and the queue behave alike; the phone only plays what it is
told and reports when a track counts as listened."""
import threading
import time

from core import collection as col
from core import stats, weights
from core.sources import SOURCES
from core.modes import MODES, DecayShuffle
from player.play_order import PlayOrder

IDLE_SECONDS = 12 * 3600   # a session nobody touched for this long is forgotten

class SessionError(Exception):
    pass


class Session:
    def __init__(self, kind, item_id, mode):
        self.kind, self.item_id = kind, item_id
        self.order = PlayOrder()
        self.order.mode_name = mode
        self.lock = threading.Lock()
        self.used = time.monotonic()

    @property
    def collection_id(self):
        return self.item_id if self.kind == "collection" else None

    def saved_weights(self, con):
        if self.collection_id is None or self.order.mode_name != "decay":
            return None
        return weights.load(con, self.collection_id)

    def state(self):
        return {"current": self.order.current, "next": self.order.peek(),
                "mode": self.order.mode_name, "source": {"kind": self.kind, "id": self.item_id},
                "queued": len(self.order.queue)}


class Sessions:
    """One session per device."""

    def __init__(self):
        self.by_device = {}
        self.lock = threading.Lock()

    def start(self, con, device_id, kind, item_id, mode, track_id=None):
        if kind not in SOURCES:
            raise SessionError("Origen desconocido")
        if mode not in MODES:
            raise SessionError("Modo desconocido")
        tracks = SOURCES[kind](con, item_id)
        if not tracks:
            raise SessionError("No hay temas para reproducir")
        first = None
        if track_id is not None:
            first = next((t for t in tracks if t["id"] == track_id), None)
            if first is None:
                raise SessionError("Ese tema no está en lo que querés reproducir")
        session = Session(kind, item_id, mode)
        session.order.start(tracks, first, session.saved_weights(con))
        with self.lock:
            self._forget_idle()
            self.by_device[device_id] = session
        return session.state()

    def start_pool(self, con, device_id, tracks, collection_id, mode, first, queue):
        """Carry on with what another device was playing: its pool, mode and queue."""
        if mode not in MODES:
            raise SessionError("Modo desconocido")
        session = Session("collection" if collection_id else "tracks", collection_id or 0, mode)
        session.order.start(tracks, first, session.saved_weights(con))
        if queue:
            session.order.enqueue(queue)
        with self.lock:
            self.by_device[device_id] = session
        return session.state()

    def snapshot(self, device_id):
        session = self.get(device_id)
        with session.lock:
            order = session.order
            return {"track_ids": [t["id"] for t in order.tracks], "collection_id": session.collection_id,
                    "mode": order.mode_name, "queue_ids": [t["id"] for t in order.queue],
                    "track_id": order.current["id"] if order.current is not None else None}

    def get(self, device_id):
        with self.lock:
            session = self.by_device.get(device_id)
        if session is None:
            raise KeyError(device_id)
        session.used = time.monotonic()
        return session

    def next(self, device_id):
        session = self.get(device_id)
        with session.lock:
            session.order.advance()
            return session.state()

    def previous(self, device_id):
        """The previous track, or current None if there is no history (restart the track)."""
        session = self.get(device_id)
        with session.lock:
            if session.order.back() is None:
                return {**session.state(), "current": None}
            return session.state()

    def set_mode(self, con, device_id, mode):
        if mode not in MODES:
            raise SessionError("Modo desconocido")
        session = self.get(device_id)
        with session.lock:
            session.order.mode_name = mode
            session.order.set_mode(mode, session.saved_weights(con))
            return session.state()

    def queue(self, con, device_id, track_ids, play_next):
        tracks = [t for t in (col.track(con, i) for i in track_ids) if t is not None]
        session = self.get(device_id)
        with session.lock:
            if play_next:
                session.order.play_next(tracks)
            else:
                session.order.enqueue(tracks)
            return session.state()

    def view(self, device_id):
        """What the desktop's queue panel shows: [(track or header text, state)]."""
        session = self.get(device_id)
        with session.lock:
            return session.order.view()

    def jump(self, device_id, track_id):
        """Play a track from the queue or the history now."""
        session = self.get(device_id)
        with session.lock:
            order = session.order
            queued = next((t for t in order.queue if t["id"] == track_id), None)
            track = queued or next((t for t in reversed(order.history) if t["id"] == track_id), None)
            if track is None:
                track = next((t for t in order.tracks if t["id"] == track_id), None)
            if track is None:
                raise SessionError("Ese tema no está en lo que suena")
            order.jump(track, from_queue=queued is not None)
            return session.state()

    def dequeue(self, device_id, track_id):
        session = self.get(device_id)
        with session.lock:
            track = next((t for t in session.order.queue if t["id"] == track_id), None)
            if track is None:
                raise SessionError("Ese tema no está en la cola")
            session.order.dequeue(track)
            return session.state()

    def listened(self, con, device_id, track_id, record=True):
        """Count a play; in a collection's decay mode, lower its weight like the desktop does.
        Without record (a guest) only this session's order notices it."""
        session = self.get(device_id)
        with session.lock:
            order = session.order
            track = next((t for t in order.history if t["id"] == track_id), None)
            if track is None:
                raise SessionError("Ese tema no sonó en esta sesión")
            order.mode.register(track)
            if not record:
                return
            stats.record(con, track_id)
            if session.collection_id is not None and isinstance(order.mode, DecayShuffle):
                weights.save(con, session.collection_id, order.mode.weights)

    def _forget_idle(self):
        now = time.monotonic()
        for device_id in [d for d, s in self.by_device.items() if now - s.used > IDLE_SECONDS]:
            del self.by_device[device_id]
