from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QListWidget, QSlider, QStyle


class PanelList(QListWidget):
    """Right click opens the context menu without changing the selection (which would navigate)."""

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            row = self.currentRow()
            self.blockSignals(True)
            super().mousePressEvent(e)
            self.setCurrentRow(row)
            self.blockSignals(False)
            return
        super().mousePressEvent(e)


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
