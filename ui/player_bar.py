import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from core import jam_files
from core.covers import album_cover
from core.jam import MAX_WAITING
from player.audio_output import describe, device_formats, file_format, stream_format
from player import equalizer
from player.engine import Engine
from player.jam_follower import JamFollower
from ui.equalizer_dialog import EqualizerDialog
from ui.icons import icon
from ui.jam_dialog import JamDialog
from ui.remote_control import RemoteControl, RemoteServer
from ui.style import BACKGROUND, LINK, MUTED, TEXT, format_duration
from ui.widgets import SeekSlider

if sys.platform == "win32":
    from player.smtc import Smtc as Mpris   # Windows' media controls, same signals
else:
    try:
        from player.mpris import Mpris
    except ImportError:
        Mpris = None

NOW_PLAYING_COVER = 60
DEVICE_SETTLE_MS = 1200   # time for the audio server to (re)open the device at the new rate
BIT_PERFECT_TIP = ("Volumen de la app fijo en 100: la señal llega sin modificar.\n"
                   "Usá el volumen del sistema o el de los auriculares.")


class PlayerBarMixin:
    """Bottom playback bar, keyboard shortcuts and media keys."""

    def _build_player_bar(self):
        settings = QSettings("Vostighard", "Vostighard")
        self.engine = Engine(self.con)
        self.np_cover_album = None
        self.np_empty = QPixmap(NOW_PLAYING_COVER, NOW_PLAYING_COVER)
        self.np_empty.fill(QColor("#26262D"))

        bar = QWidget()
        bar.setObjectName("player_bar")
        bar.setFixedHeight(88)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(16)

        self.np_cover = QLabel()
        self.np_cover.setFixedSize(NOW_PLAYING_COVER, NOW_PLAYING_COVER)
        self.np_cover.setPixmap(self.np_empty)
        self.np_title = QLabel("Nada sonando")
        self.np_title.setObjectName("np_title")
        self.np_title.setMinimumWidth(1)
        self.np_sub = QLabel("")
        self.np_sub.setObjectName("np_sub")
        for label in (self.np_title, self.np_sub):
            label.setTextFormat(Qt.PlainText)   # names also come from other people's PCs
        self.np_sub.setMinimumWidth(1)
        self.np_format = QLabel("")
        self.np_format.setObjectName("np_format")
        self.np_format.setMinimumWidth(1)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addStretch()
        texts.addWidget(self.np_title)
        texts.addWidget(self.np_sub)
        texts.addWidget(self.np_format)
        texts.addStretch()
        left = QWidget()
        left.setFixedWidth(330)
        left_lay = QHBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.addWidget(self.np_cover)
        left_lay.addLayout(texts)
        lay.addWidget(left)

        self.btn_prev = QPushButton()
        self.btn_prev.setObjectName("ctl")
        self.btn_prev.setIcon(icon("previous", TEXT, 20))
        self.btn_prev.setToolTip("Anterior")
        self.btn_play = QPushButton()
        self.btn_play.setObjectName("play")
        self.btn_play.setIconSize(QSize(18, 18))
        self._show_paused(True)
        self.btn_next = QPushButton()
        self.btn_next.setObjectName("ctl")
        self.btn_next.setIcon(icon("next", TEXT, 20))
        self.btn_next.setToolTip("Siguiente")
        for b in (self.btn_prev, self.btn_next):
            b.setIconSize(QSize(20, 20))
        controls = QHBoxLayout()
        controls.setSpacing(10)
        controls.addStretch()
        for b in (self.btn_prev, self.btn_play, self.btn_next):
            controls.addWidget(b)
        controls.addStretch()
        self.time_now = QLabel("0:00")
        self.time_now.setObjectName("time")
        self.time_total = QLabel("0:00")
        self.time_total.setObjectName("time")
        self.progress = SeekSlider(Qt.Horizontal)
        self.progress.setRange(0, 0)
        progress_row = QHBoxLayout()
        progress_row.addWidget(self.time_now)
        progress_row.addWidget(self.progress, 1)
        progress_row.addWidget(self.time_total)
        center = QVBoxLayout()
        center.addLayout(controls)
        center.addLayout(progress_row)
        lay.addLayout(center, 1)

        self.mode_combo = QComboBox()
        for text, key in (("Decaimiento", "decay"), ("Aleatorio", "shuffle"), ("Secuencial", "sequential")):
            self.mode_combo.addItem(text, key)
        saved_mode = self.mode_combo.findData(settings.value("mode", "decay"))
        if saved_mode >= 0:
            self.mode_combo.setCurrentIndex(saved_mode)
            self.engine.order.mode_name = self.mode_combo.currentData()
        self.volume = SeekSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(110)
        self.volume_text = QLabel()
        self.volume_text.setObjectName("time")
        self.volume_text.setFixedWidth(30)
        volume_row = QHBoxLayout()
        volume_icon = QLabel()
        volume_icon.setPixmap(icon("volume", MUTED, 18).pixmap(18, 18))
        volume_row.addWidget(volume_icon)
        volume_row.addWidget(self.volume)
        volume_row.addWidget(self.volume_text)
        self.btn_bit_perfect = QPushButton("Bit-perfect")
        self.btn_bit_perfect.setObjectName("toggle")
        self.btn_bit_perfect.setCheckable(True)
        self.btn_bit_perfect.setFocusPolicy(Qt.NoFocus)
        self.btn_bit_perfect.setToolTip(BIT_PERFECT_TIP)
        volume_row.addWidget(self.btn_bit_perfect)
        self.btn_eq = QPushButton("EQ")
        self.btn_eq.setObjectName("toggle")
        self.btn_eq.setCheckable(True)
        self.btn_eq.setFocusPolicy(Qt.NoFocus)
        self.btn_eq.clicked.connect(self._open_equalizer)
        volume_row.addWidget(self.btn_eq)
        self.btn_queue = QPushButton(" Cola")
        self.btn_queue.setIcon(icon("queue", TEXT, 18))
        self.btn_queue.setObjectName("ctl")
        self.btn_queue.setCheckable(True)
        self.btn_queue.setFocusPolicy(Qt.NoFocus)
        self.btn_jam = QPushButton("Jam")
        self.btn_jam.setObjectName("ctl")
        self.btn_jam.setCheckable(True)
        self.btn_jam.setFocusPolicy(Qt.NoFocus)
        self.btn_jam.setToolTip("Escuchar con amigos")
        self.btn_jam.clicked.connect(self._open_jam)
        self.jam_dialog = None
        mode_row = QHBoxLayout()
        mode_row.addWidget(self.mode_combo, 1)
        mode_row.addWidget(self.btn_jam)
        mode_row.addWidget(self.btn_queue)
        right = QVBoxLayout()
        right.addLayout(mode_row)
        right.addLayout(volume_row)
        lay.addLayout(right)

        e = self.engine
        self.following = None   # JamFollower while in somebody else's jam
        self.btn_prev.clicked.connect(self._previous)
        self.btn_play.clicked.connect(self._toggle_play)
        self.btn_next.clicked.connect(self._next)
        self.mode_combo.currentIndexChanged.connect(lambda _i: self._on_mode(self.mode_combo.currentData()))
        self.progress.released_at.connect(e.seek)
        self.progress.valueChanged.connect(self._on_progress_dragged)
        e.track_changed.connect(self._on_track_changed)
        e.position.connect(self._on_position)
        e.paused.connect(self._show_paused)
        e.stopped.connect(self._on_stopped)
        e.error.connect(self.np_sub.setText)
        e.gave_up.connect(self._playback_gave_up)
        e.offered.connect(self._offer_to_jam)

        start_volume = int(settings.value("volume", settings.value("volumen", 100)))
        self.volume.setValue(start_volume)
        self.volume_text.setText(str(start_volume))
        e.set_volume(start_volume)
        e.fade = settings.value("fade_pause", "true") == "true"
        self.volume.valueChanged.connect(self._on_volume)
        self.eq_enabled = settings.value("eq_enabled", "false") == "true"
        self.eq_gains = equalizer.decode(settings.value("eq_gains", ""))
        self.eq_dialog = None
        self.btn_bit_perfect.toggled.connect(self._set_bit_perfect)
        self.btn_bit_perfect.setChecked(settings.value("bit_perfect", "false") == "true")
        self._apply_equalizer()
        self._apply_normalization()
        for w in (self.btn_prev, self.btn_play, self.btn_next, self.mode_combo):
            w.setFocusPolicy(Qt.NoFocus)
        return bar

    def _on_track_changed(self, t):
        self.np_title.setText(t["title"])
        self.np_title.setToolTip(t["title"])
        self.np_sub.setText(f"{t['artist']} — {t['album']}")
        self._show_paused(False)
        self.time_now.setText("0:00")
        self.time_total.setText(format_duration(t["duration"]) or "0:00")
        if not self.progress.dragging:
            self.progress.setRange(0, int(t["duration"] or 0))
            self.progress.setValue(0)
        self.np_format.setText("")
        QTimer.singleShot(DEVICE_SETTLE_MS, lambda tid=t["id"]: self._show_format(tid))
        album_id = t["album_id"]
        self.np_cover_album = album_id
        self.np_cover.setPixmap(self.np_empty)
        self.covers.request(
            f"album:{album_id}",
            lambda: album_cover(t["album_path"]),
            lambda pm, album_id=album_id: self._set_np_cover(album_id, pm),
            t["album_path"],
        )

    def _show_paused(self, paused):
        self.btn_play.setIcon(icon("play" if paused else "pause", BACKGROUND, 18))
        self.btn_play.setToolTip("Reproducir" if paused else "Pausa")

    def _show_format(self, track_id):
        t = self.engine.current
        if t is None or t["id"] != track_id:
            return
        devices = self.engine.output_formats() if sys.platform == "win32" else device_formats()
        text, warning = describe(*file_format(t["path"]), devices)
        gain = self.engine.current_gain()
        if gain:
            text += f" · {gain:+.1f} dB".replace(".", ",")
        if self._equalizer_active():
            text += " · EQ"
        if warning:
            text += f'  <span style="color:{LINK}">→ {warning}</span>'
        self.np_format.setText(text)

    def _playback_gave_up(self, missing):
        """Nothing could be played. Missing files almost always mean the music moved."""
        if not missing:
            self.toast.show_text("No se pudo reproducir: revisá la salida de sonido")
            return
        QTimer.singleShot(0, lambda: self._offer_sync(missing))   # not from inside mpv's events

    def _offer_sync(self, missing):
        if self.sync is None and self._ask_sync(missing):
            self._sync_library()

    def _ask_sync(self, missing):
        what = "el archivo de un tema" if missing == 1 else f"los archivos de {missing} temas"
        box = QMessageBox(QMessageBox.Warning, "Faltan archivos",
                          f"No encuentro {what} en la carpeta de música: puede que se hayan movido o "
                          "renombrado.\n\nActualizar la biblioteca la vuelve a leer; las colecciones y "
                          "las escuchas siguen a los temas movidos.", parent=self)
        update = box.addButton("Actualizar biblioteca", QMessageBox.AcceptRole)
        box.addButton("Ahora no", QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is update

    def _set_bit_perfect(self, on):
        settings = QSettings("Vostighard", "Vostighard")
        settings.setValue("bit_perfect", "true" if on else "false")
        value = 100 if on else int(settings.value("volume", 100))
        self.volume.blockSignals(True)   # the user's volume stays saved for later
        self.volume.setValue(value)
        self.volume.blockSignals(False)
        self.volume.setEnabled(not on)
        self.volume_text.setText(str(value))
        self.engine.set_volume(value)
        self.engine.set_exclusive(on)
        self._apply_equalizer()
        self._apply_normalization()
        if self.eq_dialog is not None:
            self.eq_dialog.set_bit_perfect(on)

    def _normalization_mode(self):
        """Saved mode, or 'off' while bit-perfect is on."""
        if self.btn_bit_perfect.isChecked():
            return "off"
        return QSettings("Vostighard", "Vostighard").value("normalization", "off")

    def _apply_normalization(self):
        self.engine.set_normalization(self._normalization_mode())
        if self.engine.current is not None:
            self._show_format(self.engine.current["id"])

    def _equalizer_active(self):
        return self.eq_enabled and not self.btn_bit_perfect.isChecked() and any(self.eq_gains)

    def _apply_equalizer(self):
        active = self._equalizer_active()
        self.engine.set_equalizer(self.eq_gains if active else None)
        self.btn_eq.setChecked(active)
        if self.btn_bit_perfect.isChecked() and self.eq_enabled:
            self.btn_eq.setToolTip("Ecualizador en pausa: Bit-perfect está activo")
        else:
            self.btn_eq.setToolTip("Ecualizador")

    def _open_equalizer(self):
        self.btn_eq.setChecked(self._equalizer_active())   # the button shows state; clicking only opens
        if self.eq_dialog is None:
            self.eq_dialog = EqualizerDialog(self, self.eq_enabled, self.eq_gains,
                                             self.btn_bit_perfect.isChecked())
            self.eq_dialog.changed.connect(self._on_equalizer_changed)
        self.eq_dialog.show()
        self.eq_dialog.raise_()
        self.eq_dialog.activateWindow()

    def _on_jam_changed(self):
        self.btn_jam.setChecked(self._in_jam())
        self._refresh_queue()

    def _in_jam(self):
        return self.remote.jam is not None or self.following is not None

    def _open_jam(self):
        self.btn_jam.setChecked(self._in_jam())   # the button shows state; clicking only opens
        if self.jam_dialog is None:
            self.jam_dialog = JamDialog(self)
        self.jam_dialog.show()
        self.jam_dialog.raise_()
        self.jam_dialog.activateWindow()

    # ----- in somebody else's jam: the bar shows what plays there -----

    def _toggle_play(self):
        if self.following is not None:
            self.following.listen(not self.following.listening)
        else:
            self.engine.toggle_pause()

    def _next(self):
        self._jam_control("next") if self.following is not None else self.engine.next()

    def _previous(self):
        self._jam_control("previous") if self.following is not None else self.engine.previous()

    def _offer_to_jam(self, tracks):
        """Queued while in somebody else's jam: lend them."""
        f = self.following
        if f is None:
            return
        if not f.may_lend():
            self.toast.show_text("El dueño de la jam no habilitó sumar temas de otras bibliotecas")
            return
        chosen = tracks[:MAX_WAITING]
        f.lend(chosen)
        if len(tracks) > len(chosen):
            text = f"Mando los primeros {len(chosen)}: es el máximo a la vez"
        else:
            text = "Mandando «" + tracks[0]["title"] + "» a la jam" if len(tracks) == 1 else f"Mandando {len(tracks)} temas a la jam"
        self.toast.show_text(text)

    def _jam_control(self, action):
        """For everybody in the jam, if its owner lets the guests."""
        if self.following.may_control():
            self.following.control(action, self.toast.show_text)
        else:
            self.toast.show_text("Solo quien armó la jam maneja la música")

    def _follow_jam(self, link, name):
        """Raises JamError if link is not a jam's; whether one gets in comes later, by signals."""
        f = JamFollower(self.engine, link, name)
        self.following = f
        f.joined.connect(lambda _name: self._on_jam_joined())
        f.track_changed.connect(self._show_jam_track)
        f.cover.connect(self._show_jam_cover)
        f.position.connect(self._on_position)
        f.paused.connect(self._show_paused)
        f.not_sent.connect(self.toast.show_text)
        f.sent.connect(lambda title: self.toast.show_text(f"«{title}» ya está en la cola de la jam"))
        f.ended.connect(self._on_jam_left)
        if self.mpris is not None:
            f.paused.connect(self.mpris.update_paused)
        f.start()
        return f

    def _on_jam_joined(self):
        self.jam_covers = tempfile.TemporaryDirectory(prefix="vostighard-jam-")
        self.progress.setEnabled(False)   # only its owner can seek
        self._on_stopped()
        self.btn_jam.setChecked(True)

    def _on_jam_left(self, _why):
        self.following = None
        self.progress.setEnabled(True)
        self.btn_jam.setChecked(self._in_jam())
        if self.engine.current is None:
            self._on_stopped()

    def _show_jam_track(self, t):
        self.np_cover_album = None
        self.np_cover.setPixmap(self.np_empty)
        if t is None:
            self._on_stopped()
            return
        self.np_title.setText(t["title"])
        self.np_title.setToolTip(t["title"])
        self.np_sub.setText(f"{t['artist']} — {t['album']}")
        self.np_format.setText("")
        QTimer.singleShot(2 * DEVICE_SETTLE_MS, lambda: self._show_jam_format(t))
        self._tell_media_controls(t)

    def _tell_media_controls(self, t):
        if self.mpris is not None:
            self.mpris.update_track({**t, "album_path": str(Path(self.jam_covers.name) / str(t["id"]))})
            self.mpris.update_paused(self.following.is_paused())

    def _show_jam_cover(self, track_id, data):
        f = self.following
        if f is None or f.track is None or f.track["id"] != track_id:
            return
        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            return
        self.np_cover.setPixmap(pixmap.scaled(NOW_PLAYING_COVER, NOW_PLAYING_COVER,
                                              Qt.KeepAspectRatio, Qt.SmoothTransformation))
        folder = Path(self.jam_covers.name) / str(track_id)
        folder.mkdir(exist_ok=True)
        (folder / "cover.jpg").write_bytes(data)
        self._tell_media_controls(f.track)

    def _show_jam_format(self, t):
        f = self.following
        if f is None or f.track is not t:
            return
        devices = self.engine.output_formats() if sys.platform == "win32" else device_formats()
        text, warning = describe(*stream_format(t["format"], self.engine.player.audio_params), devices)
        if self._equalizer_active():
            text += " · EQ"
        if warning:
            text += f'  <span style="color:{LINK}">→ {warning}</span>'
        self.np_format.setText(text)

    def _on_equalizer_changed(self, enabled, gains):
        self.eq_enabled, self.eq_gains = enabled, tuple(gains)
        settings = QSettings("Vostighard", "Vostighard")
        settings.setValue("eq_enabled", "true" if enabled else "false")
        settings.setValue("eq_gains", equalizer.encode(gains))
        self._apply_equalizer()
        if self.engine.current is not None:
            self._show_format(self.engine.current["id"])

    def _set_np_cover(self, album_id, pm):
        if album_id != self.np_cover_album:
            return
        if pm is None:
            self.np_cover.setPixmap(self.np_empty)
        else:
            self.np_cover.setPixmap(pm.scaled(NOW_PLAYING_COVER, NOW_PLAYING_COVER,
                                              Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _on_stopped(self):
        self.np_title.setText("Nada sonando")
        self.np_sub.setText("")
        self.np_format.setText("")
        self.np_cover.setPixmap(self.np_empty)
        self._show_paused(True)
        self.progress.setRange(0, 0)

    def _on_position(self, seconds, duration):
        if self.progress.dragging:
            return
        self.progress.setRange(0, int(duration))
        self.progress.setValue(int(seconds))
        self.time_now.setText(format_duration(seconds) or "0:00")
        self.time_total.setText(format_duration(duration) or "0:00")

    def _on_progress_dragged(self, value):
        if self.progress.dragging:
            self.time_now.setText(format_duration(value) or "0:00")

    def _on_mode(self, key):
        self.engine.set_mode(key)
        QSettings("Vostighard", "Vostighard").setValue("mode", key)

    def _on_volume(self, value):
        self.volume_text.setText(str(value))
        self.engine.set_volume(value)
        QSettings("Vostighard", "Vostighard").setValue("volume", value)

    def _build_shortcuts(self):
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self._toggle_play)

        self.remote = RemoteControl(self)
        self.remote.jam_changed.connect(self._on_jam_changed)
        self.remote_server = RemoteServer(self.remote.handle, parent=self)
        if self.remote_server.listening:   # the only Vostighard open: nobody is using them
            jam_files.delete_except(self.jam_folder, [])
        self.mpris = Mpris() if Mpris is not None else None
        if self.mpris is None:
            print("Teclas de medios desactivadas: falta 'pip install dbus-next'")
            return
        e = self.engine
        self.mpris.toggle.connect(self._toggle_play)
        self.mpris.pause.connect(lambda: self.following.listen(False) if self.following else e.pause())
        self.mpris.play.connect(lambda: self.following.listen(True) if self.following else e.resume())
        self.mpris.next.connect(self._next)
        self.mpris.previous.connect(self._previous)
        e.track_changed.connect(self.mpris.update_track)
        e.paused.connect(self.mpris.update_paused)
        e.stopped.connect(self.mpris.stop)
        self.mpris.raise_window.connect(self._bring_to_front)

    def _bring_to_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
