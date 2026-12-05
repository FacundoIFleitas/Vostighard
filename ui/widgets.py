import html
import json

from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QMimeData, QPropertyAnimation, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QListWidget, QPushButton,
                               QSlider, QStyle, QTableWidget, QTreeWidget, QVBoxLayout, QWidget)

from ui.icons import icon
from ui.style import BACKGROUND, LINK, TEXT

MIME_TYPE = "application/x-vostighard-items"
DROP_HIGHLIGHT = "#3A2A1A"
FADE_MS = 140


def encode_items(refs):
    """refs: [(kind, id)] -> QMimeData."""
    mime = QMimeData()
    mime.setData(MIME_TYPE, json.dumps([[kind, item_id] for kind, item_id in refs]).encode())
    return mime


def decode_items(mime):
    if not mime.hasFormat(MIME_TYPE):
        return []
    return [(kind, item_id) for kind, item_id in json.loads(bytes(mime.data(MIME_TYPE)).decode())]


def _make_drag_source(view):
    view.setDragEnabled(True)
    view.setDragDropMode(QAbstractItemView.DragOnly)
    view.setSelectionMode(QAbstractItemView.ExtendedSelection)


class DragGrid(QListWidget):
    """Icon grid of artists or albums; dragging carries (kind, id) of the selected items."""

    def __init__(self, kind, icon_size, grid_size):
        super().__init__()
        self.kind = kind
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(icon_size)
        self.setGridSize(grid_size)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setUniformItemSizes(True)
        self.setWordWrap(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        _make_drag_source(self)   # after setMovement(Static), which turns dragging off

    def mimeTypes(self):
        return [MIME_TYPE]

    def mimeData(self, items):
        return encode_items([(self.kind, it.data(Qt.UserRole)) for it in items])


class DragTable(QTableWidget):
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


class DragTree(QTreeWidget):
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


class PanelList(QListWidget):
    """Collections panel. Right click doesn't change the selection (which would navigate).
    Accepts dropped items: on a collection, or on empty space to create a new one."""

    items_dropped = Signal(object, list)   # collection id (None = new collection), [(kind, id)]

    def __init__(self, fixed_ids):
        super().__init__()
        self.fixed_ids = set(fixed_ids)   # rows that are not collections
        self._drop_item = None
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

    def _set_drop_item(self, it):
        if self._drop_item is it:
            return
        if self._drop_item is not None:
            self._drop_item.setData(Qt.BackgroundRole, None)
        self._drop_item = it
        if it is not None:
            it.setBackground(QColor(DROP_HIGHLIGHT))

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME_TYPE):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        accepted, it = self._target(e.position().toPoint())
        self._set_drop_item(it if accepted else None)
        if accepted and e.mimeData().hasFormat(MIME_TYPE):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self._set_drop_item(None)

    def dropEvent(self, e):
        self._set_drop_item(None)
        accepted, it = self._target(e.position().toPoint())
        refs = decode_items(e.mimeData())
        if not accepted or not refs:
            e.ignore()
            return
        e.acceptProposedAction()
        self.items_dropped.emit(it.data(Qt.UserRole) if it is not None else None, refs)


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
