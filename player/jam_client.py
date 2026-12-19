"""HTTP side of being a guest in somebody else's jam (server/app.py, /jam/{key}). No Qt, no audio."""
import http.client
import json
import re
import time
from urllib.parse import quote, urlsplit

TIMEOUT = 8
MAX_REPLY = 8 * 1024 * 1024
LOCAL = {"127.0.0.1", "localhost"}
CLOCKS = 20

_PATH = re.compile(r"/jam/([A-Za-z0-9_-]{16,64})/?")
_COOKIE = re.compile(r"\bguest=([A-Za-z0-9_-]+)")


class JamError(Exception):
    """The text is for the user; status is the HTTP one, or None without an answer."""

    def __init__(self, text, status=None):
        super().__init__(text)
        self.status = status


def parse_link(link):
    """(scheme, host, port, key). Only what a jam's link can be: HTTPS on Tailscale, or this PC."""
    try:
        parts = urlsplit(link.strip())
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise JamError("Ese link no es de una jam") from None
    path = _PATH.fullmatch(parts.path)
    trusted = (parts.scheme == "https" and host.endswith(".ts.net")) or (parts.scheme == "http" and host in LOCAL)
    if path is None or not trusted or parts.username is not None:
        raise JamError("Ese link no es de una jam")
    return parts.scheme, host, port, path[1]


class JamClient:
    """Used from one thread: the connection stays open, so that asking the clock is quick."""

    def __init__(self, link):
        self.scheme, self.host, self.port, key = parse_link(link)
        self.path = f"/jam/{key}"
        self.base = f"{self.scheme}://{self.host}{f':{self.port}' if self.port else ''}{self.path}"
        self.token = None
        self.connection = None
        self.clocks = []

    def _connect(self):
        kind = http.client.HTTPSConnection if self.scheme == "https" else http.client.HTTPConnection
        self.connection = kind(self.host, self.port, timeout=TIMEOUT)

    def request(self, method, path, body=None):
        headers = {"Cookie": f"guest={self.token}"} if self.token else {}
        if body is not None:
            body = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        for last in (False, True):
            fresh = self.connection is None
            if fresh:
                self._connect()
            try:
                self.connection.request(method, self.path + path, body, headers)
                reply = self.connection.getresponse()
                data = reply.read(MAX_REPLY + 1)
                break
            except (OSError, http.client.HTTPException):
                self.close()
                # a kept connection the other side had closed; a POST might have arrived, so never twice
                if fresh or last or method != "GET":
                    raise JamError("No hay conexión con la PC de la jam") from None
        if len(data) > MAX_REPLY:
            self.close()
            raise JamError("La PC de la jam respondió algo raro")
        if reply.status != 200:
            raise JamError(_detail(data), reply.status)
        return reply, data

    def json(self, method, path, body=None):
        reply, data = self.request(method, path, body)
        try:
            return reply, json.loads(data)
        except ValueError:
            raise JamError("La PC de la jam respondió algo raro") from None

    def join(self, name):
        """Enter; returns the name one got (another one if it was taken)."""
        reply, answer = self.json("POST", "/join", {"name": name})
        cookie = _COOKIE.search(reply.getheader("Set-Cookie") or "")
        if cookie is None:
            raise JamError("La PC de la jam respondió algo raro")
        self.token = cookie[1]
        return answer["name"]

    def state(self):
        return self.json("GET", "/state")[1]

    def read_clock(self):
        """Seconds to add to this PC's monotonic clock to get the other one's: the quickest
        round trip of the last ones has the least room for error."""
        before = time.monotonic()
        now = self.json("GET", "/clock")[1]["now"]
        after = time.monotonic()
        self.clocks = [*self.clocks[1 - CLOCKS:], (after - before, now - (before + after) / 2)]
        return min(self.clocks)[1]

    def search(self, text):
        return self.json("GET", f"/search?q={quote(text[:200], safe='')}")[1]

    def add(self, track_id):
        return self.json("POST", "/queue", {"track_id": track_id})[1]

    def take_out(self, entry):
        return self.json("POST", "/take_out", {"entry": entry})[1]

    def control(self, action):
        return self.json("POST", "/control", {"action": action})[1]

    def cover(self, track_id):
        return self.request("GET", f"/cover/{track_id}")[1]

    def track_url(self, track_id):
        return f"{self.base}/tracks/{int(track_id)}"

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None


def _detail(data):
    try:
        detail = json.loads(data)["detail"]
    except (ValueError, KeyError, TypeError):
        detail = None
    return detail if isinstance(detail, str) else "La PC de la jam no responde"
