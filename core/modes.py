import random

DECAY = 0.5        # weight multiplier for a track that was just played
FLOOR = 0.2        # minimum probability = FLOOR * (1 / number of tracks)
RECOVERY = 1.05    # every other track recovers weight slowly, up to 1.0


class Mode:
    def __init__(self, tracks):
        self.tracks = list(tracks)

    def next(self):
        raise NotImplementedError

    def register(self, track):
        """Called when a track counts as listened."""

    def pin(self, track):
        """Called when a track starts playing."""


class Sequential(Mode):
    def __init__(self, tracks):
        super().__init__(tracks)
        self.i = 0

    def peek(self):
        return self.tracks[self.i % len(self.tracks)]

    def next(self):
        track = self.peek()
        self.i += 1
        return track

    def pin(self, track):
        for n, t in enumerate(self.tracks):
            if t["id"] == track["id"]:
                self.i = n + 1
                return


class Shuffle(Mode):
    def next(self):
        return random.choice(self.tracks)


class DecayShuffle(Mode):
    def __init__(self, tracks, weights=None):
        super().__init__(tracks)
        self.weights = {t["id"]: 1.0 for t in self.tracks}
        if weights:
            self.weights.update({k: v for k, v in weights.items() if k in self.weights})

    def probabilities(self):
        total = sum(self.weights.values())
        return {tid: w / total for tid, w in self.weights.items()}

    def next(self):
        weights = [self.weights[t["id"]] for t in self.tracks]
        return random.choices(self.tracks, weights=weights, k=1)[0]

    def _min_weight(self):
        # Weight that gives a probability of FLOOR / n when every other track is at 1.0.
        n = len(self.tracks)
        if n <= 1:
            return 1.0
        target = FLOOR / n
        return target * (n - 1) / (1 - target)

    def register(self, track):
        tid = track["id"]
        if tid not in self.weights:   # left the pool while it was playing
            return
        self.weights[tid] = max(self.weights[tid] * DECAY, self._min_weight())
        for other in self.weights:
            if other != tid:
                self.weights[other] = min(self.weights[other] * RECOVERY, 1.0)


MODES = {
    "decay": DecayShuffle,
    "shuffle": Shuffle,
    "sequential": Sequential,
}
