import asyncio
import threading
from pathlib import Path

from dbus_next import PropertyAccess, Variant
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, dbus_property, method

from PySide6.QtCore import QObject, Signal

from core.covers import album_cover
from player import remote

BUS_NAME = "org.mpris.MediaPlayer2.vostighard"
OBJECT_PATH = "/org/mpris/MediaPlayer2"
ART_CACHE = Path.home() / ".cache" / "vostighard"


class _Root(ServiceInterface):
    def __init__(self, bridge):
        super().__init__("org.mpris.MediaPlayer2")
        self.bridge = bridge

    @method()
    def Raise(self):
        self.bridge.raise_window.emit()

    @method()
    def Quit(self):
        pass

    @dbus_property(access=PropertyAccess.READ)
    def CanQuit(self) -> "b":
        return False

    @dbus_property(access=PropertyAccess.READ)
    def CanRaise(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def DesktopEntry(self) -> "s":
        return "vostighard"

    @dbus_property(access=PropertyAccess.READ)
    def HasTrackList(self) -> "b":
        return False

    @dbus_property(access=PropertyAccess.READ)
    def Identity(self) -> "s":
        return "Vostighard"

    @dbus_property(access=PropertyAccess.READ)
    def SupportedUriSchemes(self) -> "as":
        return ["file"]

    @dbus_property(access=PropertyAccess.READ)
    def SupportedMimeTypes(self) -> "as":
        return ["audio/flac", "audio/mpeg"]


class _Player(ServiceInterface):
    def __init__(self, bridge):
        super().__init__("org.mpris.MediaPlayer2.Player")
        self.bridge = bridge
        self.status = "Stopped"
        self.meta = {"mpris:trackid": Variant("o", "/org/vostighard/none")}

    @method()
    def Next(self):
        self.bridge.next.emit()

    @method()
    def Previous(self):
        self.bridge.previous.emit()

    @method()
    def Pause(self):
        self.bridge.pause.emit()

    @method()
    def PlayPause(self):
        self.bridge.toggle.emit()

    @method()
    def Stop(self):
        self.bridge.pause.emit()

    @method()
    def Play(self):
        self.bridge.play.emit()

    @method()
    def Seek(self, offset: "x"):
        pass

    @method()
    def SetPosition(self, track_id: "o", position: "x"):
        pass

    @method()
    def OpenUri(self, uri: "s"):
        pass

    @dbus_property(access=PropertyAccess.READ)
    def PlaybackStatus(self) -> "s":
        return self.status

    @dbus_property(access=PropertyAccess.READ)
    def Metadata(self) -> "a{sv}":
        return self.meta

    @dbus_property(access=PropertyAccess.READ)
    def Position(self) -> "x":
        return 0

    @dbus_property(access=PropertyAccess.READ)
    def Volume(self) -> "d":
        return 1.0

    @dbus_property(access=PropertyAccess.READ)
    def Rate(self) -> "d":
        return 1.0

    @dbus_property(access=PropertyAccess.READ)
    def MinimumRate(self) -> "d":
        return 1.0

    @dbus_property(access=PropertyAccess.READ)
    def MaximumRate(self) -> "d":
        return 1.0

    @dbus_property(access=PropertyAccess.READ)
    def CanGoNext(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanGoPrevious(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanPlay(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanPause(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanSeek(self) -> "b":
        return False

    @dbus_property(access=PropertyAccess.READ)
    def CanControl(self) -> "b":
        return True

    def set_status(self, status):
        self.status = status
        self.emit_properties_changed({"PlaybackStatus": status})

    def set_meta(self, meta):
        self.meta = meta
        self.emit_properties_changed({"Metadata": meta})


class Mpris(QObject):
    """Publishes Vostighard on D-Bus so media keys and the desktop media control reach it."""

    next = Signal()
    previous = Signal()
    pause = Signal()
    play = Signal()
    toggle = Signal()
    raise_window = Signal()

    def __init__(self, remote_handler=None):
        super().__init__()
        self.remote_handler = remote_handler   # the phone server's remote control, on the same bus
        self.loop = None
        self.player = _Player(self)
        self.error = None
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._serve())
        except Exception as e:  # no D-Bus: the app keeps working without media keys
            self.error = e
            print("MPRIS desactivado:", e)

    async def _serve(self):
        bus = await MessageBus().connect()
        bus.export(OBJECT_PATH, _Root(self))
        bus.export(OBJECT_PATH, self.player)
        await bus.request_name(BUS_NAME)
        if self.remote_handler is not None:
            bus.export(remote.OBJECT_PATH, remote.RemoteInterface(self.remote_handler))
            await bus.request_name(remote.BUS_NAME)
        await asyncio.Future()

    def _call(self, fn, *args):
        if self.loop is not None and self.error is None:
            self.loop.call_soon_threadsafe(fn, *args)

    def update_track(self, t):
        self._call(self._publish_track, dict(t))

    def _publish_track(self, t):
        meta = {
            "mpris:trackid": Variant("o", f"/org/vostighard/track/{t['id']}"),
            "mpris:length": Variant("x", int((t["duration"] or 0) * 1_000_000)),
            "xesam:title": Variant("s", t["title"]),
            "xesam:artist": Variant("as", [t["artist"]]),
            "xesam:album": Variant("s", t["album"]),
        }
        art = _art_url(t)
        if art:
            meta["mpris:artUrl"] = Variant("s", art)
        self.player.set_meta(meta)
        self.player.set_status("Playing")

    def update_paused(self, paused):
        self._call(self.player.set_status, "Paused" if paused else "Playing")

    def stop(self):
        self._call(self.player.set_status, "Stopped")

def _art_url(t):
    cover = album_cover(t["album_path"])
    if isinstance(cover, bytes):
        ART_CACHE.mkdir(parents=True, exist_ok=True)
        extension = ".png" if cover.startswith(b"\x89PNG") else ".jpg"
        path = ART_CACHE / f"album-{t['album_id']}{extension}"
        if not path.exists():
            path.write_bytes(cover)
        return path.as_uri()
    return Path(cover).as_uri() if cover else None
