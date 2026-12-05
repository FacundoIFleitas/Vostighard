import asyncio
import threading

from dbus_next import PropertyAccess, Variant
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, dbus_property, method

from PySide6.QtCore import QObject, Signal

NOMBRE_BUS = "org.mpris.MediaPlayer2.vostighard"
RUTA = "/org/mpris/MediaPlayer2"


class _Raiz(ServiceInterface):
    def __init__(self):
        super().__init__("org.mpris.MediaPlayer2")

    @method()
    def Raise(self):
        pass

    @method()
    def Quit(self):
        pass

    @dbus_property(access=PropertyAccess.READ)
    def CanQuit(self) -> "b":
        return False

    @dbus_property(access=PropertyAccess.READ)
    def CanRaise(self) -> "b":
        return False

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


class _Reproductor(ServiceInterface):
    def __init__(self, puente):
        super().__init__("org.mpris.MediaPlayer2.Player")
        self.puente = puente
        self.estado = "Stopped"
        self.meta = {"mpris:trackid": Variant("o", "/org/vostighard/ninguno")}

    # --- órdenes que llegan del escritorio ---
    @method()
    def Next(self):
        self.puente.siguiente.emit()

    @method()
    def Previous(self):
        self.puente.anterior.emit()

    @method()
    def Pause(self):
        self.puente.pausar.emit()

    @method()
    def PlayPause(self):
        self.puente.alternar.emit()

    @method()
    def Stop(self):
        self.puente.pausar.emit()

    @method()
    def Play(self):
        self.puente.reanudar.emit()

    @method()
    def Seek(self, offset: "x"):
        pass

    @method()
    def SetPosition(self, track_id: "o", position: "x"):
        pass

    @method()
    def OpenUri(self, uri: "s"):
        pass

    # --- estado que el escritorio lee ---
    @dbus_property(access=PropertyAccess.READ)
    def PlaybackStatus(self) -> "s":
        return self.estado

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

    def set_estado(self, estado):
        self.estado = estado
        self.emit_properties_changed({"PlaybackStatus": estado})

    def set_meta(self, meta):
        self.meta = meta
        self.emit_properties_changed({"Metadata": meta})


class Mpris(QObject):
    """Anuncia Vostighard al escritorio para que las teclas de medios lleguen."""

    siguiente = Signal()
    anterior = Signal()
    pausar = Signal()
    reanudar = Signal()
    alternar = Signal()

    def __init__(self):
        super().__init__()
        self.loop = None
        self.player = _Reproductor(self)
        self.error = None
        threading.Thread(target=self._hilo, daemon=True).start()

    def _hilo(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._servir())
        except Exception as e:  # sin D-Bus o la librería falló: la app sigue igual
            self.error = e
            print("MPRIS desactivado:", e)

    async def _servir(self):
        bus = await MessageBus().connect()
        bus.export(RUTA, _Raiz())
        bus.export(RUTA, self.player)
        await bus.request_name(NOMBRE_BUS)
        await asyncio.Future()  # queda sirviendo mientras viva la app

    def _en_hilo(self, fn, *args):
        if self.loop is not None and self.error is None:
            self.loop.call_soon_threadsafe(fn, *args)

    # --- llamados desde la ventana ---
    def actualizar_tema(self, t):
        dur = int((t["duracion"] or 0) * 1_000_000)
        meta = {
            "mpris:trackid": Variant("o", f"/org/vostighard/track/{t['id']}"),
            "mpris:length": Variant("x", dur),
            "xesam:title": Variant("s", t["titulo"]),
            "xesam:artist": Variant("as", [t["artista"]]),
            "xesam:album": Variant("s", t["album"]),
        }
        self._en_hilo(self.player.set_meta, meta)
        self._en_hilo(self.player.set_estado, "Playing")

    def actualizar_pausa(self, pausado):
        self._en_hilo(self.player.set_estado, "Paused" if pausado else "Playing")

    def detener(self):
        self._en_hilo(self.player.set_estado, "Stopped")