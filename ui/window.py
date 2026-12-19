import signal
import socket
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QEvent, QEventLoop, QPoint, QRect, QSettings, QSize, QSocketNotifier,
                            QStandardPaths, Qt, QTimer, QVariantAnimation)
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPixmap, QPolygon, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication,
                               QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QComboBox, QPushButton, QSplitter, QStackedWidget,
                               QTableWidgetItem, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from core import collection as col
from core import folders as fo
from core import jam_files
from core import library_order
from core import stats
from core.backup import BACKUP_DIR, backup_file, write_export
from core.database import connect, database_path
from core.importer import guess_root
from core.search import search
from ui.cover_loader import COVER_CACHE, CoverLoader, resolve_album, resolve_artist
from ui.icons import icon
from player.analyzer import LoudnessAnalyzer
from ui.library_sync import LibrarySync
from ui.history import History
from ui.player_bar import PlayerBarMixin
from ui.queue_panel import QueuePanelMixin
from ui.settings_dialog import SettingsDialog
from ui.style import BACKGROUND, COVER_SIZE, EXCLUDED, GRID_COVER, GRID_COVER_MIN, GRID_COVER_STEP, HEADER_COVER, LINK, MUTED, ORANGE, STYLESHEET, TEXT, format_duration
from ui.widgets import (FOLDER_ROLE, DragGhost, DragGrid, DragTable, DragTree, LetterBar, PageHeader, PanelList, SmoothWheel, Toast,
                        fade_in, fit_cover, link)

ASK_DELAY_MS = 350
TREE_FADE_MS = 600
ORDERS = [(library_order.BY_NAME, "Por nombre"), (library_order.RECENT, "Agregados hace poco"),
          (library_order.MOST_PLAYED, "Más escuchados")]
LEAVE_SECONDS = 20   # a removed or excluded row stays grey this long, then disappears
APP_ICON = Path(__file__).resolve().parent.parent / "assets" / "vostighard.svg"

LIBRARY = 0   # panel row id of "Biblioteca"
MOST_PLAYED = -1
MOST_PLAYED_LIMIT = 100
PLAYS_COLUMN = 5
PAGE_ARTISTS, PAGE_ALBUMS, PAGE_TRACKS, PAGE_COLLECTION, PAGE_SEARCH, PAGE_FOLDER = range(6)
NEW_FOLDER_NAME = "Nueva carpeta"
SEARCH_DELAY_MS = 250
EXCLUDED_ROLE = Qt.UserRole + 1
GHOST_ROLE = Qt.UserRole + 2   # (kind, id) of the removed top-level item a ghost row belongs to


def album_label(title, year):
    return f"{year} · {title}" if year else title


def plural(n, one, many):
    return f"{n} {one if n == 1 else many}"


def summary(*parts):
    """Subtitle pieces joined with dots; pieces are already HTML."""
    return "  ·  ".join(part for part in parts if part)


def tracks_summary(tracks):
    return summary(plural(len(tracks), "tema", "temas"),
                   format_duration(sum(t["duration"] or 0 for t in tracks)))


def _selecting():
    """Ctrl/Shift click selects several items instead of following a link."""
    return bool(QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier))


def play_icon(size=12):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(ORANGE))
    p.drawPolygon(QPolygon([QPoint(1, 0), QPoint(size - 1, size // 2), QPoint(1, size)]))
    p.end()
    return QIcon(pm)


class Window(PlayerBarMixin, QueuePanelMixin, QMainWindow):
    def __init__(self, db_path=None, backup_dir=BACKUP_DIR, music_root=None, cover_cache=COVER_CACHE):
        super().__init__()
        db_path = db_path or database_path()
        self.db_path, self.backup_dir = db_path, backup_dir
        self.sync = None
        self.analyzer = None
        backup_file(db_path, backup_dir)   # before connect() migrates anything
        self.con = connect(db_path)
        self.music_root = (music_root or QSettings("Vostighard", "Vostighard").value("music_root")
                           or guess_root(self.con)
                           or QStandardPaths.writableLocation(QStandardPaths.MusicLocation))
        self.covers = CoverLoader(cover_cache)
        self.jam_folder = Path(cover_cache).parent / jam_files.FOLDER.name
        self.current_collection = None
        self.back_action = None
        self.table_rows = []
        self.tree_track_items = {}
        self.highlighted_items = []
        self.play_icon = play_icon()
        self._placeholders = {}
        self.header_artist_id = None
        self.header_album_id = None

        empty = QPixmap(COVER_SIZE, COVER_SIZE)
        empty.fill(QColor("#26262D"))
        self.empty_icon = QIcon(empty)

        self.panel = PanelList({LIBRARY, MOST_PLAYED})
        self.panel.items_dropped.connect(self._on_items_dropped)
        self.panel.setObjectName("panel")
        self.panel.itemDoubleClicked.connect(lambda it: self._play_collection(it.data(Qt.UserRole)))
        self.panel.currentItemChanged.connect(self._on_panel_changed)
        self.panel.setContextMenuPolicy(Qt.CustomContextMenu)
        self.panel.customContextMenuRequested.connect(self._collection_menu)
        btn_new = QPushButton("Nueva colección")
        btn_new.setObjectName("secondary")
        btn_new.setIcon(icon("plus", MUTED, 14))
        btn_new.setFocusPolicy(Qt.NoFocus)
        btn_new.clicked.connect(self._new_collection)
        self.search_box = QLineEdit()
        self.search_box.setObjectName("search")
        self.search_box.setPlaceholderText("Buscar  (Ctrl+F)")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.addAction(icon("search", MUTED, 16), QLineEdit.LeadingPosition)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(SEARCH_DELAY_MS)
        self.search_timer.timeout.connect(self._run_search)
        self.search_box.textChanged.connect(lambda _t: self.search_timer.start())
        self.search_box.returnPressed.connect(self._run_search)
        QShortcut(QKeySequence.Find, self, activated=self._focus_search)
        QShortcut(QKeySequence(Qt.Key_Escape), self.search_box, activated=self._clear_search)
        search_row = QWidget()
        search_row.setObjectName("panel_footer")
        search_lay = QVBoxLayout(search_row)
        search_lay.setContentsMargins(10, 10, 10, 6)
        search_lay.addWidget(self.search_box)

        left = QWidget()
        left.setMinimumWidth(190)
        left.setMaximumWidth(280)
        lay = QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(search_row)
        lay.addWidget(self.panel)
        new_row = QWidget()
        new_row.setObjectName("panel_footer")
        new_lay = QVBoxLayout(new_row)
        new_lay.setContentsMargins(10, 8, 10, 10)
        new_lay.setSpacing(6)
        self.sync_status = QLabel()
        self.sync_status.setObjectName("sync_status")
        self.sync_status.setWordWrap(True)
        self.sync_status.hide()
        self.btn_sync = QPushButton("Actualizar biblioteca")
        self.btn_sync.setObjectName("secondary")
        self.btn_sync.setIcon(icon("refresh", MUTED, 14))
        self.btn_sync.setFocusPolicy(Qt.NoFocus)
        self.btn_sync.clicked.connect(self._sync_library)
        btn_settings = QPushButton()
        btn_settings.setObjectName("secondary")
        btn_settings.setIcon(icon("settings", MUTED, 16))
        btn_settings.setToolTip("Configuración  (Ctrl+,)")
        btn_settings.setFocusPolicy(Qt.NoFocus)
        btn_settings.clicked.connect(self._open_settings)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self._open_settings)
        sync_row = QHBoxLayout()
        sync_row.setSpacing(6)
        sync_row.addWidget(self.btn_sync, 1)
        sync_row.addWidget(btn_settings)
        new_lay.addWidget(self.sync_status)
        new_lay.addWidget(btn_new)
        new_lay.addLayout(sync_row)
        lay.addWidget(new_row)

        settings = QSettings("Vostighard", "Vostighard")
        self.grid_cover = min(COVER_SIZE, max(GRID_COVER_MIN, int(settings.value("grid_cover", GRID_COVER))))
        self.library_order = settings.value("library_order", library_order.BY_NAME)
        if self.library_order not in dict(ORDERS):
            self.library_order = library_order.BY_NAME
        self.artist_grid = self._grid("artist")
        self.artist_grid.itemDoubleClicked.connect(self._artist_grid_activated)
        self.artist_grid.customContextMenuRequested.connect(
            lambda pos: self._grid_menu(self.artist_grid, pos, "artist"))
        self.artist_grid.expand = lambda it: (
            [("artist", a["id"]) for a in fo.members(self.con, it.data(Qt.UserRole))]
            if it.data(FOLDER_ROLE) else None)
        self.artist_grid.accept_drops_on_items(
            lambda target, sources: any(not s.data(FOLDER_ROLE) for s in sources))
        self.artist_grid.dropped_on.connect(self._dropped_on_artist)
        self.library_header = PageHeader()
        self.library_order_box = self._order_box(self.library_header)
        self.artist_letters = LetterBar(self.artist_grid)
        page_artists = self._page(self.library_header, self._with_letters(self.artist_grid, self.artist_letters))

        self.header_folder_id = None
        self.folder_header = PageHeader(0, "← Biblioteca")
        self.folder_header.back.clicked.connect(self._show_library)
        self.folder_header.add_action("Reproducir", "play", primary=True).clicked.connect(
            lambda: self._play_item("folder", self.header_folder_id))
        self.folder_header.add_action("Cola", "queue").clicked.connect(
            lambda: self._enqueue("folder", self.header_folder_id, False))
        self.folder_grid = self._grid("artist")
        self.folder_grid.itemDoubleClicked.connect(lambda it: self._go_to_artist(it.data(Qt.UserRole)))
        self.folder_grid.customContextMenuRequested.connect(
            lambda pos: self._grid_menu(self.folder_grid, pos, "artist"))
        self.folder_order_box = self._order_box(self.folder_header)
        self.folder_letters = LetterBar(self.folder_grid)
        page_folder = self._page(self.folder_header, self._with_letters(self.folder_grid, self.folder_letters))

        self.artist_header = PageHeader(HEADER_COVER, "← Biblioteca")
        self.artist_header.back.clicked.connect(self._artist_back)
        self.artist_header.add_action("Reproducir", "play", primary=True).clicked.connect(
            lambda: self._play_item("artist", self.header_artist_id))
        self.artist_header.add_action("Cola", "queue").clicked.connect(
            lambda: self._enqueue("artist", self.header_artist_id, False))
        self.album_grid = self._grid("album")
        self.album_grid.itemDoubleClicked.connect(lambda it: self._show_album(it.data(Qt.UserRole)))
        self.album_grid.customContextMenuRequested.connect(
            lambda pos: self._grid_menu(self.album_grid, pos, "album"))
        page_albums = self._page(self.artist_header, self.album_grid)

        self.album_header = PageHeader(HEADER_COVER, "← Álbumes")
        self.album_header.back.clicked.connect(lambda: self.back_action and self.back_action())
        self.album_header.link_activated.connect(lambda _href: self._go_to_artist(self.header_artist_id))
        self.album_header.add_action("Reproducir", "play", primary=True).clicked.connect(
            lambda: self.table_rows and self.engine.play(self.table_rows[0], self.table_rows))
        self.album_header.add_action("Cola", "queue").clicked.connect(
            lambda: self.engine.enqueue(self.table_rows))
        self.table = DragTable(0, 6, lambda row: self.table_rows[row]["id"])
        self.table.setHorizontalHeaderLabels(["#", "Título", "Artista", "Álbum", "Duración", "Escuchas"])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setDefaultSectionSize(30)
        # Deferred so the click finishes before the view changes under the mouse.
        self.table.cellClicked.connect(lambda r, c: QTimer.singleShot(0, lambda: self._table_clicked(r, c)))
        self.table.cellDoubleClicked.connect(self._table_double_clicked)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setHighlightSections(False)
        for column, mode in enumerate((QHeaderView.ResizeToContents, QHeaderView.Stretch,
                                       QHeaderView.Stretch, QHeaderView.Stretch,
                                       QHeaderView.ResizeToContents, QHeaderView.ResizeToContents)):
            header.setSectionResizeMode(column, mode)
        page_tracks = self._page(self.album_header, self.table)

        self.collection_header = PageHeader()
        self.collection_header.add_action("Reproducir", "play", primary=True).clicked.connect(
            lambda: self._play_collection(self.current_collection))
        self.collection_header.add_action("Cola", "queue").clicked.connect(
            lambda: self._enqueue("collection", self.current_collection, False))
        self.btn_excluded = self.collection_header.add_action("Ver excluidos", "collection")
        self.btn_excluded.setCheckable(True)
        self.btn_excluded.toggled.connect(self._toggle_excluded)
        self.tree = DragTree()
        self.tree_fade = None
        self.leaving = {}   # (collection id, kind, item id) -> (monotonic deadline, "removed" or "excluded")
        self.leave_timer = QTimer(self)
        self.leave_timer.setInterval(1000)
        self.leave_timer.timeout.connect(self._leave_tick)
        self.tree.setHeaderLabels(["Título", "Artista", "Álbum", "Duración"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.itemClicked.connect(lambda it, c: QTimer.singleShot(0, lambda: self._tree_clicked(it, c)))
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.itemDoubleClicked.connect(self._tree_double_clicked)
        tree_header = self.tree.header()
        tree_header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        tree_header.setStretchLastSection(False)
        tree_header.setMinimumSectionSize(60)
        for column, mode in enumerate((QHeaderView.Stretch, QHeaderView.Interactive,
                                       QHeaderView.Interactive, QHeaderView.ResizeToContents)):
            tree_header.setSectionResizeMode(column, mode)
        tree_header.resizeSection(1, 200)
        tree_header.resizeSection(2, 240)
        page_collection = self._page(self.collection_header, self.tree)

        self.search_header = PageHeader()
        self.results = DragTree()
        self.results.setHeaderLabels(["Título", "Artista", "Álbum", "Duración"])
        self.results.setUniformRowHeights(True)
        self.results.setRootIsDecorated(False)
        self.results.setContextMenuPolicy(Qt.CustomContextMenu)
        self.results.customContextMenuRequested.connect(self._results_menu)
        self.results.itemClicked.connect(lambda it, c: QTimer.singleShot(0, lambda: self._tree_clicked(it, c)))
        self.results.itemDoubleClicked.connect(self._result_activated)
        results_header = self.results.header()
        results_header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        results_header.setStretchLastSection(False)
        for column, mode in enumerate((QHeaderView.Stretch, QHeaderView.Interactive,
                                       QHeaderView.Interactive, QHeaderView.ResizeToContents)):
            results_header.setSectionResizeMode(column, mode)
        results_header.resizeSection(1, 200)
        results_header.resizeSection(2, 240)
        self.result_tracks = []
        page_search = self._page(self.search_header, self.results)

        self.pages = QStackedWidget()
        for page in (page_artists, page_albums, page_tracks, page_collection, page_search, page_folder):
            self.pages.addWidget(page)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.pages)
        split.setStretchFactor(1, 1)
        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(split, 1)
        v.addWidget(self._build_player_bar())
        self._build_shortcuts()
        self._build_queue_panel()
        self.setCentralWidget(central)
        self.drag_ghost = DragGhost(self)
        self.toast = Toast(self, bottom_margin=88 + 16)
        self.setWindowTitle("Vostighard")
        self.setWindowIcon(QIcon(str(APP_ICON)))
        self.resize(1280, 780)

        self.engine.track_changed.connect(lambda _t: self._highlight_playing())
        self.engine.listened.connect(self._on_listened)
        self.engine.stopped.connect(self._highlight_playing)

        self.history = History()
        self.navigating = False
        QShortcut(QKeySequence("Alt+Left"), self, activated=self.go_back)
        QShortcut(QKeySequence("Alt+Right"), self, activated=self.go_forward)
        QApplication.instance().installEventFilter(self)
        self.smooth_wheel = SmoothWheel(self)

        self._refresh_panel(LIBRARY)
        self._show_library()
        self._restore_session()
        self.history.back.clear()   # nothing to go back to when the app opens

    def _grid(self, kind):
        size = self.grid_cover
        grid = DragGrid(kind, QSize(size, size), QSize(size + 28, size + 52))
        grid.zoomed.connect(self._zoom_grids)
        return grid

    def _zoom_grids(self, step):
        size = min(COVER_SIZE, max(GRID_COVER_MIN, self.grid_cover + step * GRID_COVER_STEP))
        if size == self.grid_cover:
            return
        self.grid_cover = size
        for grid in (self.artist_grid, self.folder_grid, self.album_grid):
            grid.set_cover_size(size)
        QSettings("Vostighard", "Vostighard").setValue("grid_cover", size)

    def _with_letters(self, grid, letters):
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(grid, 1)
        lay.addWidget(letters)
        letters.setVisible(self.library_order == library_order.BY_NAME)
        return w

    def _order_box(self, header):
        box = QComboBox()
        box.setFocusPolicy(Qt.NoFocus)
        box.setToolTip("Orden de los artistas")
        for key, text in ORDERS:
            box.addItem(text, key)
        box.setCurrentIndex([key for key, _ in ORDERS].index(self.library_order))
        box.activated.connect(lambda index: self._set_library_order(box.itemData(index)))
        header.actions.insertWidget(header.actions.count() - 1, box)
        return box

    def _set_library_order(self, order):
        if order == self.library_order:
            return
        self.library_order = order
        QSettings("Vostighard", "Vostighard").setValue("library_order", order)
        index = [key for key, _ in ORDERS].index(order)
        for box in (self.library_order_box, self.folder_order_box):
            box.setCurrentIndex(index)
        for letters in (self.artist_letters, self.folder_letters):
            letters.setVisible(order == library_order.BY_NAME)
        if self.pages.currentIndex() == PAGE_FOLDER:
            self._show_folder(self.header_folder_id, from_order=True)
            self.folder_grid.verticalScrollBar().setValue(0)
        else:
            self._show_library()
            QTimer.singleShot(0, lambda: self.artist_grid.verticalScrollBar().setValue(0))

    def _page(self, header, content):
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(18, 14, 12, 0)
        lay.addWidget(header)
        lay.addWidget(content, 1)
        return w

    def _set_page(self, index):
        changed = self.pages.currentIndex() != index
        self.pages.setCurrentIndex(index)
        if changed:
            fade_in(self.pages.currentWidget())

    def _header_cover(self, header, key, resolve, owner, folder):
        """Load a header cover; 'owner' tells whether the page still shows the same item."""
        header.set_cover(None)
        placeholder = self._placeholder(header.title.text()).pixmap(COVER_SIZE, COVER_SIZE)
        self.covers.request(key, resolve, lambda pm: header.set_cover(pm or placeholder) if owner() else None,
                            folder)

    def _fill_grid(self, grid, rows, kind, text, resolve):
        grid.clear()
        for row in rows:
            self._add_grid_item(grid, row, kind, text(row), resolve)

    def _add_grid_item(self, grid, row, kind, label, resolve):
        it = QListWidgetItem(self.empty_icon, label)
        it.setData(Qt.UserRole, row["id"])
        it.setToolTip(label)
        grid.addItem(it)
        self.covers.request(
            f"{kind}:{row['id']}",
            lambda: resolve(row),
            lambda pm: it.setIcon(QIcon(pm) if pm is not None else self._placeholder(label)),
            row["path"],
        )

    def _placeholder(self, text):
        """Square with the name, for items without an image."""
        if text in self._placeholders:
            return self._placeholders[text]
        tones = ["#2A2420", "#242A2A", "#262230", "#2A2226", "#222A22", "#2A2A22"]
        pm = QPixmap(COVER_SIZE, COVER_SIZE)
        pm.fill(QColor(tones[sum(map(ord, text)) % len(tones)]))
        p = QPainter(pm)
        font = QFont()
        font.setPointSize(15)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(ORANGE))
        p.drawText(QRect(12, 12, COVER_SIZE - 24, COVER_SIZE - 24), Qt.AlignCenter | Qt.TextWordWrap, text)
        p.end()
        icon = QIcon(pm)
        self._placeholders[text] = icon
        return icon

    # ----- collections panel -----

    def _panel_id(self):
        it = self.panel.currentItem()
        return it.data(Qt.UserRole) if it else LIBRARY

    def _refresh_panel(self, selected_id):
        self.panel.blockSignals(True)
        self.panel.clear()
        library = QListWidgetItem(icon("library", MUTED, 18), "Biblioteca")
        library.setData(Qt.UserRole, LIBRARY)
        self.panel.addItem(library)
        most_played = QListWidgetItem(icon("chart", MUTED, 18), "Más escuchados")
        most_played.setData(Qt.UserRole, MOST_PLAYED)
        self.panel.addItem(most_played)
        section = QListWidgetItem("COLECCIONES")
        section.setFlags(Qt.NoItemFlags)
        section.setForeground(QColor("#6E6A62"))
        font = section.font()
        font.setPointSizeF(font.pointSizeF() * 0.82)
        font.setBold(True)
        section.setFont(font)
        section.setSizeHint(QSize(0, 40))
        section.setTextAlignment(Qt.AlignLeft | Qt.AlignBottom)
        self.panel.addItem(section)
        for c in col.list_all(self.con):
            it = QListWidgetItem(icon("collection", MUTED, 18), c["name"])
            it.setData(Qt.UserRole, c["id"])
            self.panel.addItem(it)
        for i in range(self.panel.count()):
            if self.panel.item(i).data(Qt.UserRole) == selected_id:
                self.panel.setCurrentRow(i)
        self.panel.blockSignals(False)

    def _select_library_row(self):
        self.panel.blockSignals(True)
        self.panel.setCurrentRow(0)
        self.panel.blockSignals(False)

    def _on_panel_changed(self, current, _previous):
        if current is None or current.data(Qt.UserRole) is None:
            return
        cid = current.data(Qt.UserRole)
        if cid == LIBRARY:
            self._show_library()
        elif cid == MOST_PLAYED:
            self._show_most_played()
        else:
            self._show_collection(cid)

    def _new_collection(self):
        name, ok = QInputDialog.getText(self, "Nueva colección", "Nombre:")
        name = name.strip()
        if not ok or not name:
            return None
        cid = col.create(self.con, name)
        self._refresh_panel(self._panel_id())
        return cid

    def _collection_menu(self, pos):
        it = self.panel.itemAt(pos)
        if it is None or it.data(Qt.UserRole) is None or it.data(Qt.UserRole) <= 0:
            return
        cid = it.data(Qt.UserRole)
        name = it.text()
        menu = QMenu(self)
        a_play = menu.addAction("▶ Reproducir")
        a_next = menu.addAction("⏭ Reproducir a continuación")
        a_queue = menu.addAction("＋ Agregar a la cola")
        menu.addSeparator()
        a_rename = menu.addAction("Renombrar...")
        a_delete = menu.addAction("Borrar")
        chosen = menu.exec(self.panel.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is a_play:
            self._play_collection(cid)
        elif chosen in (a_next, a_queue):
            self._enqueue("collection", cid, chosen is a_next)
        elif chosen is a_rename:
            new_name, ok = QInputDialog.getText(self, "Renombrar", "Nuevo nombre:", text=name)
            new_name = new_name.strip()
            if ok and new_name:
                try:
                    col.rename(self.con, cid, new_name)
                except sqlite3.IntegrityError:
                    QMessageBox.warning(self, "Vostighard", "Ya existe una colección con ese nombre.")
                self._refresh_panel(self._panel_id())
        elif chosen is a_delete:
            if QMessageBox.question(self, "Borrar", f"¿Borrar la colección '{name}'?") == QMessageBox.Yes:
                shown = self._panel_id()
                col.delete(self.con, cid)
                if shown == cid:
                    self._refresh_panel(LIBRARY)
                    self._show_library()
                else:
                    self._refresh_panel(shown)

    def _add_to_collection_menu(self, menu):
        sub = menu.addMenu("Agregar a colección")
        for c in col.list_all(self.con):
            sub.addAction(c["name"]).setData(c["id"])
        sub.addSeparator()
        sub.addAction("Nueva colección...").setData("new")
        return sub

    def _remove_from_collection_menu(self, menu, kind, item_id):
        sub = menu.addMenu("Quitar de colección")
        collections = col.collections_with(self.con, kind, item_id)
        for c in collections:
            sub.addAction(c["name"]).setData(c["id"])
        sub.setEnabled(bool(collections))
        return sub

    def _take_out_of_collection(self, kind, item_id, cid):
        col.take_out(self.con, cid, kind, item_id)
        self._refresh_panel(self._panel_id())
        self._collection_changed(cid)
        self.toast.show_text(f"Quitado de «{col.name_of(self.con, cid)}»")

    def _add_to_collection(self, kind, item_id, cid):
        self._add_refs(None if cid == "new" else cid, [(kind, item_id)])

    def _add_refs(self, cid, refs):
        """Add [(kind, id)] to a collection (None = a new one). If some of it is already
        there, or the collection has the same songs from another disco, asks first.
        Returns whether something was added."""
        if cid is None:
            cid = self._new_collection()
            if cid is None:
                return False
        name = col.name_of(self.con, cid)
        adding, already, same_name = col.overlap(self.con, cid, refs)
        skip = False
        if already or same_name:
            self.panel.flash(cid)
            self._pause(ASK_DELAY_MS)   # let the drop animation end before the question
            choice = self._confirm_repeated(cid, name, refs, adding, already, same_name)
            if choice is None:
                return False
            if choice == "skip":
                skip = True
                if not col.missing_refs(self.con, cid, refs):
                    self.toast.show_text(f"No se agregó nada: ya estaba todo en «{name}»")
                    return False
        added = col.add_refs(self.con, cid, refs, skip_repeated=skip)
        self._refresh_panel(self._panel_id())
        self._collection_changed(cid)
        self.panel.flash(cid)
        if added:
            self.toast.show_text(f"{plural(added, 'tema agregado', 'temas agregados')} a «{name}»")
        else:
            self.toast.show_text(f"Agregado a «{name}» (los temas ya estaban)")
        return True

    def _pause(self, ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def _ref_name(self, kind, item_id):
        if kind == "artist":
            return f"«{col.artist(self.con, item_id)['name']}»"
        if kind == "album":
            return f"El disco «{col.album(self.con, item_id)['title']}»"
        return f"El tema «{col.track(self.con, item_id)['title']}»"

    def _confirm_repeated(self, cid, name, refs, adding, already, same_name):
        """Asks what to do when part of refs is already in the collection, or it has the
        same songs from another disc. Returns "all", "skip" or None (cancel)."""
        shown = 6
        box = QMessageBox(QMessageBox.Question, "Ya está en la colección", "", parent=self)
        what = self._ref_name(*refs[0]) if len(refs) == 1 else "Lo que arrastraste"
        if len(already) == len(adding) and not same_name:
            if all(col.is_direct(self.con, cid, *r) for r in refs):
                box.setText(f"{what} ya está en «{name}». ¿Agregarlo igual?")
                box.setInformativeText("Ya estaba agregado tal cual, así que la colección queda igual: "
                                       "un tema nunca suena dos veces.")
            else:
                box.setText(f"{what} ya está en «{name}» (dentro de otro artista o disco). ¿Agregarlo igual?")
                box.setInformativeText("Agregado por separado, sigue en la colección aunque después quites lo "
                                       "que lo contiene. No suena dos veces.")
            again = box.addButton("Agregar igual", QMessageBox.AcceptRole)
            cancel = box.addButton("Cancelar", QMessageBox.RejectRole)
            box.setDefaultButton(cancel)
            box.exec()
            return "all" if box.clickedButton() is again else None

        lines = []
        if already:
            box.setText(f"«{name}» ya tiene {len(already)} de los {plural(len(adding), 'tema', 'temas')} "
                        "que querés agregar. ¿Agregar todo igualmente?")
            by_album = {}
            for t in already:
                by_album.setdefault(t["album_id"], [t["album"], 0])[1] += 1
            totals = {}
            for t in adding:
                totals[t["album_id"]] = totals.get(t["album_id"], 0) + 1
            for album_id, (title, count) in list(by_album.items())[:shown]:
                part = "" if count == totals[album_id] else f" ({count} de {totals[album_id]} temas)"
                lines.append(f"• Ya está: {title}{part}")
            if len(by_album) > shown:
                lines.append(f"• y {len(by_album) - shown} discos más")
        else:
            box.setText(f"«{name}» ya tiene {plural(len(same_name), 'tema', 'temas')} con el mismo nombre, "
                        "de otro disco. ¿Agregarlos igualmente?")
        for new, old in same_name[:shown]:
            lines.append(f"• Repetido: {new['title']} ({new['album']}), ya está la de «{old['album']}»")
        if len(same_name) > shown:
            lines.append(f"• y {len(same_name) - shown} repetidos más")
        box.setInformativeText("\n".join(lines))
        everything = box.addButton("Agregar todo", QMessageBox.AcceptRole)
        skip = box.addButton("Omitir los que ya están", QMessageBox.AcceptRole)
        box.addButton("Cancelar", QMessageBox.RejectRole)
        box.setDefaultButton(skip)
        box.exec()
        if box.clickedButton() is everything:
            return "all"
        if box.clickedButton() is skip:
            return "skip"
        return None

    # ----- back / forward -----

    def _visit(self, *location, replace=False):
        if not self.navigating:
            self.history.visit(location, replace)

    def go_back(self):
        self._navigate(self.history.go_back)

    def go_forward(self):
        self._navigate(self.history.go_forward)

    def _navigate(self, step):
        while (location := step()) is not None:
            if self._open(location):
                return
            self.history.drop_current()   # deleted since: skip it

    def _open(self, location):
        """Show a location from the history; False if it no longer exists."""
        kind, *args = location
        self.navigating = True
        try:
            if kind in ("library", "folder", "artist", "album") and self.search_box.text():
                self.search_box.blockSignals(True)
                self.search_box.clear()
                self.search_box.blockSignals(False)
            if kind == "library":
                self._select_panel(LIBRARY)
                self._show_library()
            elif kind == "artist":
                if col.artist(self.con, args[0]) is None:
                    return False
                self._go_to_artist(args[0])
            elif kind == "album":
                if col.album(self.con, args[0]) is None:
                    return False
                self._go_to_album(args[0])
            elif kind == "folder":
                if fo.folder(self.con, args[0]) is None:
                    return False
                self._select_panel(LIBRARY)
                self._show_folder(args[0])
            elif kind == "most_played":
                self._select_panel(MOST_PLAYED)
                self._show_most_played()
            elif kind == "collection":
                if args[0] not in {c["id"] for c in col.list_all(self.con)}:
                    return False
                self._select_panel(args[0])
                self._show_collection(args[0])
            elif kind == "search":
                self.search_box.blockSignals(True)
                self.search_box.setText(args[0])
                self.search_box.blockSignals(False)
                self._run_search()
            return True
        finally:
            self.navigating = False

    def _select_panel(self, panel_id):
        self.panel.blockSignals(True)
        for i in range(self.panel.count()):
            if self.panel.item(i).data(Qt.UserRole) == panel_id:
                self.panel.setCurrentRow(i)
        self.panel.blockSignals(False)

    def eventFilter(self, obj, e):
        """The mouse's side buttons go back and forward, anywhere in the window."""
        if (e.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick)
                and e.button() in (Qt.BackButton, Qt.ForwardButton)
                and isinstance(obj, QWidget) and obj.window() is self):
            self.go_back() if e.button() == Qt.BackButton else self.go_forward()
            return True
        return False

    # ----- library views -----

    def _show_library(self):
        self.current_collection = None
        self.tree_track_items = {}
        artists = col.artists(self.con)
        albums, tracks, seconds = self.con.execute(
            "SELECT (SELECT COUNT(*) FROM albums), COUNT(*), SUM(duration) FROM tracks").fetchone()
        self.library_header.set_text("Artistas", summary(
            plural(len(artists), "artista", "artistas"), plural(albums, "álbum", "álbumes"),
            plural(tracks, "tema", "temas"), format_duration(seconds)))
        scroll = self.artist_grid.verticalScrollBar().value()
        entries = library_order.entries(self.con, self.library_order)
        self.artist_grid.clear()
        for kind, row in entries:
            if kind == "folder":
                self._add_folder_item(row)
            else:
                self._add_grid_item(self.artist_grid, row, "artist", row["name"], resolve_artist)
        if self.pages.currentIndex() == PAGE_ARTISTS:
            QTimer.singleShot(0, lambda: self.artist_grid.verticalScrollBar().setValue(scroll))
        self._set_page(PAGE_ARTISTS)
        self._visit("library")

    def _add_folder_item(self, folder):
        members = fo.members(self.con, folder["id"])
        it = QListWidgetItem(self.empty_icon, folder["name"])
        it.setData(Qt.UserRole, folder["id"])
        it.setData(FOLDER_ROLE, True)
        it.setToolTip(f"{folder['name']}\n{plural(len(members), 'artista', 'artistas')}")
        self.artist_grid.addItem(it)
        covers = {}

        def draw():
            try:
                it.setIcon(QIcon(self._folder_mosaic([covers.get(a["id"]) for a in members[:4]])))
            except RuntimeError:   # the grid was rebuilt meanwhile
                pass

        draw()
        for a in members[:4]:
            def arrived(pm, a=a):
                covers[a["id"]] = pm if pm is not None else self._placeholder(a["name"]).pixmap(COVER_SIZE)
                draw()
            self.covers.request(f"artist:{a['id']}", lambda a=a: resolve_artist(a), arrived, a["path"])

    def _folder_mosaic(self, pixmaps):
        """Folder icon: the first four artists' images in a 2x2 grid on a rounded tile."""
        pm = QPixmap(COVER_SIZE, COVER_SIZE)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor("#3A3A42"))
        p.setBrush(QColor("#26262D"))
        p.drawRoundedRect(QRect(0, 0, COVER_SIZE - 1, COVER_SIZE - 1), 14, 14)
        pad, gap = 10, 6
        tile = (COVER_SIZE - 2 * pad - gap) // 2
        for i in range(4):
            x, y = pad + (i % 2) * (tile + gap), pad + (i // 2) * (tile + gap)
            if i < len(pixmaps) and pixmaps[i] is not None:
                p.drawPixmap(x, y, fit_cover(pixmaps[i], tile))
            else:
                p.fillRect(x, y, tile, tile, QColor("#1D1D22"))
        p.end()
        return pm

    def _artist_grid_activated(self, it):
        if it.data(FOLDER_ROLE):
            self._show_folder(it.data(Qt.UserRole))
        else:
            self._go_to_artist(it.data(Qt.UserRole))

    def _show_folder(self, folder_id, from_order=False):
        folder = fo.folder(self.con, folder_id)
        members = library_order.sort_artists(self.con, fo.members(self.con, folder_id), self.library_order)
        self._select_library_row()
        self.current_collection = None
        self.header_folder_id = folder_id
        self.folder_header.set_text(folder["name"], summary(
            plural(len(members), "artista", "artistas"), tracks_summary(fo.tracks(self.con, folder_id))))
        self._fill_grid(self.folder_grid, members, "artist", lambda row: row["name"], resolve_artist)
        self._set_page(PAGE_FOLDER)
        self._visit("folder", folder_id, replace=from_order)

    def _artist_back(self):
        folder = fo.folder_of(self.con, self.header_artist_id)
        if folder is not None:
            self._show_folder(folder["id"])
        else:
            self._show_library()

    def _dropped_on_artist(self, target, sources):
        """Artists dropped on another artist make a folder; on a folder, they join it."""
        target_id, target_is_folder = target
        artist_ids = [i for i, is_folder in sources if not is_folder and not (i == target_id and not target_is_folder)]
        if not artist_ids:
            return
        self._pause(ASK_DELAY_MS)
        if target_is_folder:
            folder_id = target_id
            fo.add(self.con, folder_id, artist_ids)
            name = fo.folder(self.con, folder_id)["name"]
            self.toast.show_text(f"{plural(len(artist_ids), 'artista movido', 'artistas movidos')} a «{name}»")
        else:
            name = self._ask_folder_name(NEW_FOLDER_NAME)
            if name is None:
                return
            folder_id = fo.create(self.con, name, [target_id] + artist_ids)
            self.toast.show_text(f"Carpeta «{name}» creada con {plural(len(artist_ids) + 1, 'artista', 'artistas')}")
        self._show_library()
        self._flash_folder(folder_id)

    def _flash_folder(self, folder_id):
        for i in range(self.artist_grid.count()):
            it = self.artist_grid.item(i)
            if it.data(FOLDER_ROLE) and it.data(Qt.UserRole) == folder_id:
                self.artist_grid.scrollToItem(it)
                self.artist_grid.flash(it)

    def _ask_folder_name(self, text):
        name, ok = QInputDialog.getText(self, "Carpeta", "Nombre de la carpeta:", text=text)
        name = name.strip()
        return name if ok and name else None

    def _move_to_folder(self, artist_ids, folder_id):
        """folder_id None = a new folder."""
        if folder_id is None:
            name = self._ask_folder_name(NEW_FOLDER_NAME)
            if name is None:
                return
            folder_id = fo.create(self.con, name, artist_ids)
        else:
            fo.add(self.con, folder_id, artist_ids)
        name = fo.folder(self.con, folder_id)["name"]
        self.toast.show_text(f"{plural(len(artist_ids), 'artista movido', 'artistas movidos')} a «{name}»")
        self._refresh_folders_view()
        if self.pages.currentIndex() == PAGE_ARTISTS:
            self._flash_folder(folder_id)

    def _take_out_of_folder(self, artist_ids):
        folder = fo.folder_of(self.con, artist_ids[0])
        fo.take_out(self.con, artist_ids)
        self.toast.show_text(f"{plural(len(artist_ids), 'artista sacado', 'artistas sacados')} de «{folder['name']}»")
        self._refresh_folders_view()

    def _refresh_folders_view(self):
        if self.pages.currentIndex() == PAGE_FOLDER:
            if fo.folder(self.con, self.header_folder_id) is not None:
                self.navigating = True   # same page: no new history entry
                try:
                    self._show_folder(self.header_folder_id)
                finally:
                    self.navigating = False
                return
            self._show_library()
        elif self.pages.currentIndex() == PAGE_ARTISTS:
            self.navigating = True
            try:
                self._show_library()
            finally:
                self.navigating = False

    def _folder_menu(self, global_pos, folder_id):
        folder = fo.folder(self.con, folder_id)
        menu = QMenu(self)
        a_open = menu.addAction("Abrir")
        a_play = menu.addAction("▶ Reproducir ahora")
        a_next = menu.addAction("⏭ Reproducir a continuación")
        a_queue = menu.addAction("＋ Agregar a la cola")
        menu.addSeparator()
        add_menu = self._add_to_collection_menu(menu)
        menu.addSeparator()
        a_rename = menu.addAction("Renombrar carpeta...")
        a_dissolve = menu.addAction("Deshacer carpeta")
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        if chosen is a_open:
            self._show_folder(folder_id)
        elif chosen is a_play:
            self._play_item("folder", folder_id)
        elif chosen in (a_next, a_queue):
            self._enqueue("folder", folder_id, chosen is a_next)
        elif chosen in add_menu.actions():
            cid = chosen.data()
            self._add_refs(None if cid == "new" else cid,
                           [("artist", a["id"]) for a in fo.members(self.con, folder_id)])
        elif chosen is a_rename:
            name = self._ask_folder_name(folder["name"])
            if name is not None:
                fo.rename(self.con, folder_id, name)
                self._refresh_folders_view()
        elif chosen is a_dissolve:
            count = len(fo.members(self.con, folder_id))
            fo.dissolve(self.con, folder_id)
            self.toast.show_text(f"Carpeta «{folder['name']}» deshecha: "
                                 f"{plural(count, 'artista volvió', 'artistas volvieron')} a la biblioteca")
            self._refresh_folders_view()

    def _go_to_artist(self, artist_id):
        artist = col.artist(self.con, artist_id)
        albums = col.albums_of_artist(self.con, artist_id)
        self._select_library_row()
        self.current_collection = None
        self.header_artist_id = artist_id
        folder = fo.folder_of(self.con, artist_id)
        self.artist_header.back.setText(f"← {folder['name']}" if folder else "← Biblioteca")
        self.artist_header.set_text(artist["name"], summary(
            plural(len(albums), "álbum", "álbumes"), tracks_summary(col.tracks_of_artist(self.con, artist_id))))
        self._header_cover(self.artist_header, f"artist:{artist_id}", lambda: resolve_artist(artist),
                           lambda: self.header_artist_id == artist_id, artist["path"])
        self._fill_grid(self.album_grid, albums, "album",
                        lambda row: album_label(row["title"], row["year"]), resolve_album)
        self._set_page(PAGE_ALBUMS)
        self._visit("artist", artist_id)

    def _show_album(self, album_id):
        album = col.album(self.con, album_id)
        artist = col.artist(self.con, album["artist_id"])
        tracks = col.tracks_of_album(self.con, album_id)
        self.current_collection = None
        self.header_artist_id = artist["id"]
        self.header_album_id = album_id
        self.album_header.set_text(album["title"], summary(
            link("artist", artist["name"]), str(album["year"] or ""), tracks_summary(tracks)))
        self.album_header.cover.show()
        self.album_header.back.show()
        self._header_cover(self.album_header, f"album:{album_id}", lambda: resolve_album(album),
                           lambda: self.header_album_id == album_id, album["path"])
        self._show_tracks(tracks, lambda: self._set_page(PAGE_ALBUMS), one_album=True)
        self._visit("album", album_id)

    def _show_most_played(self):
        self.current_collection = None
        self.header_album_id = None
        ids = stats.most_played(self.con, MOST_PLAYED_LIMIT)
        rows = [t for t in (col.track(self.con, i) for i in ids) if t is not None]
        self.album_header.set_text("Más escuchados", tracks_summary(rows) if rows else
                                   "Todavía no hay temas escuchados: cuentan a partir de los 30 segundos.")
        self.album_header.cover.hide()
        self.album_header.back.hide()
        self._show_tracks(rows, None, one_album=False)
        self._visit("most_played")

    def _go_to_album(self, album_id):
        self._go_to_artist(col.album(self.con, album_id)["artist_id"])
        self._show_album(album_id)

    def _show_tracks(self, rows, back_action, one_album):
        self.table_rows = list(rows)
        self.back_action = back_action
        self.table.setColumnHidden(2, one_album)
        self.table.setColumnHidden(3, one_album)
        self.table.setRowCount(len(rows))
        plays = stats.of_tracks(self.con, [t["id"] for t in rows])
        for i, t in enumerate(rows):
            values = [str(i + 1), t["title"], t["artist"], t["album"], format_duration(t["duration"]), ""]
            for j, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if j == 2:
                    cell.setData(Qt.UserRole, t["artist_id"])
                    cell.setForeground(QColor(LINK))
                elif j == 3:
                    cell.setData(Qt.UserRole, t["album_id"])
                    cell.setForeground(QColor(LINK))
                self.table.setItem(i, j, cell)
            self._set_plays(i, plays.get(t["id"]))
        self._highlight_playing()
        self._set_page(PAGE_TRACKS)

    def _set_plays(self, row, played):
        cell = self.table.item(row, PLAYS_COLUMN)
        if played is None:
            cell.setText("")
            cell.setToolTip("Nunca escuchado")
            return
        count, last = played
        cell.setText(str(count))
        cell.setForeground(QColor(MUTED))
        cell.setToolTip(f"Última vez: {datetime.fromtimestamp(last):%d/%m/%Y %H:%M}" if last else "")

    def _on_listened(self, track):
        played = stats.of_tracks(self.con, [track["id"]]).get(track["id"])
        for row, t in enumerate(self.table_rows):
            if t["id"] == track["id"]:
                self._set_plays(row, played)

    def _table_clicked(self, row, column):
        if column not in (2, 3) or _selecting():
            return
        item = self.table.item(row, column)
        target = item.data(Qt.UserRole) if item else None
        if target is None:
            return
        if column == 2:
            self._go_to_artist(target)
        else:
            self._go_to_album(target)

    def _table_double_clicked(self, row, _column):
        if 0 <= row < len(self.table_rows):
            self.engine.play(self.table_rows[row], self.table_rows)

    def _table_menu(self, pos):
        item = self.table.itemAt(pos)
        if item is None or not 0 <= item.row() < len(self.table_rows):
            return
        t = self.table_rows[item.row()]
        menu = QMenu(self)
        a_play = menu.addAction("▶ Reproducir este tema")
        a_next = menu.addAction("⏭ Reproducir a continuación")
        a_queue = menu.addAction("＋ Agregar a la cola")
        menu.addSeparator()
        add_menu = self._add_to_collection_menu(menu)
        remove_menu = self._remove_from_collection_menu(menu, "track", t["id"])
        menu.addSeparator()
        a_artist = menu.addAction("Ir al artista")
        a_album = menu.addAction("Ir al álbum")
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is a_play:
            self.engine.play(t, self.table_rows)
        elif chosen is a_next:
            self.engine.play_next([t])
        elif chosen is a_queue:
            self.engine.enqueue([t])
        elif chosen is a_artist:
            self._go_to_artist(t["artist_id"])
        elif chosen is a_album:
            self._go_to_album(t["album_id"])
        elif chosen in add_menu.actions():
            self._add_to_collection("track", t["id"], chosen.data())
        elif chosen in remove_menu.actions():
            self._take_out_of_collection("track", t["id"], chosen.data())

    def _grid_menu(self, grid, pos, kind):
        item = grid.itemAt(pos)
        if item is None:
            return
        global_pos = grid.viewport().mapToGlobal(pos)
        if item.data(FOLDER_ROLE):
            self._folder_menu(global_pos, item.data(Qt.UserRole))
            return
        artists = None
        if kind == "artist":   # folder actions work on every selected artist
            selected = [it for it in grid.selectedItems() if not it.data(FOLDER_ROLE)]
            artists = [it.data(Qt.UserRole) for it in selected] if item in selected else [item.data(Qt.UserRole)]
        self._item_menu(global_pos, kind, item.data(Qt.UserRole), artists)

    def _folder_actions(self, menu, artist_ids):
        """'Mover a carpeta' and 'Sacar de la carpeta' for artists; {action: callback}."""
        actions = {}
        count = f" ({len(artist_ids)})" if len(artist_ids) > 1 else ""
        current = {f["id"] if (f := fo.folder_of(self.con, a)) else None for a in artist_ids}
        sub = menu.addMenu("Mover a carpeta" + count)
        for f in fo.list_all(self.con):
            if current != {f["id"]}:
                actions[sub.addAction(f["name"])] = lambda f=f: self._move_to_folder(artist_ids, f["id"])
        sub.addSeparator()
        actions[sub.addAction("Nueva carpeta...")] = lambda: self._move_to_folder(artist_ids, None)
        if current - {None}:
            names = ", ".join(sorted(fo.folder(self.con, f)["name"] for f in current - {None}))
            inside = [a for a in artist_ids if fo.folder_of(self.con, a)]
            count = f" ({len(inside)})" if len(inside) > 1 else ""
            actions[menu.addAction(f"Sacar de «{names}»{count}")] = lambda: self._take_out_of_folder(
                [a for a in artist_ids if fo.folder_of(self.con, a)])
        return actions

    def _item_menu(self, global_pos, kind, item_id, artists=None):
        menu = QMenu(self)
        a_play = menu.addAction("▶ Reproducir ahora")
        a_next = menu.addAction("⏭ Reproducir a continuación")
        a_queue = menu.addAction("＋ Agregar a la cola")
        menu.addSeparator()
        add_menu = self._add_to_collection_menu(menu)
        remove_menu = self._remove_from_collection_menu(menu, kind, item_id)
        folder_actions = {}
        if artists:
            menu.addSeparator()
            folder_actions = self._folder_actions(menu, artists)
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        if chosen in folder_actions:
            folder_actions[chosen]()
            return
        if chosen is a_play:
            self._play_item(kind, item_id)
        elif chosen in (a_next, a_queue):
            self._enqueue(kind, item_id, chosen is a_next)
        elif chosen in add_menu.actions():
            self._add_to_collection(kind, item_id, chosen.data())
        elif chosen in remove_menu.actions():
            self._take_out_of_collection(kind, item_id, chosen.data())

    # ----- search -----

    def _focus_search(self):
        self.search_box.setFocus()
        self.search_box.selectAll()

    def _clear_search(self):
        self.search_box.clear()
        self.pages.setFocus()

    def _run_search(self):
        self.search_timer.stop()
        query = self.search_box.text().strip()
        if not query:
            if self.pages.currentIndex() == PAGE_SEARCH:
                self._select_library_row()
                self._show_library()
            return
        artists, albums, tracks = search(self.con, query)
        self.result_tracks = list(tracks)
        current = self.history.current
        self._visit("search", query, replace=current is not None and current[0] == "search")
        self.current_collection = None
        self._select_library_row()
        found = len(artists) + len(albums) + len(tracks)
        self.search_header.set_text(f"«{query}»", summary(
            plural(len(artists), "artista", "artistas"), plural(len(albums), "álbum", "álbumes"),
            plural(len(tracks), "tema", "temas")) if found else "Sin resultados")
        self.results.clear()
        self.tree_track_items = {}
        self.highlighted_items = []
        for title, rows, make in (("Artistas", artists, self._artist_result),
                                  ("Álbumes", albums, self._album_result),
                                  ("Temas", tracks, self._track_result)):
            if not rows:
                continue
            group = QTreeWidgetItem([f"{title.upper()}  ({len(rows)})"])
            group.setFlags(Qt.ItemIsEnabled)
            group.setForeground(0, QColor(MUTED))
            font = group.font(0)
            font.setBold(True)
            group.setFont(0, font)
            group.addChildren([make(row) for row in rows])
            self.results.addTopLevelItem(group)
            group.setExpanded(True)
        self._set_page(PAGE_SEARCH)

    def _artist_result(self, a):
        it = QTreeWidgetItem([a["name"]])
        it.setData(0, Qt.UserRole, ("artist", a["id"], True))
        return it

    def _album_result(self, al):
        it = QTreeWidgetItem([album_label(al["title"], al["year"]), al["artist"]])
        it.setData(0, Qt.UserRole, ("album", al["id"], True))
        it.setData(1, Qt.UserRole, al["artist_id"])
        it.setForeground(1, QColor(LINK))
        return it

    def _track_result(self, t):
        return self._track_tree_item(t, top=True)

    def _result_activated(self, item, _column):
        ref = item.data(0, Qt.UserRole)
        if ref is None:
            return
        kind, item_id, _top = ref
        if kind == "artist":
            self._go_to_artist(item_id)
        elif kind == "album":
            self._go_to_album(item_id)
        else:
            track = next(t for t in self.result_tracks if t["id"] == item_id)
            self.engine.play(track, self.result_tracks)

    def _results_menu(self, pos):
        item = self.results.itemAt(pos)
        ref = item.data(0, Qt.UserRole) if item is not None else None
        if ref is not None:
            self._item_menu(self.results.viewport().mapToGlobal(pos), ref[0], ref[1])

    # ----- collection view -----

    def _show_collection(self, cid, keep_state=False):
        if self.tree_fade is not None:
            self.tree_fade.stop()   # its items are about to be deleted
            self.tree_fade = None
        state = self._tree_state() if keep_state else None
        self.current_collection = cid
        if not keep_state:
            self._visit("collection", cid)
        self.collection_header.set_text(col.name_of(self.con, cid), tracks_summary(col.tracks(self.con, cid)))

        artists, albums, tracks = col.items(self.con, cid)
        excluded = col.exclusions(self.con, cid)
        self.btn_excluded.setVisible(bool(excluded) or self.btn_excluded.isChecked())
        self.btn_excluded.setText(f"Ocultar excluidos ({len(excluded)})" if self.btn_excluded.isChecked()
                                  else f"Ver excluidos ({len(excluded)})")
        self.tree.clear()
        self.tree_track_items = {}
        self.highlighted_items = []

        ghosts = {(kind, item_id) for (c, kind, item_id), (_, why) in self.leaving.items()
                  if c == cid and why == "removed"}
        present = ({("artist", a["id"]) for a in artists} | {("album", a["id"]) for a in albums}
                   | {("track", t["id"]) for t in tracks})
        ghosts -= present
        artists = list(artists) + [col.artist(self.con, i) for k, i in ghosts if k == "artist"]
        artists = [a for a in artists if a is not None]
        artists.sort(key=lambda a: a["name"].casefold())
        ghost_albums = []
        for k, i in ghosts:
            album = col.album(self.con, i) if k == "album" else None
            if album is not None:
                artist = col.artist(self.con, album["artist_id"])
                ghost_albums.append({"id": album["id"], "title": album["title"], "year": album["year"],
                                     "artist_id": artist["id"], "artist": artist["name"]})
        albums = sorted(list(albums) + ghost_albums,
                        key=lambda a: (a["artist"].casefold(), a["year"] or 0, a["title"].casefold()))
        tracks = list(tracks) + [t for t in (col.track(self.con, i) for k, i in ghosts if k == "track") if t]
        tracks.sort(key=lambda t: (t["artist"].casefold(), t["year"] or 0, t["album_id"], t["path"]))

        for a in artists:
            artist_albums = col.albums_of_artist(self.con, a["id"])
            it = QTreeWidgetItem([a["name"], "", f"{len(artist_albums)} álbumes", ""])
            it.setData(0, Qt.UserRole, ("artist", a["id"], True))
            total = 0
            for al in artist_albums:
                if ("album", al["id"]) in excluded and self._hidden(cid, "album", al["id"]):
                    continue
                child, seconds = self._album_tree_item(
                    al["id"], a["id"], a["name"], al["title"], al["year"], excluded)
                it.addChild(child)
                total += seconds
            it.setText(3, format_duration(total))
            self._add_top(it, ("artist", a["id"]) in ghosts)

        for al in albums:
            it, _seconds = self._album_tree_item(
                al["id"], al["artist_id"], al["artist"], al["title"], al["year"], excluded, top=True)
            self._add_top(it, ("album", al["id"]) in ghosts)

        for t in tracks:
            self._add_top(self._track_tree_item(t, top=True), ("track", t["id"]) in ghosts)

        self._highlight_playing()
        if state is not None:
            self._restore_tree_state(state)
        self._set_page(PAGE_COLLECTION)

    def _track_tree_item(self, t, top=False, excluded=None):
        it = QTreeWidgetItem([t["title"], t["artist"], t["album"], format_duration(t["duration"])])
        it.setData(0, Qt.UserRole, ("track", t["id"], top))
        it.setData(1, Qt.UserRole, t["artist_id"])
        it.setData(2, Qt.UserRole, t["album_id"])
        it.setForeground(1, QColor(LINK))
        it.setForeground(2, QColor(LINK))
        if excluded:
            self._mark_excluded(it, excluded)
        self.tree_track_items.setdefault(t["id"], []).append(it)
        return it

    def _album_tree_item(self, album_id, artist_id, artist, title, year, excluded, top=False):
        tracks = col.tracks_of_album(self.con, album_id)
        album_out = not top and ("album", album_id) in excluded
        included = [t for t in tracks if not album_out and ("track", t["id"]) not in excluded]
        seconds = sum(t["duration"] or 0 for t in included)
        count = f"{len(tracks)} temas" if len(included) in (0, len(tracks)) else f"{len(included)} de {len(tracks)} temas"
        it = QTreeWidgetItem([album_label(title, year), artist, count, format_duration(seconds)])
        it.setData(0, Qt.UserRole, ("album", album_id, top))
        it.setData(1, Qt.UserRole, artist_id)
        it.setForeground(1, QColor(LINK))
        for t in tracks:
            if album_out:
                flag = "parent"
            elif ("track", t["id"]) in excluded:
                if self._hidden(self.current_collection, "track", t["id"]):
                    continue
                flag = "self"
            else:
                flag = None
            it.addChild(self._track_tree_item(t, excluded=flag))
        if album_out:
            self._mark_excluded(it, "self")
        return it, seconds

    def _hidden(self, cid, kind, item_id):
        """Excluded rows are hidden, unless just excluded or 'Ver excluidos' is on."""
        return not self.btn_excluded.isChecked() and (cid, kind, item_id) not in self.leaving

    def _add_top(self, it, ghost):
        if ghost:
            key = tuple(it.data(0, Qt.UserRole)[:2])
            stack = [it]
            while stack:
                node = stack.pop()
                self._mark_excluded(node, "removed")
                node.setData(0, GHOST_ROLE, key)
                stack += [node.child(i) for i in range(node.childCount())]
        self.tree.addTopLevelItem(it)

    def _mark_excluded(self, it, flag):
        """flag: 'self' (excluded on its own), 'parent' (its album is excluded) or
        'removed' (just taken out of the collection, shown for a moment)."""
        it.setData(0, EXCLUDED_ROLE, flag)
        it.setToolTip(0, "Quitado de esta colección" if flag == "removed" else "Excluido de esta colección")
        for column in range(self.tree.columnCount()):
            it.setForeground(column, QColor(EXCLUDED))
            font = it.font(column)
            font.setItalic(True)
            it.setFont(column, font)

    def _walk_tree(self):
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            it = stack.pop()
            yield it
            stack.extend(it.child(i) for i in range(it.childCount()))

    def _tree_key(self, it):
        key = []
        while it is not None:
            key.append(it.data(0, Qt.UserRole)[:2])
            it = it.parent()
        return tuple(key)

    def _tree_state(self):
        expanded = {self._tree_key(it) for it in self._walk_tree() if it.isExpanded()}
        return expanded, self.tree.verticalScrollBar().value()

    def _restore_tree_state(self, state):
        expanded, scroll = state
        for it in self._walk_tree():
            if self._tree_key(it) in expanded:
                it.setExpanded(True)
        QTimer.singleShot(0, lambda: self.tree.verticalScrollBar().setValue(scroll))

    def _tree_clicked(self, item, column):
        if column not in (1, 2) or _selecting():
            return
        target = item.data(column, Qt.UserRole)
        if target is None:
            return
        if column == 1:
            self._go_to_artist(target)
        else:
            self._go_to_album(target)

    def _tree_double_clicked(self, item, _column):
        while item.childCount():
            item = item.child(0)
        kind, track_id, _top = item.data(0, Qt.UserRole)
        if kind != "track":
            return
        cid = self.current_collection
        pool = col.tracks(self.con, cid)
        track = next((t for t in pool if t["id"] == track_id), None)
        if track is not None:
            self.engine.play(track, pool, cid)

    def _tree_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None:
            return
        items = self.tree.selectedItems() if item.isSelected() else [item]
        cid = self.current_collection
        out, back = [], []   # [(action, kind, id)] to take out / to bring back
        for it in items:
            kind, item_id, is_top = it.data(0, Qt.UserRole)
            flag = it.data(0, EXCLUDED_ROLE)
            if flag == "removed":
                back.append(("add", *it.data(0, GHOST_ROLE)))
            elif flag == "self":
                back.append(("include", kind, item_id))
            elif flag == "parent":
                back.append(("include", "album", it.data(2, Qt.UserRole)))
            elif is_top:
                out.append(("remove", kind, item_id))
            else:
                out.append(("exclude", kind, item_id))
        out, back = list(dict.fromkeys(out)), list(dict.fromkeys(back))

        menu = QMenu(self)
        a_artist = a_album = None
        if len(items) == 1:
            kind, item_id, _top = item.data(0, Qt.UserRole)
            artist_id = item_id if kind == "artist" else item.data(1, Qt.UserRole)
            album_id = item_id if kind == "album" else item.data(2, Qt.UserRole) if kind == "track" else None
            a_artist = menu.addAction("Ir al artista")
            a_album = menu.addAction("Ir al álbum") if album_id is not None else None
            menu.addSeparator()
        many = len(items) > 1
        a_out = menu.addAction(f"Quitar de la colección ({len(out)})" if many else "Quitar de la colección") if out else None
        a_back = menu.addAction(f"Volver a incluir ({len(back)})" if many else
                                "Volver a incluir el álbum" if back[0][1] == "album" and item.data(0, EXCLUDED_ROLE) == "parent"
                                else "Volver a incluir") if back else None

        chosen = menu.exec(self.tree.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is a_artist:
            self._go_to_artist(artist_id)
        elif chosen is a_album:
            self._go_to_album(album_id)
        elif chosen is a_out:
            self._change_with_fade(cid, lambda: self._take_out_rows(cid, out))
        elif chosen is a_back:
            self._change_with_fade(cid, lambda: self._bring_back_rows(cid, back))

    def _take_out_rows(self, cid, rows):
        deadline = time.monotonic() + LEAVE_SECONDS
        # exclusions first: removing an artist afterwards forgets the exclusions inside it
        for action, kind, item_id in sorted(rows, key=lambda r: r[0] == "remove"):
            if action == "remove":
                col.remove(self.con, cid, kind, item_id)
                self.leaving[(cid, kind, item_id)] = (deadline, "removed")
            else:
                col.exclude(self.con, cid, kind, item_id)
                self.leaving[(cid, kind, item_id)] = (deadline, "excluded")
        self.leave_timer.start()
        self.toast.show_text(f"{plural(len(rows), 'quitado', 'quitados')}: podés volver a incluirlos "
                             f"durante {LEAVE_SECONDS} segundos")

    def _bring_back_rows(self, cid, rows):
        for action, kind, item_id in rows:
            if action == "add":
                col.add(self.con, cid, kind, item_id)
            else:
                col.include(self.con, cid, kind, item_id)
            self.leaving.pop((cid, kind, item_id), None)

    def _leave_tick(self):
        now = time.monotonic()
        expired = [key for key, (deadline, _) in self.leaving.items() if deadline <= now]
        for key in expired:
            del self.leaving[key]
        if not self.leaving:
            self.leave_timer.stop()
        cid = self.current_collection
        gone = {(kind, item_id) for c, kind, item_id in expired if c == cid}
        if not gone or self.pages.currentIndex() != PAGE_COLLECTION or self.btn_excluded.isChecked():
            if gone and self.pages.currentIndex() == PAGE_COLLECTION:
                self._show_collection(cid, keep_state=True)   # ghosts of removed items still go
            return
        fading = []
        for path, it in self._tree_items_by_path().items():
            if it.data(0, EXCLUDED_ROLE) and any(step in gone for step in path):
                old, _ = self._item_colors(it)
                fading.append((it, old, [QColor(BACKGROUND)] * len(old), None))
        self._animate_rows(fading, lambda: self._show_collection(cid, keep_state=True))

    def _toggle_excluded(self, _on):
        if self.current_collection is not None and self.pages.currentIndex() == PAGE_COLLECTION:
            self._show_collection(self.current_collection, keep_state=True)

    def _tree_items_by_path(self):
        """{path of (kind, id) from the top: item} for the whole collection tree."""
        out = {}
        stack = [(self.tree.topLevelItem(i), ()) for i in range(self.tree.topLevelItemCount())]
        while stack:
            it, parent = stack.pop()
            path = parent + (tuple(it.data(0, Qt.UserRole)[:2]),)
            out[path] = it
            stack += [(it.child(i), path) for i in range(it.childCount())]
        return out

    def _item_colors(self, it):
        columns = range(self.tree.columnCount())
        brushes = [it.foreground(c) for c in columns]
        return [b.color() if b.style() != Qt.NoBrush else QColor(TEXT) for b in brushes], brushes

    def _change_with_fade(self, cid, change):
        """Apply an exclusion change, then fade the affected rows from their old colors to
        the new ones instead of switching at once."""
        before = {path: self._item_colors(it)[0] for path, it in self._tree_items_by_path().items()}
        change()
        self._collection_changed(cid)
        fading = []
        for path, it in self._tree_items_by_path().items():
            old = before.get(path)
            new, brushes = self._item_colors(it)
            if old is not None and old != new:
                fading.append((it, old, new, brushes))
        self._animate_rows(fading)

    def _animate_rows(self, fading, then=None):
        """fading: [(item, old colors, new colors, final brushes or None)] per column."""
        if not fading:
            if then is not None:
                then()
            return

        def step(t):
            for it, old, new, _ in fading:
                for column, (a, b) in enumerate(zip(old, new)):
                    it.setForeground(column, QColor(
                        round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                        round(a.blue() + (b.blue() - a.blue()) * t)))

        def done():
            for it, _, _, brushes in fading:
                for column, brush in enumerate(brushes or []):
                    it.setData(column, Qt.ForegroundRole, brush if brush.style() != Qt.NoBrush else None)
            if then is not None:
                then()

        self.tree_fade = QVariantAnimation(self)
        self.tree_fade.setDuration(TREE_FADE_MS)
        self.tree_fade.setStartValue(0.0)
        self.tree_fade.setEndValue(1.0)
        self.tree_fade.setEasingCurve(QEasingCurve.InOutQuad)
        self.tree_fade.valueChanged.connect(step)
        self.tree_fade.finished.connect(done)
        step(0.0)
        self.tree_fade.start()

    def _on_items_dropped(self, cid, refs):
        self._add_refs(cid, refs)

    def _collection_changed(self, cid):
        if self.engine.collection_id == cid:
            self.engine.update_tracks(col.tracks(self.con, cid))
        if self.current_collection == cid and self.pages.currentIndex() == PAGE_COLLECTION:
            self._show_collection(cid, keep_state=True)

    # ----- now playing highlight -----

    def _highlight_playing(self):
        current = self.engine.current["id"] if self.engine.current is not None else None
        for row, t in enumerate(self.table_rows):
            self._paint_table_row(row, t["id"] == current)
        for it in self.highlighted_items:
            self._paint_tree_item(it, False)
        self.highlighted_items = self.tree_track_items.get(current, [])
        for it in self.highlighted_items:
            self._paint_tree_item(it, True)

    def _paint_table_row(self, row, playing):
        number = self.table.item(row, 0)
        if number is None:
            return
        number.setText("" if playing else str(row + 1))
        number.setIcon(self.play_icon if playing else QIcon())
        for column in range(self.table.columnCount()):
            cell = self.table.item(row, column)
            font = cell.font()
            font.setBold(playing)
            cell.setFont(font)
        title = self.table.item(row, 1)
        if playing:
            title.setForeground(QColor(ORANGE))
        else:
            title.setData(Qt.ForegroundRole, None)

    def _paint_tree_item(self, it, playing):
        it.setIcon(0, self.play_icon if playing else QIcon())
        font = it.font(0)
        font.setBold(playing)
        for column in range(self.tree.columnCount()):
            it.setFont(column, font)
        if playing:
            it.setForeground(0, QColor(ORANGE))
        elif it.data(0, EXCLUDED_ROLE):
            it.setForeground(0, QColor(EXCLUDED))
        else:
            it.setData(0, Qt.ForegroundRole, None)

    # ----- playback helpers -----

    def _tracks_of(self, kind, item_id):
        if kind == "artist":
            return col.tracks_of_artist(self.con, item_id)
        if kind == "album":
            return col.tracks_of_album(self.con, item_id)
        if kind == "track":
            t = col.track(self.con, item_id)
            return [t] if t else []
        if kind == "collection":
            return col.tracks(self.con, item_id)
        if kind == "folder":
            return fo.tracks(self.con, item_id)
        return []

    def _play_item(self, kind, item_id):
        pool = self._tracks_of(kind, item_id)
        if pool:
            self.engine.play(pool[0], pool)

    def _enqueue(self, kind, item_id, play_next):
        tracks = self._tracks_of(kind, item_id)
        if not tracks:
            return
        if play_next:
            self.engine.play_next(tracks)
        else:
            self.engine.enqueue(tracks)

    def _play_collection(self, cid):
        if cid is None or cid <= 0:
            return
        pool = col.tracks(self.con, cid)
        if not pool:
            self.np_sub.setText("Esa colección está vacía")
            return
        self.engine.play(None, pool, cid)

    # ----- settings -----

    def _open_settings(self):
        dialog = SettingsDialog(self, self.music_root, self.backup_dir, self._clear_covers, self.con)
        if dialog.exec() != SettingsDialog.Accepted:
            self._measure_loudness()   # a phone may have been paired
            return
        dialog.save()
        self.engine.fade = dialog.fade.isChecked()
        self._apply_normalization()
        folder = dialog.folder.text()
        if folder and folder != str(self.music_root):
            self.music_root = folder
            self._sync_library()
        else:
            self._measure_loudness()

    def _clear_covers(self):
        self.covers.clear()
        self._placeholders.clear()

    def _startup_tasks(self):
        """After the window is shown: first run asks for the music folder; otherwise maybe sync."""
        empty = self.con.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 0
        if empty:
            self.sync_status.setText("Elegí tu carpeta de música en Configuración.")
            self.sync_status.show()
            self._open_settings()
        elif QSettings("Vostighard", "Vostighard").value("sync_on_start", "false") == "true":
            self._sync_library()
        else:
            self._measure_loudness()

    # ----- loudness -----

    def _measure_loudness(self):
        """Measure what is missing, if normalization is on (here, or maybe on a paired phone)
        and nothing else is reading the disk."""
        settings = QSettings("Vostighard", "Vostighard")
        wanted = (settings.value("normalization", "off") != "off"
                  or self.con.execute("SELECT 1 FROM devices LIMIT 1").fetchone() is not None)
        if self.analyzer is not None or self.sync is not None or not wanted:
            return
        self.analyzer = LoudnessAnalyzer(self.db_path)
        self.analyzer.progress.connect(self._loudness_progress)
        self.analyzer.measured.connect(self._loudness_measured)
        self.analyzer.finished.connect(self._analyzer_finished)
        self.analyzer.start()

    def _loudness_progress(self, done, total):
        self.sync_status.setText(f"Midiendo volumen: {done} de {total}")
        self.sync_status.show()

    def _loudness_measured(self, count):
        if count:
            self.sync_status.setText(f"Volumen medido en {plural(count, 'tema', 'temas')}")
            self._apply_normalization()

    def _analyzer_finished(self):
        self.analyzer.deleteLater()
        self.analyzer = None

    # ----- library sync -----

    def _sync_library(self):
        if self.sync is not None:
            return
        if self.analyzer is not None:   # one disk reader at a time; it resumes after the sync
            self.analyzer.requestInterruption()
            self.analyzer.wait()
        backup_file(self.db_path, self.backup_dir)   # the sync may delete tracks and their collection items
        self.btn_sync.setEnabled(False)
        self.btn_sync.setText("Actualizando...")
        self.sync_status.setText("Leyendo la carpeta de música...")
        self.sync_status.show()
        self.sync = LibrarySync(self.db_path, self.music_root)
        self.sync.progress.connect(lambda done, total: self.sync_status.setText(f"Álbum {done} de {total}"))
        self.sync.synced.connect(self._library_synced)
        self.sync.failed.connect(lambda message: self.sync_status.setText(message))
        self.sync.finished.connect(self._sync_finished)
        self.sync.finished.connect(self._measure_loudness)
        self.sync.start()

    def _sync_finished(self):
        self.sync.deleteLater()
        self.sync = None
        self.btn_sync.setEnabled(True)
        self.btn_sync.setText("Actualizar biblioteca")

    def _library_synced(self, result):
        changes = summary(plural(result["new"], "nuevo", "nuevos"),
                          plural(result["updated"], "actualizado", "actualizados"),
                          plural(result["deleted"], "borrado", "borrados"),
                          plural(result["moved"], "movido", "movidos") if result["moved"] else "")
        self.sync_status.setText(f"Listo: {changes}")
        self.covers.cache.clear()
        self._refresh_panel(self._panel_id())
        existing = {c["id"] for c in col.list_all(self.con)}
        if self.engine.collection_id in existing:
            self.engine.update_tracks(col.tracks(self.con, self.engine.collection_id))
        page = self.pages.currentIndex()
        if page == PAGE_COLLECTION and self.current_collection in existing:
            self._show_collection(self.current_collection, keep_state=True)
        elif page == PAGE_SEARCH:
            self._run_search()
        elif page == PAGE_FOLDER and fo.folder(self.con, self.header_folder_id) is not None:
            self._show_folder(self.header_folder_id)
        elif page == PAGE_ALBUMS and col.artist(self.con, self.header_artist_id) is not None:
            self._go_to_artist(self.header_artist_id)
        elif page == PAGE_TRACKS and col.album(self.con, self.header_album_id) is not None:
            self._show_album(self.header_album_id)
        else:
            self._show_library()

    # ----- session -----

    def _save_session(self):
        settings = QSettings("Vostighard", "Vostighard")
        settings.setValue("last_view", self.current_collection or LIBRARY)
        t = self.engine.current
        if t is None:
            settings.remove("resume")
            return
        settings.setValue("resume/track_id", t["id"])
        settings.setValue("resume/position", float(self.engine.position_now()))
        settings.setValue("resume/collection_id", self.engine.collection_id or LIBRARY)

    def _restore_session(self):
        settings = QSettings("Vostighard", "Vostighard")
        existing = {c["id"] for c in col.list_all(self.con)}
        view = int(settings.value("last_view", LIBRARY))
        if view in existing:
            self._refresh_panel(view)
            self._show_collection(view)

        if settings.value("resume_enabled", "true") != "true":
            return
        track = col.track(self.con, int(settings.value("resume/track_id", 0)))
        if track is None:
            return
        cid = int(settings.value("resume/collection_id", LIBRARY))
        pool = col.tracks(self.con, cid) if cid in existing else []
        if all(t["id"] != track["id"] for t in pool):
            cid, pool = None, col.tracks_of_album(self.con, track["album_id"])
        track = next(t for t in pool if t["id"] == track["id"])
        self.engine.restore(track, pool, cid, float(settings.value("resume/position", 0.0)))
        self._show_paused(True)

    def closeEvent(self, event):
        self.remote_server.close()
        if self.following is not None:
            self.following.leave()   # what was playing before comes back, to be remembered
        for worker in (self.sync, self.analyzer):
            if worker is not None:
                worker.requestInterruption()
                worker.wait()
        self._save_session()
        self.covers.shutdown()
        self.engine.close()
        backup_file(self.db_path, self.backup_dir)
        write_export(self.con, Path(self.backup_dir) / "colecciones.json")
        super().closeEvent(event)


def close_on_signals(app, window):
    """Shutting down, logging out or `kill` end the app like closing its window: the session,
    a backup and the collections export are saved. Qt's loop is woken through a socket so the
    Python handler runs at once."""
    reader, writer = socket.socketpair()
    reader.setblocking(False)
    writer.setblocking(False)
    signal.set_wakeup_fd(writer.fileno())
    notifier = QSocketNotifier(reader.fileno(), QSocketNotifier.Read, app)
    notifier.activated.connect(lambda: reader.recv(64))
    for sig in (signal.SIGTERM, getattr(signal, "SIGHUP", None), signal.SIGINT):   # no SIGHUP on Windows
        if sig is None:
            continue
        signal.signal(sig, lambda *_: window.close())
    app._signal_wakeup = (reader, writer, notifier)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Vostighard")
    app.setDesktopFileName("vostighard")
    app.setStyleSheet(STYLESHEET)
    window = Window()
    window.show()
    close_on_signals(app, window)
    QTimer.singleShot(0, window._startup_tasks)
    sys.exit(app.exec())
