import html
import json

from PySide6.QtCore import (QAbstractAnimation, QEasingCurve, QEvent, QMimeData, QObject, QPoint, QPropertyAnimation,
                            QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QDrag, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QApplication, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QListWidget,
                               QPushButton, QSlider, QStyle, QTableWidget, QTreeWidget, QVBoxLayout, QWidget)

from core.library_order import initial
from ui.icons import icon
from ui.style import BACKGROUND, LINK, MUTED, ORANGE, TEXT

MIME_TYPE = "application/x-vostighard-items"
FADE_MS = 140
GLOW_MS = 140
FLASH_MS = 800
NEW_COLLECTION = "new"
KIND_NAMES = {"artist": ("Artista", "artistas"), "album": ("Álbum", "álbumes"), "track": ("Tema", "temas")}
CARD_W, CARD_H, CARD_COVER, CARD_OFFSET = 250, 60, 44, 14
FOLDER_ROLE = Qt.UserRole + 3   # grid items that are artist folders
EDGE_PX = 70          # dragging this close to the top or bottom scrolls the grid
EDGE_MAX_STEP = 22    # pixels per tick at the very edge
EDGE_TICK_MS = 16


def encode_items(refs):
    """refs: [(kind, id)] -> QMimeData."""
    mime = QMimeData()
    mime.setData(MIME_TYPE, json.dumps([[kind, item_id] for kind, item_id in refs]).encode())
    return mime


def decode_items(mime):
    if not mime.hasFormat(MIME_TYPE):
        return []
    return [(kind, item_id) for kind, item_id in json.loads(bytes(mime.data(MIME_TYPE)).decode())]


def describe(refs):
    kinds = {kind for kind, _ in refs}
    if len(refs) == 1:
        return KIND_NAMES[refs[0][0]][0]
    if len(kinds) == 1:
        return f"{len(refs)} {KIND_NAMES[kinds.pop()][1]}"
    return f"{len(refs)} elementos"


def _orange(alpha):
    color = QColor(ORANGE)
    color.setAlpha(max(0, min(255, int(alpha))))
    return color


def drag_card(pixmap, title, subtitle, count, ratio=1.0):
    """Translucent card shown under the cursor while dragging: cover, name and how many.
    It starts CARD_OFFSET px right of and below the cursor, so it doesn't hide the target."""
    width, height = CARD_OFFSET + CARD_W + 8, CARD_OFFSET + CARD_H + 8
    out = QPixmap(int(width * ratio), int(height * ratio))
    out.setDevicePixelRatio(ratio)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setOpacity(0.9)
    base = p.font()
    card = QRectF(CARD_OFFSET + 0.5, CARD_OFFSET + 0.5, CARD_W, CARD_H)
    if count > 1:   # a pile
        p.setPen(QPen(QColor("#3A3A42"), 1))
        p.setBrush(QColor("#202026"))
        p.drawRoundedRect(card.translated(6, 6), 8, 8)
    p.setPen(QPen(_orange(200), 1.2))
    p.setBrush(QColor("#26262D"))
    p.drawRoundedRect(card, 8, 8)

    cover = QRectF(card.left() + 8, card.top() + 8, CARD_COVER, CARD_COVER)
    if pixmap is not None and not pixmap.isNull():
        p.drawPixmap(cover, fit_cover(pixmap, round(CARD_COVER * ratio)), QRectF())
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0F0F12"))
        p.drawRoundedRect(cover, 4, 4)
        note = QFont(base)
        note.setPointSizeF(base.pointSizeF() * 1.8)
        p.setFont(note)
        p.setPen(QColor(ORANGE))
        p.drawText(cover, Qt.AlignCenter, "♪")

    left = cover.right() + 10
    width = card.right() - left - (34 if count > 1 else 10)
    bold = QFont(base)
    bold.setBold(True)
    p.setFont(bold)
    p.setPen(QColor(TEXT))
    p.drawText(QRectF(left, card.top() + 10, width, 22), Qt.AlignLeft | Qt.AlignVCenter,
               QFontMetrics(bold).elidedText(title, Qt.ElideRight, int(width)))
    p.setFont(base)
    p.setPen(QColor(MUTED))
    p.drawText(QRectF(left, card.top() + 30, width, 20), Qt.AlignLeft | Qt.AlignVCenter, subtitle)

    if count > 1:
        badge = QRectF(card.right() - 30, card.top() + (CARD_H - 22) / 2, 22, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ORANGE))
        p.drawEllipse(badge)
        p.setFont(bold)
        p.setPen(QColor(BACKGROUND))
        p.drawText(badge, Qt.AlignCenter, str(count) if count < 100 else "99+")
    p.end()
    return out


WHEEL_STEP_PX = 100       # one notch of the mouse wheel
WHEEL_GLIDE_MS = 300


class SmoothWheel(QObject):
    """Application-wide: lists, grids and tables scroll by pixels, and a notch of the mouse wheel
    moves a fixed distance with a short glide instead of jumping whole rows. Touchpads, which
    already send pixels, are left alone."""

    def __init__(self, parent):
        super().__init__(parent)
        for view in parent.findChildren(QAbstractItemView):
            self.by_pixels(view)
        QApplication.instance().installEventFilter(self)

    @staticmethod
    def by_pixels(view):
        view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        view.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Polish and isinstance(obj, QAbstractItemView):
            self.by_pixels(obj)
            return False
        if e.type() != QEvent.Wheel or not e.pixelDelta().isNull() or e.modifiers() & Qt.ControlModifier:
            return False
        area = obj.parent()
        if not isinstance(area, QAbstractScrollArea) or obj is not area.viewport():
            return False
        notches = e.angleDelta().y() / 120
        bar = area.verticalScrollBar()
        if not notches or bar.maximum() <= bar.minimum():
            return False
        return self.glide(bar, notches)

    def glide(self, bar, notches):
        glide = bar.findChild(QVariantAnimation, "glide")
        if glide is None:
            glide = QVariantAnimation(bar, objectName="glide", duration=WHEEL_GLIDE_MS,
                                      easingCurve=QEasingCurve.OutCubic)
            glide.valueChanged.connect(lambda v: bar.setValue(round(v)))
        running = glide.state() == QAbstractAnimation.Running
        start = glide.endValue() if running else bar.value()
        target = max(bar.minimum(), min(bar.maximum(), start - notches * WHEEL_STEP_PX))
        if target == start and not running:
            return False   # at the edge: let it reach whatever contains this view
        glide.stop()
        glide.setStartValue(float(bar.value()))
        glide.setEndValue(float(target))
        glide.start()
        return True


class DragGhost(QObject):
    """Shows the drag card inside the window, following the cursor. The platform drag
    image is not shown on GNOME/Wayland, so it is drawn here instead, everywhere."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.label = QLabel(window)
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.label.setStyleSheet("background: transparent;")
        self.label.hide()
        self.active = False
        window.setAcceptDrops(True)   # so drag moves arrive anywhere in the window
        QApplication.instance().installEventFilter(self)

    def start(self, card):
        self.label.setPixmap(card)
        self.label.resize(card.deviceIndependentSize().toSize())
        self.active = True

    def stop(self):
        self.active = False
        self.label.hide()

    def eventFilter(self, obj, e):
        kind = e.type()
        if not self.active or kind not in (QEvent.DragEnter, QEvent.DragMove, QEvent.DragLeave, QEvent.Drop):
            return False
        if not isinstance(obj, QWidget) or obj.window() is not self.window:
            return False
        if kind in (QEvent.DragEnter, QEvent.DragMove):
            self.label.move(obj.mapTo(self.window, e.position().toPoint()))
            self.label.show()
            self.label.raise_()
            if obj is self.window:   # empty parts of the window: follow, but no drop here
                if kind == QEvent.DragEnter:
                    e.acceptProposedAction()
                else:
                    e.ignore()
                return True
        elif kind == QEvent.DragLeave:
            self.label.hide()   # shown again by the next widget's enter, if still inside
        return obj is self.window


class DragPreview:
    """Mixin for the drag sources: drags show a card of what is being dragged."""

    def drag_preview(self, items):
        """(cover pixmap or None, title) of the first dragged item."""
        return None, ""

    def startDrag(self, actions):
        items = self.selectedItems()
        if not items:
            return
        mime = self.mimeData(items)
        refs = decode_items(mime)
        if not refs:
            return
        pixmap, title = self.drag_preview(items)
        card = drag_card(pixmap, title, describe(refs), len(refs), self.devicePixelRatioF())
        ghost = getattr(self.window(), "drag_ghost", None)
        drag = QDrag(self)
        drag.setMimeData(mime)
        if ghost is not None:
            ghost.start(card)
            blank = QPixmap(1, 1)
            blank.fill(Qt.transparent)
            drag.setPixmap(blank)   # the ghost draws it; avoid a second card where the platform shows it
        else:
            drag.setPixmap(card)
            drag.setHotSpot(QPoint(0, 0))
        try:
            drag.exec(Qt.CopyAction)
        finally:
            if ghost is not None:
                ghost.stop()


class Toast(QLabel):
    """Short notice that fades in above the player bar and fades out by itself."""

    SHOW_MS = 2600

    def __init__(self, window, bottom_margin):
        super().__init__(window)
        self.setObjectName("toast")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.bottom_margin = bottom_margin
        self.effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.effect)
        self.animation = QPropertyAnimation(self.effect, b"opacity", self)
        self.animation.finished.connect(lambda: self.effect.opacity() == 0 and self.hide())
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self._fade(0.0, 400))
        self.hide()

    def show_text(self, text):
        self.setText(text)
        self.adjustSize()
        parent = self.parentWidget()
        self.move((parent.width() - self.width()) // 2, parent.height() - self.bottom_margin - self.height())
        self.show()
        self.raise_()
        self._fade(1.0, 160)
        self.timer.start(self.SHOW_MS)

    def _fade(self, end, ms):
        self.animation.stop()
        self.animation.setDuration(ms)
        self.animation.setStartValue(self.effect.opacity() if self.isVisible() else 0.0)
        self.animation.setEndValue(end)
        self.animation.start()


def _icon_pixmap(icon_):
    if icon_.isNull():
        return None
    sizes = icon_.availableSizes()
    return icon_.pixmap(max(sizes, key=lambda s: s.width()) if sizes else QSize(CARD_COVER * 2, CARD_COVER * 2))


def _make_drag_source(view):
    view.setDragEnabled(True)
    view.setDragDropMode(QAbstractItemView.DragOnly)
    view.setSelectionMode(QAbstractItemView.ExtendedSelection)


def first_visible(view):
    """The first item whose cell shows at the top of a list or grid (cells have margins,
    so a single point may fall between them)."""
    for i in range(view.count()):
        it = view.item(i)
        if not it.isHidden() and view.visualItemRect(it).bottom() > 0:
            return it
    return None


class DragGrid(DragPreview, QListWidget):
    """Icon grid of artists or albums; dragging carries (kind, id) of the selected items.
    expand(item) may give the refs of an item that stands for several (a folder).
    With accepts(target, sources) set, items of the grid can be dropped on another item
    of the same grid: the target lights up and dropped_on(target, sources) is emitted."""

    dropped_on = Signal(object, list)
    zoomed = Signal(int)   # +1 bigger, -1 smaller: Ctrl + mouse wheel

    def __init__(self, kind, icon_size, grid_size):
        super().__init__()
        self.kind = kind
        self.expand = None
        self.accepts = None
        self.glow_item = None
        self.glow = 0.0
        self.animation = QVariantAnimation(self)
        self.animation.valueChanged.connect(self._set_glow)
        self.edge_step = 0
        self.drag_pos = None
        self.edge_timer = QTimer(self)
        self.edge_timer.setInterval(EDGE_TICK_MS)
        self.edge_timer.timeout.connect(self._edge_scroll)
        self.zoom_delta = 0
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(icon_size)
        self.setGridSize(grid_size)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setUniformItemSizes(True)
        self.setWordWrap(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        _make_drag_source(self)   # after setMovement(Static), which turns dragging off

    def set_cover_size(self, size):
        """Icons of size x size, keeping the first visible item at the top."""
        first = first_visible(self)
        self.setIconSize(QSize(size, size))
        self.setGridSize(QSize(size + 28, size + 52))
        if first is not None:
            self.scrollToItem(first, QAbstractItemView.PositionAtTop)

    def wheelEvent(self, e):
        if not e.modifiers() & Qt.ControlModifier:
            super().wheelEvent(e)
            return
        e.accept()
        self.zoom_delta += e.angleDelta().y()
        while abs(self.zoom_delta) >= 120:
            step = 1 if self.zoom_delta > 0 else -1
            self.zoom_delta -= step * 120
            self.zoomed.emit(step)

    def accept_drops_on_items(self, accepts):
        self.accepts = accepts
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)

    def mimeTypes(self):
        return [MIME_TYPE]

    def mimeData(self, items):
        refs = []
        for it in items:
            for ref in (self.expand(it) if self.expand else None) or [(self.kind, it.data(Qt.UserRole))]:
                if ref not in refs:
                    refs.append(ref)
        return encode_items(refs)

    def _drop_target(self, e):
        if self.accepts is None or e.source() is not self:
            return None
        return self._target_at(e.position().toPoint())

    def _target_at(self, pos):
        it = self.itemAt(pos)
        sources = self.selectedItems()
        if it is None or it in sources or not self.accepts(it, sources):
            return None
        return it

    def _set_glow(self, value):
        self.glow = value
        self.viewport().update()

    def _glow_on(self, it):
        if it is self.glow_item:
            return
        self.glow_item = it
        self.animation.stop()
        self.animation.setKeyValues([])
        if it is None:
            self._set_glow(0.0)
            return
        self.animation.setDuration(GLOW_MS)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.start()

    def flash(self, it):
        """Brief light on an item, to show where something went."""
        self.glow_item = it
        self.animation.stop()
        self.animation.setKeyValues([])
        self.animation.setDuration(FLASH_MS)
        self.animation.setStartValue(0.0)
        self.animation.setKeyValueAt(0.2, 1.0)
        self.animation.setEndValue(0.0)
        self.animation.start()

    def dragEnterEvent(self, e):
        if self.accepts is not None and e.source() is self:
            e.acceptProposedAction()
        else:
            e.ignore()

    def _follow_edges(self, pos):
        """Near the top or bottom edge the grid keeps scrolling, faster the closer to it,
        so a folder far up can be reached while dragging (Qt's own auto-scroll needs its
        dragMoveEvent, which this grid replaces)."""
        self.drag_pos = pos
        height = self.viewport().height()
        margin = min(EDGE_PX, height // 4)
        if pos.y() < margin:
            depth = (margin - pos.y()) / margin
            self.edge_step = -max(1, round(EDGE_MAX_STEP * depth * depth))
        elif pos.y() > height - margin:
            depth = (pos.y() - (height - margin)) / margin
            self.edge_step = max(1, round(EDGE_MAX_STEP * depth * depth))
        else:
            self.edge_step = 0
        if self.edge_step and not self.edge_timer.isActive():
            self.edge_timer.start()
        elif not self.edge_step:
            self.edge_timer.stop()

    def _stop_edges(self):
        self.edge_timer.stop()
        self.edge_step = 0
        self.drag_pos = None

    def _edge_scroll(self):
        bar = self.verticalScrollBar()
        before = bar.value()
        bar.setValue(before + self.edge_step)
        if bar.value() == before:
            self.edge_timer.stop()
            return
        if self.drag_pos is not None and self.accepts is not None:
            self._glow_on(self._target_at(self.drag_pos))

    def dragMoveEvent(self, e):
        if e.source() is self:
            self._follow_edges(e.position().toPoint())
        it = self._drop_target(e)
        self._glow_on(it)
        if it is not None:
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self._stop_edges()
        self._glow_on(None)

    def dropEvent(self, e):
        self._stop_edges()
        it = self._drop_target(e)
        self._glow_on(None)
        if it is None:
            e.ignore()
            return
        e.setDropAction(Qt.IgnoreAction)   # nothing moves in the grid; the owner rebuilds it
        e.accept()
        sources = self.selectedItems()
        target = (it.data(Qt.UserRole), it.data(FOLDER_ROLE))
        dropped = [(s.data(Qt.UserRole), s.data(FOLDER_ROLE)) for s in sources]
        QTimer.singleShot(0, lambda: self.dropped_on.emit(target, dropped))

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.glow_item is None or not self.glow:
            return
        try:
            rect = QRectF(self.visualItemRect(self.glow_item))
        except RuntimeError:   # the item was deleted when the grid was rebuilt
            self.glow_item = None
            return
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(_orange(255 * self.glow), 2))
        p.setBrush(_orange(60 * self.glow))
        p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 8, 8)
        p.end()

    def drag_preview(self, items):
        return _icon_pixmap(items[0].icon()), items[0].text().split("\n")[0]


class LetterBar(QWidget):
    """A-Z beside a grid sorted by name: a click (or dragging along it) jumps to the letter,
    and so does hovering a letter while dragging something from the grid, to drop it far away.
    ▲ goes to the top, where the folders are. A letter takes the first artist rather than a
    folder that starts with it."""

    LETTERS = ["▲", "#"] + [chr(c) for c in range(ord("A"), ord("Z") + 1)]

    def __init__(self, grid):
        super().__init__()
        self.grid = grid
        self.targets = None
        self.hovered = None
        self.setFixedWidth(24)
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Saltar a una letra (también arrastrando un artista)")
        grid.verticalScrollBar().valueChanged.connect(self.update)
        model = grid.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset, model.layoutChanged):
            signal.connect(self._forget)

    def _forget(self, *_):
        self.targets = None
        self.update()

    def _targets(self):
        """{letter: row}; rows rather than items, which the grid deletes when it is rebuilt."""
        if self.targets is None:
            self.targets, folders = {}, {}
            for row in range(self.grid.count()):
                it = self.grid.item(row)
                found = folders if it.data(FOLDER_ROLE) else self.targets
                found.setdefault(initial(it.text()), row)
            for letter, row in folders.items():
                self.targets.setdefault(letter, row)
        return self.targets

    def _letter_at(self, y):
        row = int(y * len(self.LETTERS) / max(1, self.height()))
        return self.LETTERS[min(max(row, 0), len(self.LETTERS) - 1)]

    def jump(self, letter):
        if letter == "▲":
            self.grid.verticalScrollBar().setValue(0)
            return
        targets = self._targets()
        for candidate in self.LETTERS[self.LETTERS.index(letter):]:
            if candidate in targets:
                self.grid.scrollToItem(self.grid.item(targets[candidate]), QAbstractItemView.PositionAtTop)
                return
        self.grid.verticalScrollBar().setValue(self.grid.verticalScrollBar().maximum())

    def _current(self):
        it = first_visible(self.grid)
        if it is None or self.grid.verticalScrollBar().value() == 0:
            return "▲"
        top = self.grid.visualItemRect(it).top()
        row = self.grid.row(it)
        while row + 1 < self.grid.count() and self.grid.visualItemRect(self.grid.item(row + 1)).top() == top:
            row += 1   # the top row's last item: a jump puts the letter's first artist in that row
        it = self.grid.item(row)
        return "▲" if it.data(FOLDER_ROLE) else initial(it.text())

    def mousePressEvent(self, e):
        self.jump(self._letter_at(e.position().y()))

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self.jump(self._letter_at(e.position().y()))

    def dragEnterEvent(self, e):
        if e.source() is self.grid:
            e.accept()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        letter = self._letter_at(e.position().y())
        if letter != self.hovered:
            self.hovered = letter
            self.jump(letter)
            self.update()
        e.accept()

    def dragLeaveEvent(self, e):
        self.hovered = None
        self.update()

    def dropEvent(self, e):
        self.hovered = None
        self.update()
        e.ignore()

    def paintEvent(self, e):
        p = QPainter(self)
        font = QFont(self.font())
        font.setPixelSize(max(8, min(12, self.height() // len(self.LETTERS) - 2)))
        font.setBold(True)
        p.setFont(font)
        targets, current = self._targets(), self._current()
        step = self.height() / len(self.LETTERS)
        for i, letter in enumerate(self.LETTERS):
            rect = QRectF(0, i * step, self.width(), step)
            if letter == self.hovered:
                p.fillRect(rect.adjusted(2, 0, -2, 0), _orange(60))
            color = ORANGE if letter == current else TEXT if letter == "▲" or letter in targets else "#4A4740"
            p.setPen(QColor(color))
            p.drawText(rect, Qt.AlignCenter, letter)
        p.end()


class DragTable(DragPreview, QTableWidget):
    """Track table; track_id_at(row) gives the track id of a row."""

    def __init__(self, rows, columns, track_id_at):
        super().__init__(rows, columns)
        self.track_id_at = track_id_at
        _make_drag_source(self)

    def mimeTypes(self):
        return [MIME_TYPE]

    def mimeData(self, items):
        rows = sorted({it.row() for it in items})
        return encode_items([("track", self.track_id_at(row)) for row in rows])

    def drag_preview(self, items):
        title = self.item(min(it.row() for it in items), 1)
        return None, title.text() if title is not None else ""


class DragTree(DragPreview, QTreeWidget):
    """Collection tree; each item stores (kind, id, is_top) in column 0."""

    def __init__(self):
        super().__init__()
        _make_drag_source(self)

    def mimeTypes(self):
        return [MIME_TYPE]

    def mimeData(self, items):
        refs = []
        for it in items:
            ref = tuple(it.data(0, Qt.UserRole)[:2])
            if ref not in refs:
                refs.append(ref)
        return encode_items(refs)

    def drag_preview(self, items):
        return _icon_pixmap(items[0].icon(0)), items[0].text(0)


class PanelList(QListWidget):
    """Collections panel. Right click doesn't change the selection (which would navigate).
    Accepts dropped items: on a collection, or on empty space to create a new one. While
    dragging, the collection under the cursor lights up and the empty space shows a hint."""

    items_dropped = Signal(object, list)   # collection id (None = new collection), [(kind, id)]

    def __init__(self, fixed_ids):
        super().__init__()
        self.fixed_ids = set(fixed_ids)   # rows that are not collections
        self.dragging = False
        self.glow_target = None           # collection id, NEW_COLLECTION or None
        self.glow = 0.0
        self.animation = QVariantAnimation(self)
        self.animation.valueChanged.connect(self._set_glow)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            row = self.currentRow()
            self.blockSignals(True)
            super().mousePressEvent(e)
            self.setCurrentRow(row)
            self.blockSignals(False)
            return
        super().mousePressEvent(e)

    def _target(self, pos):
        """(accepted, collection item or None)."""
        it = self.itemAt(pos)
        if it is not None and (it.data(Qt.UserRole) is None or it.data(Qt.UserRole) in self.fixed_ids):
            return False, None
        return True, it

    def _item_of(self, collection_id):
        for i in range(self.count()):
            if self.item(i).data(Qt.UserRole) == collection_id:
                return self.item(i)
        return None

    def _new_area(self):
        """Empty space below the last row, where a drop creates a collection."""
        top = self.visualItemRect(self.item(self.count() - 1)).bottom() + 8 if self.count() else 0
        area = QRectF(self.viewport().rect()).adjusted(6, 0, -6, -6)
        area.setTop(max(top, 0))
        return area if area.height() >= 40 else None

    def _set_glow(self, value):
        self.glow = value
        self.viewport().update()

    def _animate(self, start, end, ms, keys=()):
        self.animation.stop()
        self.animation.setKeyValues([])
        self.animation.setDuration(ms)
        self.animation.setStartValue(start)
        for at, value in keys:
            self.animation.setKeyValueAt(at, value)
        self.animation.setEndValue(end)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        self.animation.start()

    def _glow_on(self, target):
        if target == self.glow_target:
            return
        self.glow_target = target
        if target is None:
            self.animation.stop()
            self._set_glow(0.0)
        else:
            self._animate(0.0, 1.0, GLOW_MS)

    def flash(self, collection_id):
        """Brief light on a collection, to show where something went."""
        self.glow_target = collection_id
        self._animate(0.0, 0.0, FLASH_MS, keys=[(0.2, 1.0)])

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME_TYPE):
            self.dragging = True
            self.viewport().update()
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        accepted, it = self._target(e.position().toPoint())
        if not accepted:
            self._glow_on(None)
        else:
            self._glow_on(it.data(Qt.UserRole) if it is not None else NEW_COLLECTION)
        if accepted and e.mimeData().hasFormat(MIME_TYPE):
            e.acceptProposedAction()
        else:
            e.ignore()

    def _drag_ended(self):
        self.dragging = False
        self._glow_on(None)

    def dragLeaveEvent(self, e):
        self._drag_ended()

    def dropEvent(self, e):
        self._drag_ended()
        accepted, it = self._target(e.position().toPoint())
        refs = decode_items(e.mimeData())
        if not accepted or not refs:
            e.ignore()
            return
        e.acceptProposedAction()
        target = it.data(Qt.UserRole) if it is not None else None
        # after the drag has ended, so any question doesn't freeze the drag on screen
        QTimer.singleShot(0, lambda: self.items_dropped.emit(target, refs))

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.dragging and not self.glow:
            return
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        area = self._new_area()
        if self.dragging and area is not None:
            strength = self.glow if self.glow_target == NEW_COLLECTION else 0.0
            pen = QPen(_orange(110 + 145 * strength), 1.3, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(_orange(45 * strength))
            p.drawRoundedRect(area.adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
            p.drawText(area.adjusted(10, 6, -10, -6), Qt.AlignCenter | Qt.TextWordWrap,
                       "Soltá acá para crear una colección nueva")
        it = self._item_of(self.glow_target) if self.glow_target not in (None, NEW_COLLECTION) else None
        if it is not None and self.glow > 0:
            p.setPen(QPen(_orange(255 * self.glow), 1.5))
            p.setBrush(_orange(70 * self.glow))
            p.drawRoundedRect(QRectF(self.visualItemRect(it)).adjusted(1.5, 1.5, -1.5, -1.5), 5, 5)
        p.end()


class SeekSlider(QSlider):
    """Jumps to the clicked position and reports the value when released."""

    released_at = Signal(int)

    def __init__(self, *args):
        super().__init__(*args)
        self.dragging = False

    def _value_at(self, e):
        return QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), int(e.position().x()), self.width())

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.dragging = True
            self.setValue(self._value_at(e))
            e.accept()

    def mouseMoveEvent(self, e):
        if self.dragging:
            self.setValue(self._value_at(e))

    def mouseReleaseEvent(self, e):
        if self.dragging:
            self.dragging = False
            self.released_at.emit(self.value())


def fit_cover(pm, size, background="#0F0F12"):
    """The whole image inside a size x size square, with dark bands if it isn't square."""
    out = QPixmap(size, size)
    out.fill(QColor(background))
    if pm is not None and not pm.isNull():
        scaled = pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p = QPainter(out)
        p.drawPixmap((size - scaled.width()) // 2, (size - scaled.height()) // 2, scaled)
        p.end()
    return out


class PageHeader(QWidget):
    """Page title with an optional back button, cover, subtitle (may hold links) and actions."""

    link_activated = Signal(str)

    def __init__(self, cover_size=0, back_text=None):
        super().__init__()
        self.cover_size = cover_size
        self.back = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 10)
        outer.setSpacing(6)
        if back_text:
            self.back = QPushButton(back_text)
            self.back.setObjectName("back")
            self.back.setCursor(Qt.PointingHandCursor)
            self.back.setFocusPolicy(Qt.NoFocus)
            outer.addWidget(self.back, 0, Qt.AlignLeft)

        row = QHBoxLayout()
        row.setSpacing(18)
        self.cover = None
        if cover_size:
            self.cover = QLabel()
            self.cover.setFixedSize(cover_size, cover_size)
            self.set_cover(None)
            row.addWidget(self.cover)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        texts.addStretch()
        self.title = QLabel()
        self.title.setObjectName("title")
        self.title.setMinimumWidth(1)
        self.title.setTextFormat(Qt.PlainText)
        self.subtitle = QLabel()
        self.subtitle.setObjectName("subtitle")
        self.subtitle.setTextFormat(Qt.RichText)
        self.subtitle.linkActivated.connect(self.link_activated)
        texts.addWidget(self.title)
        texts.addWidget(self.subtitle)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        self.actions.setContentsMargins(0, 6, 0, 0)
        self.actions.addStretch()
        texts.addLayout(self.actions)
        texts.addStretch()
        row.addLayout(texts, 1)
        outer.addLayout(row)

    def add_action(self, text, icon_name, primary=False):
        button = QPushButton(text)
        button.setObjectName("primary" if primary else "secondary")
        button.setIcon(icon(icon_name, BACKGROUND if primary else TEXT, 16))
        button.setIconSize(QSize(16, 16))
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)
        self.actions.insertWidget(self.actions.count() - 1, button)
        return button

    def set_text(self, title, subtitle=""):
        self.title.setText(title)
        self.title.setToolTip(title)
        self.subtitle.setText(subtitle)
        self.subtitle.setVisible(bool(subtitle))

    def set_cover(self, pm):
        if self.cover is not None:
            self.cover.setPixmap(fit_cover(pm, self.cover_size, "#26262D" if pm is None else "#0F0F12"))


def link(href, text):
    return f'<a href="{href}" style="color:{LINK}; text-decoration:none">{html.escape(text)}</a>'


def fade_in(widget):
    """Short fade when a page appears; the effect is removed afterwards so it costs nothing later."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", effect)
    animation.setDuration(FADE_MS)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    animation.finished.connect(lambda: widget.graphicsEffect() is effect and widget.setGraphicsEffect(None))
    animation.start(QAbstractAnimation.DeleteWhenStopped)


def flash_button(button, ms=700):
    """Orange glow on a button that fades out."""
    animation = QVariantAnimation(button)
    animation.setDuration(ms)
    animation.setStartValue(0.0)
    animation.setKeyValueAt(0.15, 1.0)
    animation.setEndValue(0.0)
    animation.valueChanged.connect(lambda v: button.setStyleSheet(
        f"background: rgba(217, 130, 43, {int(110 * v)}); border-radius: 4px;"))
    animation.finished.connect(lambda: button.setStyleSheet(""))
    animation.start(QAbstractAnimation.DeleteWhenStopped)


def float_badge(anchor, text, rise=26, ms=1000):
    """A small orange label that rises from above a widget and fades away."""
    window = anchor.window()
    badge = QLabel(text, window)
    badge.setObjectName("badge")
    badge.setAttribute(Qt.WA_TransparentForMouseEvents)
    badge.adjustSize()
    top_center = anchor.mapTo(window, QPoint(anchor.width() // 2, 0))
    start = QPoint(top_center.x() - badge.width() // 2, top_center.y() - badge.height() + 4)
    badge.move(start)
    effect = QGraphicsOpacityEffect(badge)
    badge.setGraphicsEffect(effect)
    badge.show()
    badge.raise_()
    animation = QVariantAnimation(badge)
    animation.setDuration(ms)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.OutCubic)

    def step(t):
        badge.move(start.x(), start.y() - int(rise * t))
        effect.setOpacity(min(1.0, 4 * t) if t < 0.6 else max(0.0, (1 - t) / 0.4))

    animation.valueChanged.connect(step)
    animation.finished.connect(badge.deleteLater)
    animation.start(QAbstractAnimation.DeleteWhenStopped)
    return badge


class QueueList(QListWidget):
    """Queue panel list. Rows inside movable_rows (a range) can be dragged to reorder them;
    emits moved(source_row, target_row) and leaves rebuilding the list to the owner."""

    moved = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.movable_rows = range(0)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDropIndicatorShown(True)

    def _target_row(self, pos):
        """Row the dragged item would take, or None outside the movable block."""
        rows = self.movable_rows
        index = self.indexAt(pos)
        if not index.isValid():
            return None
        row = index.row()
        if row not in rows:
            return None
        return row

    def startDrag(self, actions):
        if self.currentRow() in self.movable_rows:
            super().startDrag(actions)

    def dragMoveEvent(self, e):
        super().dragMoveEvent(e)
        if e.source() is not self or self._target_row(e.position().toPoint()) is None:
            e.ignore()

    def dropEvent(self, e):
        target = self._target_row(e.position().toPoint())
        source = self.currentRow()
        e.setDropAction(Qt.IgnoreAction)   # the owner rebuilds the list from the new order
        e.accept()
        if target is not None and source in self.movable_rows and target != source:
            self.moved.emit(source, target)
