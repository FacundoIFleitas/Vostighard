from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget)

from player.jam_client import JamError
from server import PORT, devices, publish
from ui.phones_dialog import NO_TAILSCALE, qr_pixmap, server_running

REFRESH_MS = 2000
TYPING_MS = 350
WIDTH = 420


def _help(text=""):
    label = QLabel(text)
    label.setObjectName("help")
    label.setWordWrap(True)
    return label


def _line(track):
    return f"{track['title']}   ·   {track['artist']}"


class JamDialog(QDialog):
    """Start a jam, invite with its link or QR, see who is in and end it; or enter a friend's.
    The jam itself lives in RemoteControl, and being in another one in the player bar
    (JamFollower): closing this window changes nothing."""

    def __init__(self, window):
        super().__init__(window)
        self.window_ = window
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
        title = QLabel("Entrar a la jam de un amigo")
        title.setObjectName("section")
        lay.addWidget(title)
        lay.addWidget(_help("Suena con la calidad de Vostighard, con tu volumen y Bit-perfect. Lo que estabas escuchando "
                            "queda en pausa y vuelve al salir."))
        self.friend_link = QLineEdit()
        self.friend_link.setPlaceholderText("Pegá el link que te pasaron")
        self.name = QLineEdit(QSettings("Vostighard", "Vostighard").value("jam_name", ""))
        self.name.setPlaceholderText("Tu nombre")
        self.name.setMaxLength(30)
        self.enter = QPushButton("Entrar")
        self.enter.setObjectName("primary")
        self.enter.clicked.connect(self._enter)
        for field in (self.friend_link, self.name):
            field.returnPressed.connect(self._enter)
        row = QHBoxLayout()
        row.addWidget(self.name, 1)
        row.addWidget(self.enter)
        self.entering = _help()
        lay.addWidget(self.friend_link)
        lay.addLayout(row)
        lay.addWidget(self.entering)

        self.visiting = QWidget()
        self.visiting.setFixedWidth(WIDTH)
        lay = QVBoxLayout(self.visiting)
        lay.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Estás en la jam de un amigo")
        lay.addWidget(title)
        self.visit_people = _help()
        self.visit_status = _help()
        lay.addWidget(self.visit_people)
        lay.addWidget(self.visit_status)
        self.controls = QWidget()
        row = QHBoxLayout(self.controls)
        row.setContentsMargins(0, 0, 0, 0)
        self.pause_all = QPushButton()
        self.pause_all.clicked.connect(self._pause_all)
        for text, action in (("Anterior", "previous"), (None, None), ("Siguiente", "next")):
            button = self.pause_all if action is None else QPushButton(text)
            if action is not None:
                button.clicked.connect(lambda _on=False, a=action: window._jam_control(a))
            row.addWidget(button, 1)
        lay.addWidget(self.controls)

        self.query = QLineEdit()
        self.query.setPlaceholderText("Buscar en la biblioteca de tu amigo")
        self.query.setClearButtonEnabled(True)
        self.typing = QTimer(self)
        self.typing.setSingleShot(True)
        self.typing.setInterval(TYPING_MS)
        self.typing.timeout.connect(self._search)
        self.query.textChanged.connect(lambda _text: self.typing.start())
        self.results = QListWidget()
        self.results.setFixedHeight(170)
        self.results.setSelectionMode(QListWidget.ExtendedSelection)
        self.results.itemDoubleClicked.connect(lambda _item: self._add())
        self.results.itemSelectionChanged.connect(self._update_visit_buttons)
        self.add = QPushButton("Agregar a la cola")
        self.add.clicked.connect(self._add)
        self.answer = _help()
        row = QHBoxLayout()
        row.addWidget(self.answer, 1)
        row.addWidget(self.add)
        self.lend_hint = _help()
        lay.addWidget(self.lend_hint)
        lay.addWidget(self.query)
        lay.addWidget(self.results)
        lay.addLayout(row)

        title = QLabel("A continuación")
        title.setObjectName("section")
        self.visit_queue = QListWidget()
        self.visit_queue.setFixedHeight(130)
        self.visit_queue.itemSelectionChanged.connect(self._update_visit_buttons)
        self.take_out = QPushButton("Sacar de la cola")
        self.take_out.setToolTip("Solo los temas que agregaste vos")
        self.take_out.clicked.connect(self._take_out)
        lay.addWidget(title)
        lay.addWidget(self.visit_queue)
        lay.addWidget(self.take_out, 0, Qt.AlignRight)
        self.listen = QPushButton()
        self.listen.clicked.connect(window._toggle_play)
        self.leave = QPushButton("Salir de la jam")
        self.leave.clicked.connect(lambda: self.window_.following and self.window_.following.leave())
        row = QHBoxLayout()
        row.addWidget(self.listen)
        row.addStretch(1)
        row.addWidget(self.leave)
        lay.addLayout(row)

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
        self.lending = QCheckBox("Los invitados pueden sumar temas de su biblioteca")
        self.lending.setToolTip("Los que entran desde Vostighard te mandan el archivo. Queda en una carpeta\n"
                                "temporal, fuera de tu biblioteca, y se borra al terminar la jam.")
        self.lending.toggled.connect(lambda on: self._set("lending", on))
        self.open = QCheckBox("Puede entrar gente nueva")
        self.open.toggled.connect(lambda on: self._set("open", on))
        self.end = QPushButton("Terminar la jam")
        self.end.clicked.connect(lambda: self.remote.cmd_jam(False))
        buttons = QHBoxLayout()
        buttons.addWidget(self.put_out)
        buttons.addStretch(1)
        buttons.addWidget(self.end)
        for item in (self.qr, row, self.warning, self.people_title, self.people, self.control, self.lending, self.open,
                     buttons):
            lay.addLayout(item) if isinstance(item, QHBoxLayout) else lay.addWidget(item)

        lay = QVBoxLayout(self)
        lay.setSizeConstraint(QVBoxLayout.SetFixedSize)   # shrinks with the part being shown
        lay.addWidget(self.intro)
        lay.addWidget(self.running)
        lay.addWidget(self.visiting)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.timer = QTimer(self)   # who is here changes by itself
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self._refresh_people)
        self.remote.jam_changed.connect(self._refresh)
        self._update_visit_buttons()
        self._refresh()

    def _start(self):
        if not server_running():
            self.problem.setText("El servidor no está andando: miralo en Configuración → Celulares.")
            return
        self.problem.setText("")
        self.remote.cmd_jam(True)

    def _enter(self):
        link, name = self.friend_link.text().strip(), self.name.text().strip()
        if self.window_.following is not None or not link:
            return
        if not name:
            self.entering.setText("Poné tu nombre")
            return
        try:
            follower = self.window_._follow_jam(link, name)
        except JamError as e:
            self.entering.setText(str(e))
            return
        QSettings("Vostighard", "Vostighard").setValue("jam_name", name)
        self.entering.setText("Entrando…")
        self.enter.setEnabled(False)
        follower.joined.connect(lambda _name: self._refresh())
        follower.news.connect(self._show_visit)
        follower.drift.connect(self._show_drift)
        follower.notice.connect(self._show_notice)
        follower.paused.connect(lambda _paused: self._refresh_listen())
        follower.ended.connect(self._left)
        follower.sending.connect(lambda title, done: self.answer.setText(f"Mandando «{title}»: {done} %"))
        follower.sent.connect(lambda title: self.answer.setText(f"«{title}» ya está en la cola"))
        follower.not_sent.connect(self.answer.setText)

    def _left(self, why):
        self.entering.setText(why)
        self.enter.setEnabled(True)
        self.typing.stop()
        for part in (self.query, self.results, self.visit_queue, self.answer):
            part.clear()
        self.shown_queue = None
        if not why:
            self.friend_link.clear()
        self._refresh()

    def _show_visit(self, news):
        self.visit_people.setText("Están: " + ", ".join(f"{p} (vos)" if p == news["me"] else p for p in news["people"]))
        self.lend_hint.setText("También podés sumar temas tuyos: en tu biblioteca, clic derecho → Agregar a la cola."
                               if news["lending"] else "")
        self.lend_hint.setVisible(news["lending"])
        self.controls.setVisible(news["control"] and news["track"] is not None)
        self.pause_all.setText("Seguir" if news["paused"] else "Pausar para todos")
        shown = (news["next"] and news["next"]["id"], [(q["track"]["id"], q["by"], q["mine"]) for q in news["queue"]])
        if shown == self.shown_queue:
            return   # keep the selection while nothing changes
        self.shown_queue = shown
        self.visit_queue.clear()
        rows = [(q["track"], q["by"], q["mine"]) for q in news["queue"]]
        if news["next"] is not None and (not rows or rows[0][0]["id"] != news["next"]["id"]):
            rows.insert(0, (news["next"], None, None))
        for track, by, mine in rows:
            item = QListWidgetItem(_line(track) + (f"   ·   {by}" if by else ""))
            item.setData(Qt.UserRole, mine)
            self.visit_queue.addItem(item)
        self._update_visit_buttons()

    shown_queue = None

    def _pause_all(self):
        follower = self.window_.following
        if follower is not None and follower.latest is not None:
            self.window_._jam_control("resume" if follower.latest["paused"] else "pause")

    def _search(self):
        text, follower = self.query.text().strip(), self.window_.following
        if follower is None:
            return
        if len(text) < 2:
            self.results.clear()
            self.answer.clear()
            return

        def found(tracks):
            if self.query.text().strip() != text:
                return   # went on typing
            self.results.clear()
            self.answer.setText("" if tracks else "No hay temas con ese nombre")
            for track in tracks:
                item = QListWidgetItem(_line(track))
                item.setToolTip(f"{track['title']} — {track['artist']} ({track['album']})")
                item.setData(Qt.UserRole, track["id"])
                item.setData(Qt.UserRole + 1, track["title"])
                self.results.addItem(item)
            self._update_visit_buttons()
        follower.search(text, found, self.answer.setText)

    def _add(self):
        follower = self.window_.following
        for item in self.results.selectedItems() if follower is not None else []:
            title = item.data(Qt.UserRole + 1)
            follower.add(item.data(Qt.UserRole), lambda _ok, t=title: self.answer.setText(f"Agregaste «{t}»"),
                         self.answer.setText)

    def _take_out(self):
        item, follower = self.visit_queue.currentItem(), self.window_.following
        if follower is not None and item is not None and item.data(Qt.UserRole) is not None:
            follower.take_out(item.data(Qt.UserRole), lambda _ok: self.answer.setText("Lo sacaste de la cola"),
                              self.answer.setText)

    def _update_visit_buttons(self):
        self.add.setEnabled(bool(self.results.selectedItems()))
        chosen = self.visit_queue.selectedItems()
        self.take_out.setEnabled(bool(chosen) and chosen[0].data(Qt.UserRole) is not None)

    def _show_drift(self, drift):
        if drift is None:
            text = "Acomodándose con la otra PC…"
        else:
            text = f"Diferencia con la otra PC: {round(drift * 1000)} ms"
        self.visit_status.setText(text)

    def _show_notice(self, text):
        if text:
            self.visit_status.setText(text)

    def _refresh_listen(self):
        f = self.window_.following
        if f is not None:
            self.listen.setText("Dejar de escuchar acá" if f.listening else "Escuchar acá")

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
        visiting = self.window_.following is not None and bool(self.window_.following.callbacks)
        self.visiting.setVisible(visiting)
        self.intro.setVisible(room is None and not visiting)
        self._refresh_listen()
        self.running.setVisible(room is not None)
        if room is None:
            self.link.clear()
            return
        if not self.link.text().endswith(room.key):
            self._show_link(room.key)
        self.control.setChecked(room.control)
        self.lending.setChecked(room.lending)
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
