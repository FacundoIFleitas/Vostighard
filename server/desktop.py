"""The link to the desktop app on this PC, for the phone's remote control: commands go over
the user's session D-Bus (see player/remote.py), never over the network."""
import asyncio
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

from player import remote

TIMEOUT = 12
MAIN = Path(__file__).resolve().parent.parent / "main.py"


class DesktopClosed(Exception):
    """Vostighard is not open on the PC (or there is no session D-Bus)."""


class DesktopError(Exception):
    """The desktop refused the command; the text says why."""


class Desktop:
    def __init__(self, bus_address=None):
        self.bus_address = bus_address
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.bus = None
        self.launched = None

    def call(self, name, args=None):
        future = asyncio.run_coroutine_threadsafe(self._call(name, args or {}), self.loop)
        try:
            return future.result(TIMEOUT)
        except TimeoutError:
            future.cancel()
            raise DesktopError("La PC tardó demasiado en responder")

    async def _call(self, name, args):
        from dbus_next import Message, MessageType
        from dbus_next.aio import MessageBus
        try:
            if self.bus is None or not self.bus.connected:
                self.bus = await MessageBus(bus_address=self.bus_address).connect()
        except Exception:
            self.bus = None
            raise DesktopClosed()
        try:
            reply = await self.bus.call(Message(
                destination=remote.BUS_NAME, path=remote.OBJECT_PATH, interface=remote.INTERFACE,
                member="Call", signature="ss", body=[name, json.dumps(args)]))
        except OSError:
            self.bus = None
            raise DesktopClosed()
        if reply.message_type == MessageType.ERROR:
            if reply.error_name == remote.ERROR:
                raise DesktopError(reply.body[0] if reply.body else "No se pudo")
            raise DesktopClosed()   # nobody owns the name: the app is closed
        return json.loads(reply.body[0])

    def is_open(self):
        try:
            self.call("state")
            return True
        except (DesktopClosed, DesktopError):
            return False

    def open(self):
        """Start the desktop app in the user's graphical session. Its own scope keeps it alive
        if this server restarts."""
        if self.is_open():
            return
        if self.launched is not None and self.launched.poll() is None and time.monotonic() - self.launched_at < 30:
            return   # still starting
        command = ["systemd-run", "--user", "--scope", "--quiet", "--", sys.executable, str(MAIN)]
        try:
            self.launched = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL, start_new_session=True)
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
