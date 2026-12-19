from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget)

from server import PORT, devices, publish
from ui.phones_dialog import NO_TAILSCALE, qr_pixmap, server_running

REFRESH_MS = 2000
WIDTH = 420


def _help(text=""):
    label = QLabel(text)
    label.setObjectName("help")
    label.setWordWrap(True)
    return label


class JamDialog(QDialog):
    """Start a jam, invite with its link or QR, see who is in and end it. The jam itself lives in
    RemoteControl: closing this window changes nothing."""

    def __init__(self, window):
        super().__init__(window)
        self.remote = window.remote
        self.setWindowTitle("Jam")

        self.intro = QWidget()
        self.intro.setFixedWidth(WIDTH)
        lay = QVBoxLayout(self.intro)
        lay.setContentsMargins(0, 0, 0, 0)
        what = QLabel("Escuchá con amigos lo que suena en esta PC, todos en el mismo segundo.")
        what.setWordWrap(True)
        lay.addWidget(what)
        lay.addWidget(_help("Entran con un link desde el navegador, sin instalar nada, y pueden buscar en tu biblioteca "
                            "y agregar temas a la cola. El link deja de servir cuando terminás la jam o cerrás "
                            "Vostighard."))
        self.start = QPushButton("Empezar una jam")
        self.start.setObjectName("primary")
        self.start.clicked.connect(self._start)
        self.problem = _help()
        lay.addWidget(self.problem)
        lay.addWidget(self.start, 0, Qt.AlignLeft)

        self.running = QWidget()
        self.running.setFixedWidth(WIDTH)
        lay = QVBoxLayout(self.running)
        lay.setContentsMargins(0, 0, 0, 0)
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignCenter)
        self.link = QLineEdit()
        self.link.setReadOnly(True)
        self.copy = QPushButton("Copiar link")
        self.copy.setObjectName("primary")
        self.copy.clicked.connect(self._copy)
        row = QHBoxLayout()
        row.addWidget(self.link, 1)
        row.addWidget(self.copy)
        self.warning = _help()
        self.people_title = QLabel()
        self.people_title.setObjectName("section")
        self.people = QListWidget()
        self.people.setFixedHeight(130)
        self.people.itemSelectionChanged.connect(self._update_put_out)
        self.put_out = QPushButton("Sacar de la jam")
        self.put_out.setToolTip("También saca de la cola los temas que agregó")
        self.put_out.clicked.connect(self._put_out)
        self.control = QCheckBox("Los invitados pueden pausar y cambiar de tema")
        self.control.toggled.connect(lambda on: self._set("control", on))
        self.open = QCheckBox("Puede entrar gente nueva")
        self.open.toggled.connect(lambda on: self._set("open", on))
        self.end = QPushButton("Terminar la jam")
        self.end.clicked.connect(lambda: self.remote.cmd_jam(False))
        buttons = QHBoxLayout()
        buttons.addWidget(self.put_out)
        buttons.addStretch(1)
        buttons.addWidget(self.end)
        for item in (self.qr, row, self.warning, self.people_title, self.people, self.control, self.open, buttons):
            lay.addLayout(item) if isinstance(item, QHBoxLayout) else lay.addWidget(item)

        lay = QVBoxLayout(self)
        lay.setSizeConstraint(QVBoxLayout.SetFixedSize)   # shrinks with the part being shown
        lay.addWidget(self.intro)
        lay.addWidget(self.running)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.timer = QTimer(self)   # who is here changes by itself
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self._refresh_people)
        self.remote.jam_changed.connect(self._refresh)
        self._refresh()

    def _start(self):
        if not server_running():
            self.problem.setText("El servidor no está andando: miralo en Configuración → Celulares.")
            return
        self.problem.setText("")
        self.remote.cmd_jam(True)

    def _set(self, name, on):
        if self.remote.jam is not None:
            setattr(self.remote.jam, name, on)

    def _copy(self):
        QGuiApplication.clipboard().setText(self.link.text())
        self.copy.setText("Copiado")
        QTimer.singleShot(1500, self, lambda: self.copy.setText("Copiar link"))

    def _put_out(self):
        item = self.people.currentItem()
        if item is not None and self.remote.jam is not None:
            self.remote.put_out_of_jam(item.data(Qt.UserRole))

    def _refresh(self):
        room = self.remote.jam
        self.intro.setVisible(room is None)
        self.running.setVisible(room is not None)
        if room is None:
            self.link.clear()
            return
        if not self.link.text().endswith(room.key):
            self._show_link(room.key)
        self.control.setChecked(room.control)
        self.open.setChecked(room.open)
        self._refresh_people()

    def _show_link(self, key):
        url, connection = devices.tailscale_url(), publish.status()
        self.link.setText(f"{url or f'http://127.0.0.1:{PORT}'}/jam/{key}")
        self.link.setCursorPosition(0)
        pixmap = qr_pixmap(self.link.text()) if url else None
        self.qr.setVisible(pixmap is not None)
        if pixmap is not None:
            self.qr.setPixmap(pixmap.scaledToWidth(min(pixmap.width(), 260), Qt.FastTransformation))
        if url is None:
            text = f"Este link solo funciona en esta PC. {NO_TAILSCALE}"
        elif connection == publish.EASY:
            text = "Cualquiera que tenga el link puede entrar: pasáselo solo a quien quieras invitar."
        elif connection == publish.PRIVATE:
            text = ("Con la conexión Privada, el link solo abre en dispositivos con Tailscale en tu red. Para invitar a "
                    "cualquiera, elegí Fácil en Configuración → Celulares.")
        else:
            text = "Tailscale no está publicando el servidor: elegí una conexión en Configuración → Celulares."
        self.warning.setText(text)

    def _refresh_people(self):
        room = self.remote.jam
        if room is None:
            return
        chosen = self.people.currentItem()
        chosen = chosen.data(Qt.UserRole) if chosen is not None and chosen.isSelected() else None
        here = [p for p in room.people if room.is_here(p)]
        self.people_title.setText(f"En la jam ({len(here)})" if here else "Todavía no entró nadie")
        self.people.blockSignals(True)
        self.people.clear()
        for p in sorted(room.people, key=lambda p: p not in here):
            item = QListWidgetItem(p.name if p in here else f"{p.name}   ·   se fue")
            item.setData(Qt.UserRole, p.id)
            if p not in here:
                item.setForeground(Qt.gray)
            self.people.addItem(item)
            if p.id == chosen:
                self.people.setCurrentItem(item)
        self.people.blockSignals(False)
        self.people.setVisible(bool(room.people))
        self.put_out.setVisible(bool(room.people))
        self._update_put_out()

    def _update_put_out(self):
        self.put_out.setEnabled(bool(self.people.selectedItems()))

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()
