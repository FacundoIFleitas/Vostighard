import json

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QSlider, QStyle, QTableWidget, QTreeWidget

MIME_TYPE = "application/x-vostighard-items"
DROP_HIGHLIGHT = "#3A2A1A"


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

    def __init__(self, library_id):
        super().__init__()
        self.library_id = library_id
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
        if it is not None and it.data(Qt.UserRole) == self.library_id:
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
