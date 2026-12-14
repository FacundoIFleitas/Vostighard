"""The local channel between the phone server and the desktop app on the same PC, never over
the network: a Unix socket in the user's private runtime folder (Linux) or a named pipe that
only this user can open (Windows).

One request per connection: a JSON line {"name", "args"} answered by a JSON line {"reply": ...}
or {"error": text} (a command that cannot be done; the text is shown on the phone). The client
closes the connection once it has the answer."""
import getpass
import json
import os
import re
import socket
import sys
import tempfile
import time
import traceback
from pathlib import Path

WINDOWS = sys.platform == "win32"
TIMEOUT = 12
MAX_LINE = 4 * 1024 * 1024
PIPE_ATTEMPTS = 10   # half a second


class Closed(Exception):
    """Nobody is listening: the desktop app is not open."""


class Refused(Exception):
    """The desktop could not do the command; the text says why."""


def address():
    override = os.environ.get("VOSTIGHARD_REMOTE")
    if override:
        return override
    if WINDOWS:
        user = re.sub(r"[^A-Za-z0-9_.-]", "_", getpass.getuser())
        return rf"\\.\pipe\vostighard-remote-{user}"
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and Path(runtime).is_dir():
        return str(Path(runtime) / "vostighard-remote")
    return str(Path(tempfile.gettempdir()) / f"vostighard-remote-{os.getuid()}")


def alive(where=None):
    """Whether an app is already listening, without waiting for it to answer (it may be busy starting)."""
    where = where or address()
    try:
        if WINDOWS:
            _open_pipe(where).close()
        else:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(1)
                s.connect(where)
        return True
    except FileNotFoundError:
        return False
    except ConnectionRefusedError:
        return False   # a socket file left by a crash
    except OSError:
        return WINDOWS   # a pipe with every instance busy is still someone's


def request(name, args):
    return (json.dumps({"name": name, "args": args}) + "\n").encode()


def answer(handle, line):
    """The desktop's side: run one request line through handle(name, args) -> reply dict."""
    try:
        message = json.loads(line)
        name, args = message["name"], message.get("args") or {}
        if not isinstance(name, str) or not isinstance(args, dict):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return _line({"error": "Orden mal armada"})
    try:
        return _line({"reply": handle(name, args)})
    except ValueError as e:
        return _line({"error": str(e)})
    except Exception:
        traceback.print_exc()
        return _line({"error": "No se pudo hacer en la PC"})


def _line(message):
    return (json.dumps(message) + "\n").encode()


def call(name, args=None, where=None, timeout=TIMEOUT):
    """The server's side. Raises Closed, Refused or TimeoutError."""
    try:
        data = _exchange(where or address(), request(name, args or {}), timeout)
    except TimeoutError:
        raise
    except OSError:
        raise Closed()
    try:
        reply = json.loads(data)
    except ValueError:
        raise Closed()   # the app closed in the middle
    if "error" in reply:
        raise Refused(reply["error"])
    return reply.get("reply")


def _exchange(where, data, timeout):
    if WINDOWS:
        return _over_pipe(where, data)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(where)
        s.sendall(data)
        return _read_line(s.recv)


def _open_pipe(where, attempts=PIPE_ATTEMPTS):
    """Right after a client leaves, the app has no free instance of its pipe until its loop
    makes the next one (Windows then says it does not exist, or that it is busy): retry a moment."""
    for attempt in range(attempts):
        try:
            return open(where, "r+b", buffering=0)
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05)


def _over_pipe(where, data):
    """Blocking: the caller waits on it from another thread with its own time limit."""
    with _open_pipe(where) as pipe:
        pipe.write(data)
        return _read_line(pipe.read)


def _read_line(read):
    buffer = bytearray()
    while b"\n" not in buffer:
        chunk = read(65536)
        if not chunk:
            break
        buffer += chunk
        if len(buffer) > MAX_LINE:
            raise OSError("reply too long")
    return bytes(buffer.split(b"\n", 1)[0])
