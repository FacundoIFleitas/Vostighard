from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QSlider, QVBoxLayout)

from player.equalizer import BANDS, CUSTOM, FLAT, MAX_GAIN, PRESETS, band_name, preamp, preset_of

APPLY_DELAY_MS = 200


class EqualizerDialog(QDialog):
    """Live equalizer editor; emits changed(enabled, gains) a moment after each edit."""

    changed = Signal(bool, tuple)

    def __init__(self, parent, enabled, gains, bit_perfect):
        super().__init__(parent)
        self.setWindowTitle("Ecualizador")
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(APPLY_DELAY_MS)
        self.timer.timeout.connect(self._emit)

        self.enabled = QCheckBox("Activar ecualizador")
        self.enabled.setChecked(enabled)
        self.enabled.toggled.connect(self._edited)
        self.preset = QComboBox()
        self.preset.addItems(list(PRESETS) + [CUSTOM])
        self.preset.activated.connect(self._preset_chosen)
        reset = QPushButton("Restablecer")
        reset.clicked.connect(lambda: self.set_gains(FLAT))
        top = QHBoxLayout()
        top.addWidget(self.enabled)
        top.addStretch()
        top.addWidget(self.preset)
        top.addWidget(reset)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        self.sliders, self.values = [], []
        for column, freq in enumerate(BANDS):
            slider = QSlider(Qt.Vertical)
            slider.setObjectName("eq")
            slider.setRange(int(-MAX_GAIN), int(MAX_GAIN))
            slider.setPageStep(3)
            slider.setFixedSize(24, 190)
            slider.setToolTip(f"{band_name(freq)} Hz")
            slider.valueChanged.connect(self._edited)
            value = QLabel()
            value.setObjectName("help")
            value.setAlignment(Qt.AlignCenter)
            name = QLabel(band_name(freq))
            name.setAlignment(Qt.AlignCenter)
            grid.addWidget(value, 0, column)
            grid.addWidget(slider, 1, column, Qt.AlignHCenter)
            grid.addWidget(name, 2, column)
            self.sliders.append(slider)
            self.values.append(value)

        self.note = QLabel()
        self.note.setObjectName("help")
        self.note.setWordWrap(True)
        self.bit_perfect = bit_perfect

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addSpacing(6)
        lay.addLayout(grid)
        lay.addWidget(self.note)
        self.set_gains(gains, emit=False)

    def gains(self):
        return tuple(float(s.value()) for s in self.sliders)

    def set_gains(self, gains, emit=True):
        for slider, g in zip(self.sliders, gains):
            slider.blockSignals(True)
            slider.setValue(round(g))
            slider.blockSignals(False)
        self._refresh()
        if emit:
            self.timer.start()

    def set_bit_perfect(self, on):
        self.bit_perfect = on
        self._refresh()

    def _preset_chosen(self, index):
        name = self.preset.itemText(index)
        if name in PRESETS:
            self.set_gains(PRESETS[name])
            if not self.enabled.isChecked() and name != "Plano":
                self.enabled.setChecked(True)

    def _edited(self, *_args):
        self._refresh()
        self.timer.start()

    def _refresh(self):
        gains = self.gains()
        for label, g in zip(self.values, gains):
            label.setText(f"{g:+.0f}" if g else "0")
        self.preset.setCurrentText(preset_of(gains))
        active = self.enabled.isChecked()
        for slider in self.sliders:
            slider.setEnabled(active)
        if self.bit_perfect:
            text = "En pausa mientras Bit-perfect esté activo: el modo bit-perfect no modifica la señal."
        elif active and preamp(gains):
            text = (f"Preamplificación: {preamp(gains):.0f} dB, para que las bandas subidas no saturen "
                    "(por eso suena un poco más bajo).")
        else:
            text = "Ecualizar modifica la señal: la reproducción deja de ser bit-perfect."
        self.note.setText(text)

    def _emit(self):
        self.changed.emit(self.enabled.isChecked(), self.gains())
