"""Slows down whoever tries keys at random: after too many wrong ones from one address,
that address gets no answer for a while. Valid keys are never guessed (256 bits); this keeps
bots knocking on a public address from costing anything."""
import time
from collections import OrderedDict, deque

ALLOWED_FAILURES = 10
WINDOW_SECONDS = 600
MAX_ADDRESSES = 10_000
LOCAL = {"127.0.0.1", "::1"}


def client_address(request):
    """The caller's address. Behind `tailscale serve`/`funnel` the connection comes from this PC,
    and the proxy puts the real one last in X-Forwarded-For."""
    host = request.client.host if request.client else ""
    forwarded = request.headers.get("x-forwarded-for")
    if host in LOCAL and forwarded:
        return forwarded.split(",")[-1].strip()
    return host


class FailedKeys:
    def __init__(self, allowed=ALLOWED_FAILURES, window=WINDOW_SECONDS, clock=time.monotonic):
        self.allowed, self.window, self.clock = allowed, window, clock
        self.by_address = OrderedDict()

    def _recent(self, address):
        times = self.by_address.get(address)
        if times is None:
            return None
        limit = self.clock() - self.window
        while times and times[0] < limit:
            times.popleft()
        if not times:
            del self.by_address[address]
            return None
        return times

    def blocked(self, address):
        times = self._recent(address)
        return times is not None and len(times) >= self.allowed

    def failed(self, address):
        times = self._recent(address)
        if times is None:
            times = self.by_address[address] = deque(maxlen=self.allowed)
            if len(self.by_address) > MAX_ADDRESSES:
                self.by_address.popitem(last=False)
        times.append(self.clock())
