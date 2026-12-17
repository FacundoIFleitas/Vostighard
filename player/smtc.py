"""Windows' media controls (System Media Transport Controls): media keys, Bluetooth headphones
and the panel next to the volume reach Vostighard, which shows the track and its cover there.

A MediaPlayer whose own commands are off is the documented way for a desktop app to get the
controls without a window handle; it never plays anything itself. Same signals and methods as
Mpris, so the window connects either one."""
from PySide6.QtCore import QObject, Signal

from player.art import cover_path


MODULE_NOT_FOUND = -2147024770   # 0x8007007E: Windows N editions lack Media Foundation


def explain(error):
    codes = (getattr(error, "winerror", None), getattr(error, "hresult", None))
    if MODULE_NOT_FOUND in codes or str(MODULE_NOT_FOUND) in str(error):
        return ("falta el Media Feature Pack de Windows (las ediciones N no lo traen): "
                "Configuración → Aplicaciones → Características opcionales")
    return error


class Smtc(QObject):
    next = Signal()
    previous = Signal()
    pause = Signal()
    play = Signal()
    toggle = Signal()
    raise_window = Signal()   # Windows has no such button; kept for the window's wiring

    def __init__(self):
        super().__init__()
        self.error = None
        self.controls = None
        try:
            self._start()
        except Exception as e:   # no WinRT packages or no media support: the app works without keys
            self.error = e
            print("Controles de medios de Windows desactivados:", explain(e))

    def _start(self):
        from winrt.windows.media.playback import MediaPlayer
        self._player = MediaPlayer()
        self._player.command_manager.is_enabled = False
        c = self._player.system_media_transport_controls
        c.is_play_enabled = c.is_pause_enabled = True
        c.is_next_enabled = c.is_previous_enabled = True
        self._token = c.add_button_pressed(lambda sender, args: self.pressed(args.button.name))
        self.controls = c

    def pressed(self, button):
        """From a Windows thread: the signals reach the window on the GUI thread."""
        signal = {"PLAY": self.play, "PAUSE": self.pause, "NEXT": self.next,
                  "PREVIOUS": self.previous, "STOP": self.pause}.get(button)
        if signal is not None:
            signal.emit()

    def update_track(self, t):
        if self.controls is None:
            return
        from winrt.windows.media import MediaPlaybackStatus, MediaPlaybackType
        updater = self.controls.display_updater
        updater.type = MediaPlaybackType.MUSIC
        music = updater.music_properties
        music.title = t["title"] or ""
        music.artist = t["artist"] or ""
        music.album_title = t["album"] or ""
        path = cover_path(dict(t))
        try:
            from winrt.windows.foundation import Uri
            from winrt.windows.storage.streams import RandomAccessStreamReference
            updater.thumbnail = RandomAccessStreamReference.create_from_uri(Uri(path.as_uri())) if path else None
        except Exception:
            pass   # the track still shows, without its cover
        updater.update()
        self.controls.playback_status = MediaPlaybackStatus.PLAYING

    def update_paused(self, paused):
        if self.controls is not None:
            from winrt.windows.media import MediaPlaybackStatus
            self.controls.playback_status = MediaPlaybackStatus.PAUSED if paused else MediaPlaybackStatus.PLAYING

    def stop(self):
        if self.controls is not None:
            from winrt.windows.media import MediaPlaybackStatus
            self.controls.playback_status = MediaPlaybackStatus.STOPPED
