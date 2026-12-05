from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.covers import album_cover
from player.engine import Engine
from ui.style import format_duration
from ui.widgets import SeekSlider

try:
    from player.mpris import Mpris
except ImportError:
    Mpris = None

NOW_PLAYING_COVER = 60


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
        self.np_sub.setMinimumWidth(1)
        texts = QVBoxLayout()
        texts.addStretch()
        texts.addWidget(self.np_title)
        texts.addWidget(self.np_sub)
        texts.addStretch()
        left = QWidget()
        left.setFixedWidth(330)
        left_lay = QHBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.addWidget(self.np_cover)
        left_lay.addLayout(texts)
        lay.addWidget(left)

        self.btn_prev = QPushButton("◀◀")
        self.btn_prev.setObjectName("ctl")
        self.btn_play = QPushButton("▶")
        self.btn_play.setObjectName("play")
        self.btn_next = QPushButton("▶▶")
        self.btn_next.setObjectName("ctl")
        controls = QHBoxLayout()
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
        self.volume = SeekSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(110)
        self.volume_text = QLabel()
        self.volume_text.setObjectName("time")
        self.volume_text.setFixedWidth(30)
        volume_row = QHBoxLayout()
        volume_row.addWidget(QLabel("Vol"))
        volume_row.addWidget(self.volume)
        volume_row.addWidget(self.volume_text)
        self.btn_queue = QPushButton("☰ Cola")
        self.btn_queue.setObjectName("ctl")
        self.btn_queue.setCheckable(True)
        self.btn_queue.setFocusPolicy(Qt.NoFocus)
        mode_row = QHBoxLayout()
        mode_row.addWidget(self.mode_combo, 1)
        mode_row.addWidget(self.btn_queue)
        right = QVBoxLayout()
        right.addLayout(mode_row)
        right.addLayout(volume_row)
        lay.addLayout(right)

        e = self.engine
        self.btn_prev.clicked.connect(lambda: e.previous())
        self.btn_play.clicked.connect(lambda: e.toggle_pause())
        self.btn_next.clicked.connect(lambda: e.next())
        self.mode_combo.currentIndexChanged.connect(lambda _i: e.set_mode(self.mode_combo.currentData()))
        self.progress.released_at.connect(e.seek)
        self.progress.valueChanged.connect(self._on_progress_dragged)
        e.track_changed.connect(self._on_track_changed)
        e.position.connect(self._on_position)
        e.paused.connect(lambda p: self.btn_play.setText("▶" if p else "❚❚"))
        e.stopped.connect(self._on_stopped)
        e.error.connect(self.np_sub.setText)

        start_volume = int(settings.value("volume", settings.value("volumen", 100)))
        self.volume.setValue(start_volume)
        self.volume_text.setText(str(start_volume))
        e.set_volume(start_volume)
        self.volume.valueChanged.connect(self._on_volume)
        for w in (self.btn_prev, self.btn_play, self.btn_next, self.mode_combo):
            w.setFocusPolicy(Qt.NoFocus)
        return bar

    def _on_track_changed(self, t):
        self.np_title.setText(t["title"])
        self.np_title.setToolTip(t["title"])
        self.np_sub.setText(f"{t['artist']} — {t['album']}")
        self.btn_play.setText("❚❚")
        self.time_now.setText("0:00")
        self.time_total.setText(format_duration(t["duration"]) or "0:00")
        if not self.progress.dragging:
            self.progress.setRange(0, int(t["duration"] or 0))
            self.progress.setValue(0)
        album_id = t["album_id"]
        self.np_cover_album = album_id
        self.np_cover.setPixmap(self.np_empty)
        self.covers.request(
            f"album:{album_id}",
            lambda: album_cover(t["album_path"]),
            lambda pm, album_id=album_id: self._set_np_cover(album_id, pm),
        )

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
        self.np_cover.setPixmap(self.np_empty)
        self.btn_play.setText("▶")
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

    def _on_volume(self, value):
        self.volume_text.setText(str(value))
        self.engine.set_volume(value)
        QSettings("Vostighard", "Vostighard").setValue("volume", value)

    def _build_shortcuts(self):
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=lambda: self.engine.toggle_pause())

        self.mpris = Mpris() if Mpris is not None else None
        if self.mpris is None:
            print("Teclas de medios desactivadas: falta 'pip install dbus-next'")
            return
        e = self.engine
        self.mpris.toggle.connect(e.toggle_pause)
        self.mpris.pause.connect(e.pause)
        self.mpris.play.connect(e.resume)
        self.mpris.next.connect(lambda: e.next())
        self.mpris.previous.connect(lambda: e.previous())
        e.track_changed.connect(self.mpris.update_track)
        e.paused.connect(self.mpris.update_paused)
        e.stopped.connect(self.mpris.stop)
        self.mpris.raise_window.connect(self._bring_to_front)

    def _bring_to_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
