import html

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QDockWidget, QLabel, QListWidgetItem, QMenu, QVBoxLayout, QWidget

from core.jam_files import is_lent
from ui.style import LINK, MUTED, ORANGE, TEXT
from ui.widgets import QueueList, flash_button, float_badge

QUEUE_ROW_HEIGHT = 48
HEADER_ROW_HEIGHT = 30


class QueuePanelMixin:
    """Side panel with history, current track and what comes next."""

    def _build_queue_panel(self):
        self.queue_rows = []
        self.queue_states = []
        self.dock = QDockWidget("Cola", self)
        self.dock.setFeatures(QDockWidget.DockWidgetClosable)

        self.queue_list = QueueList()
        self.queue_list.moved.connect(self._queue_moved)
        self.queue_list.setObjectName("queue")
        self.queue_list.itemDoubleClicked.connect(self._queue_jump)
        self.queue_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.queue_list.customContextMenuRequested.connect(self._queue_menu)

        self.dock.setWidget(self.queue_list)
        self.dock.setMinimumWidth(320)
        self.addDockWidget(Qt.RightDockWidgetArea, self.dock)
        self.dock.hide()

        self.btn_queue.toggled.connect(self.dock.setVisible)
        self.dock.visibilityChanged.connect(self.btn_queue.setChecked)
        self.dock.visibilityChanged.connect(lambda visible: self._refresh_queue() if visible else None)
        self.engine.track_changed.connect(lambda _t: self._refresh_queue())
        self.mode_combo.currentIndexChanged.connect(lambda _i: self._refresh_queue())
        self.engine.queue_changed.connect(self._refresh_queue)
        self.engine.queued.connect(self._queue_pulse)

    def _refresh_queue(self):
        rows = self.engine.queue_view()
        if self.following is not None:
            rows = [("La cola de la jam está en la ventana Jam", "header")]
        self.queue_rows = [t for t, _s in rows]
        self.queue_states = [s for _t, s in rows]
        self.queue_list.clear()
        current_row = -1
        for i, (t, state) in enumerate(rows):
            it = QListWidgetItem()
            if state == "header":
                it.setFlags(Qt.NoItemFlags)
                label = QLabel(html.escape(t))
                label.setStyleSheet(f"color: {MUTED}; font-size: 11px; font-weight: bold; "
                                    "padding: 8px 8px 0 8px;")
                label.setAttribute(Qt.WA_TransparentForMouseEvents)
                it.setSizeHint(QSize(0, HEADER_ROW_HEIGHT))
                self.queue_list.addItem(it)
                self.queue_list.setItemWidget(it, label)
                continue
            it.setToolTip(f"{t['title']} — {t['artist']} ({t['album']})"
                          + ("\nArrastrá para cambiar el orden" if state == "queued" else ""))
            it.setSizeHint(QSize(0, QUEUE_ROW_HEIGHT))
            self.queue_list.addItem(it)
            self.queue_list.setItemWidget(it, self._queue_row_widget(t, state))
            if state == "current":
                current_row = i
        queued = [i for i, s in enumerate(self.queue_states) if s == "queued"]
        self.queue_list.movable_rows = range(queued[0], queued[-1] + 1) if queued else range(0)
        if current_row >= 0:
            self.queue_list.scrollToItem(self.queue_list.item(current_row))

    def _queue_row_widget(self, t, state):
        title_color = ORANGE if state == "current" else MUTED if state == "past" else TEXT
        adder = self.remote.jam_adder(t) if state in ("queued", "current") else None
        w = QWidget()
        w.setContextMenuPolicy(Qt.NoContextMenu)  # let the right click reach the list
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(2)

        title = QLabel(html.escape(t["title"]))
        title.setStyleSheet(f"color: {title_color}; font-size: 13px; font-weight: bold;")
        title.setMinimumWidth(1)  # long titles must not widen the panel
        title.setContextMenuPolicy(Qt.NoContextMenu)
        title.setAttribute(Qt.WA_TransparentForMouseEvents)

        sub = QLabel(
            f'<a href="a:{t["artist_id"]}" style="color:{LINK}; text-decoration:none">'
            f'{html.escape(t["artist"])}</a>'
            f' <span style="color:#6E6A62">·</span> '
            f'<a href="d:{t["album_id"]}" style="color:{MUTED}; text-decoration:none">'
            f'{html.escape(t["album"])}</a>'
            + (f' <span style="color:#6E6A62">·</span> <span style="color:{ORANGE}">{html.escape(adder)}</span>'
               if adder else ""))
        sub.setStyleSheet("font-size: 11px;")
        sub.setTextFormat(Qt.RichText)
        sub.setMinimumWidth(1)
        sub.setContextMenuPolicy(Qt.NoContextMenu)
        sub.linkActivated.connect(self._queue_link)

        lay.addWidget(title)
        lay.addWidget(sub)
        return w

    def _queue_moved(self, source_row, target_row):
        first = self.queue_list.movable_rows.start
        self.engine.move_queued(source_row - first, target_row - first)

    def _queue_link(self, link):
        kind, _, num = link.partition(":")
        if int(num) < 0:   # lent by a jam guest: not in the library
            return
        if kind == "a":
            self._go_to_artist(int(num))
        elif kind == "d":
            self._go_to_album(int(num))

    def _queue_entry(self, item):
        row = self.queue_list.row(item)
        if not 0 <= row < len(self.queue_rows) or self.queue_states[row] == "header":
            return None, None
        return self.queue_rows[row], self.queue_states[row]

    def _queue_jump(self, item):
        t, state = self._queue_entry(item)
        if t is not None:
            self.engine.jump_to(t, from_queue=(state == "queued"))

    def _queue_menu(self, pos):
        item = self.queue_list.itemAt(pos)
        if item is None:
            return
        t, state = self._queue_entry(item)
        if t is None:
            return
        menu = QMenu(self)
        a_play = menu.addAction("▶ Reproducir este tema")
        a_next = menu.addAction("⏭ Reproducir a continuación")
        a_queue = menu.addAction("＋ Agregar a la cola")
        a_remove = menu.addAction("Quitar de la cola") if state == "queued" else None
        menu.addSeparator()
        a_artist = menu.addAction("Ir al artista")
        a_album = menu.addAction("Ir al álbum")
        for action in (a_artist, a_album):
            action.setVisible(not is_lent(t))
        chosen = menu.exec(self.queue_list.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is a_play:
            self.engine.jump_to(t, from_queue=(state == "queued"))
        elif chosen is a_next:
            self.engine.play_next([t])
        elif chosen is a_queue:
            self.engine.enqueue([t])
        elif chosen is a_remove:
            self.engine.dequeue(t)
        elif chosen is a_artist:
            self._go_to_artist(t["artist_id"])
        elif chosen is a_album:
            self._go_to_album(t["album_id"])

    def _queue_pulse(self, count):
        flash_button(self.btn_queue)
        float_badge(self.btn_queue, f"+{count}")
