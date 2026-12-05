"""Widgets propios con comportamiento especial."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QListWidget, QSlider, QStyle


class PanelLista(QListWidget):
    """Lista del panel: el clic derecho no cambia la selección (no navega)."""

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            fila = self.currentRow()
            self.blockSignals(True)
            super().mousePressEvent(e)
            self.setCurrentRow(fila)
            self.blockSignals(False)
            return
        super().mousePressEvent(e)


class Deslizador(QSlider):
    """Slider que salta al punto donde se hace clic y se puede arrastrar."""

    soltado = Signal(int)

    def __init__(self, *args):
        super().__init__(*args)
        self.arrastrando = False

    def _valor(self, e):
        return QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), int(e.position().x()), self.width())

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.arrastrando = True
            self.setValue(self._valor(e))
            e.accept()

    def mouseMoveEvent(self, e):
        if self.arrastrando:
            self.setValue(self._valor(e))

    def mouseReleaseEvent(self, e):
        if self.arrastrando:
            self.arrastrando = False
            self.soltado.emit(self.value())
