"""The link to the desktop app on this PC, for the phone's remote control: commands go over
the local channel (see player/remote.py), never over the network."""
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from player import remote

TIMEOUT = 12
MAIN = Path(__file__).resolve().parent.parent / "main.py"


class DesktopClosed(Exception):
    """Vostighard is not open on the PC."""


class DesktopError(Exception):
    """The desktop refused the command; the text says why."""


class Desktop:
    def __init__(self, where=None):
        self.where = where
        self.pool = ThreadPoolExecutor(4)
        self.launched = None

    def call(self, name, args=None):
        future = self.pool.submit(remote.call, name, args or {}, self.where, TIMEOUT)
        try:
            return future.result(TIMEOUT + 1)
        except TimeoutError:
            raise DesktopError("La PC tardó demasiado en responder")
        except remote.Closed:
            raise DesktopClosed()
        except remote.Refused as e:
            raise DesktopError(str(e) or "No se pudo")

    def is_open(self):
        try:
            self.call("state")
            return True
        except (DesktopClosed, DesktopError):
            return False

    def open(self):
        """Start the desktop app in the user's graphical session, on its own so it stays alive
        if this server restarts."""
        if self.is_open():
            return
        if self.launched is not None and self.launched.poll() is None and time.monotonic() - self.launched_at < 30:
            return   # still starting
        try:
            self.launched = _launch()
        except OSError:
            raise DesktopError("No pude abrir Vostighard en la PC")
        self.launched_at = time.monotonic()
        threading.Thread(target=self.launched.wait, daemon=True).start()
        try:
            code = self.launched.wait(3)
        except subprocess.TimeoutExpired:
            return
        raise DesktopError("No pude abrir Vostighard en la PC: ¿está iniciada la sesión?" if code else
                           "Vostighard se cerró al abrirse en la PC")


def _launch():
    quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if sys.platform == "win32":
        if getattr(sys, "frozen", False):   # the installed program: the same exe opens the app
            command = [sys.executable]
        else:
            windowed = Path(sys.executable).with_name("pythonw.exe")
            command = [str(windowed if windowed.exists() else sys.executable), str(MAIN)]
        return subprocess.Popen(command, creationflags=subprocess.DETACHED_PROCESS |
                                subprocess.CREATE_NEW_PROCESS_GROUP, **quiet)
    command = ["systemd-run", "--user", "--scope", "--quiet", "--", sys.executable, str(MAIN)]
    return subprocess.Popen(command, start_new_session=True, **quiet)
