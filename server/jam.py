"""A jam: friends with the link hear in their browser what this PC plays, at the same second.

The desktop app owns it: it makes the key and forgets it when the jam ends or the app closes,
so a link never outlives its jam and nothing is stored. The guests live there too (core/jam.py);
each one's browser keeps a token in a cookie."""
import hmac
import threading
import time
from collections import deque
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "assets" / "jam.html"
STATE_SECONDS = 0.25   # any number of guests asks the desktop at most this often
RECENT_TRACKS = 4      # a guest a moment behind is still finishing the previous one


class JamOver(Exception):
    """There is no jam with that key."""


class Jam:
    def __init__(self, desktop, clock=time.monotonic):
        self.desktop, self.clock = desktop, clock
        self.lock = threading.Lock()
        self._state, self._asked = None, None
        self._key, self._tracks = None, deque(maxlen=RECENT_TRACKS)
        self._present = set()   # guests whose page asked since the last time the desktop was told

    def state(self, key, token=None):
        """What the desktop plays, if key is the running jam's. "heard" was true at the
        instant "at" of the monotonic clock, which every process of this PC shares."""
        with self.lock:
            if self._asked is None or self.clock() - self._asked >= STATE_SECONDS:
                present, self._present = self._present, set()
                self._state = self.desktop.call("jam_state", {"present": sorted(present)})
                self._asked = self.clock()
                self._remember(self._state)
            state = self._state
        current = state.get("jam")
        if not current or not hmac.compare_digest(current.encode(), key.encode()):
            raise JamOver()
        if token is not None and self._guest(state, token) is not None:
            with self.lock:
                self._present.add(token)
        return state

    @staticmethod
    def _guest(state, token):
        return next((p for p in state["people"] if hmac.compare_digest(p["token"].encode(), token.encode())), None)

    def guest(self, key, token):
        """The person with that token in this jam, or None."""
        state = self.state(key, token)
        return self._guest(state, token) if token else None

    def order(self, key, name, args):
        """A guest's command for the desktop. The next state() shows its effect."""
        self.state(key)
        try:
            return self.desktop.call(name, {"key": key, **args})
        finally:
            with self.lock:
                self._asked = None

    def _remember(self, state):
        if state.get("jam") != self._key:
            self._key = state.get("jam")
            self._tracks.clear()
        for track_id in (state.get("track_id"), state.get("next_id")):
            if track_id is not None:
                if track_id in self._tracks:
                    self._tracks.remove(track_id)
                self._tracks.append(track_id)

    def lent(self, track_id):
        """The track with that id if a guest lent it, or None."""
        with self.lock:
            return next((t for t in self._state["lent"] if t["id"] == track_id), None)

    def allows(self, key, track_id):
        """A guest only gets the files that are playing, not the whole library."""
        self.state(key)
        with self.lock:
            return track_id in self._tracks
