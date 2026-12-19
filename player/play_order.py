from core.modes import MODES, DecayShuffle, Sequential

MAX_HISTORY = 200


class PlayOrder:
    """Decides what plays: history, explicit queue and playback mode. No audio here.

    peek() always returns what advance() would return, so the engine can preload it.
    """

    def __init__(self):
        self.tracks = []
        self.mode_name = "decay"
        self.mode = None
        self.current = None
        self.history = []
        self.hpos = -1
        self.queue = []
        self.upcoming = None

    def start(self, tracks, track=None, weights=None):
        """New pool. If track is None, the mode picks the first one."""
        self.tracks = list(tracks)
        self.queue = []
        self.upcoming = None
        self.current = None
        self._create_mode(weights)
        if track is None:
            track = self.tracks[0] if isinstance(self.mode, Sequential) else self.mode.next()
        self.history = [track]
        self.hpos = 0
        self._set_current(track)
        return track

    def update_tracks(self, tracks, weights=None):
        self.tracks = list(tracks)
        ids = {t["id"] for t in self.tracks}
        if self.upcoming is not None and self.upcoming["id"] not in ids:
            self.upcoming = None
        self._create_mode(weights)
        self._ensure_upcoming()

    def set_mode(self, name, weights=None):
        self.mode_name = name
        self.upcoming = None
        self._create_mode(weights)
        self._ensure_upcoming()

    def peek(self):
        if self.hpos < len(self.history) - 1:
            return self.history[self.hpos + 1]
        if self.queue:
            return self.queue[0]
        if self.mode is None:
            return None
        if isinstance(self.mode, Sequential):
            return self.mode.peek()
        self._ensure_upcoming()
        return self.upcoming

    def advance(self):
        if self.hpos < len(self.history) - 1:
            self.hpos += 1
            self._set_current(self.history[self.hpos])
            return self.current
        if self.queue:
            track = self.queue.pop(0)
            pin = False   # queued tracks don't move the sequential position
        elif self.mode is None:
            return None
        elif isinstance(self.mode, Sequential):
            track, pin = self.mode.next(), True
        else:
            self._ensure_upcoming()
            track, self.upcoming, pin = self.upcoming, None, True
        self._push_history(track)
        self._set_current(track, pin)
        return track

    def back(self):
        if self.hpos <= 0:
            return None
        self.hpos -= 1
        self._set_current(self.history[self.hpos])
        return self.current

    def jump(self, track, from_queue=False):
        if from_queue:
            self.dequeue(track)
        if self.upcoming is not None and self.upcoming["id"] == track["id"]:
            self.upcoming = None
        self._push_history(track)
        self._set_current(track)

    def play_next(self, tracks):
        self.queue[0:0] = list(tracks)

    def enqueue(self, tracks):
        self.queue.extend(tracks)

    def dequeue(self, track):
        i = next((i for i, t in enumerate(self.queue) if t is track), None)
        if i is None:
            i = next((i for i, t in enumerate(self.queue) if t["id"] == track["id"]), None)
        if i is None:
            return False
        del self.queue[i]
        return True

    def move_queued(self, source, target):
        """Move queue[source] so it ends up at index 'target'. False if an index is invalid."""
        if not (0 <= source < len(self.queue) and 0 <= target < len(self.queue)):
            return False
        self.queue.insert(target, self.queue.pop(source))
        return True

    def view(self):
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
                first = ids.index(ahead[-1]["id"]) + 1
            else:
                first = self.mode.i
            count = min(max(0, 10 - len(ahead)), n)
            rest = [self.tracks[(first + k) % n] for k in range(count)]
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

    def _set_current(self, track, pin=True):
        self.current = track
        if pin and self.mode is not None:
            self.mode.pin(track)
        self._ensure_upcoming()

    def _push_history(self, track):
        del self.history[self.hpos + 1:]
        self.history.append(track)
        if len(self.history) > MAX_HISTORY:
            del self.history[0]
        self.hpos = len(self.history) - 1

    def _pick(self, attempts=20):
        """A random track other than the current one (when there is a choice)."""
        track = self.mode.next()
        for _ in range(attempts):
            if self.current is None or len(self.tracks) < 2 or track["id"] != self.current["id"]:
                break
            track = self.mode.next()
        return track

    def _ensure_upcoming(self):
        if (self.upcoming is None and self.mode is not None
                and not isinstance(self.mode, Sequential)):
            self.upcoming = self._pick()

    def _create_mode(self, weights):
        if not self.tracks:
            self.mode = None
            return
        if self.mode_name == "decay":
            self.mode = DecayShuffle(self.tracks, weights=weights)
        else:
            self.mode = MODES[self.mode_name](self.tracks)
        if self.current is not None:
            self.mode.pin(self.current)
