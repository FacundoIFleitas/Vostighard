from PySide6.QtCore import QSettings, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QVBoxLayout)

from ui.phones_dialog import PhonesDialog


def settings():
    return QSettings("Vostighard", "Vostighard")


class SettingsDialog(QDialog):
    def __init__(self, parent, music_root, backup_dir, clear_covers, con):
        super().__init__(parent)
        self.setWindowTitle("Configuración")
        self.setMinimumWidth(560)
        s = settings()

        self.folder = QLineEdit(str(music_root or ""))
        self.folder.setReadOnly(True)
        choose = QPushButton("Elegir...")
        choose.clicked.connect(self._choose_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(choose)
        folder_help = QLabel("Cada carpeta dentro de ella es un artista, y cada subcarpeta un álbum.")
        folder_help.setObjectName("help")

        self.sync_on_start = QCheckBox("Buscar cambios en la carpeta al abrir la app")
        self.sync_on_start.setChecked(s.value("sync_on_start", "false") == "true")
        self.resume = QCheckBox("Al abrir, retomar el último tema donde quedó")
        self.resume.setChecked(s.value("resume_enabled", "true") == "true")

        self.fade = QCheckBox("Suavizar al pausar y reanudar")
        self.fade.setChecked(s.value("fade_pause", "true") == "true")
        fade_help = QLabel("El volumen baja en 0,3 s al pausar y sube en 0,5 s al reanudar. Con Bit-perfect también: "
                           "solo cambia ese momento, después la señal sigue intacta.")
        fade_help.setObjectName("help")
        fade_help.setWordWrap(True)

        self.normalization = QComboBox()
        for text, key in (("No", "off"), ("Por tema", "track"), ("Por álbum", "album")):
            self.normalization.addItem(text, key)
        self.normalization.setCurrentIndex(max(0, self.normalization.findData(s.value("normalization", "off"))))
        normalization_help = QLabel(
            "Iguala el volumen entre temas y discos. «Por álbum» respeta las diferencias dentro de cada disco.\n"
            "La primera vez mide toda la biblioteca en segundo plano. Modifica la señal: Bit-perfect lo pausa.")
        normalization_help.setObjectName("help")
        normalization_help.setWordWrap(True)

        backups = QLabel(str(backup_dir))
        backups.setObjectName("help")
        open_backups = QPushButton("Abrir carpeta")
        open_backups.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(backup_dir))))
        backup_row = QHBoxLayout()
        backup_row.addWidget(backups, 1)
        backup_row.addWidget(open_backups)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.addRow("Carpeta de música", folder_row)
        form.addRow("", folder_help)
        form.addRow("", self.sync_on_start)
        form.addRow("", self.resume)
        form.addRow("", self.fade)
        form.addRow("", fade_help)
        form.addRow("Normalizar volumen", self.normalization)
        form.addRow("", normalization_help)
        form.addRow("Copias de seguridad", backup_row)
        clear = QPushButton("Borrar caché de portadas")
        clear.setToolTip("Si cambiaste una imagen y la app sigue mostrando la anterior")
        clear.clicked.connect(lambda: (clear_covers(), clear.setText("Caché borrada"), clear.setEnabled(False)))
        form.addRow("Portadas", clear)
        phones = QPushButton("Vincular y administrar...")
        phones.clicked.connect(lambda: PhonesDialog(self, con).exec())
        form.addRow("Celulares", phones)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Guardar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addSpacing(8)
        lay.addWidget(buttons)

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Carpeta de música", self.folder.text())
        if folder:
            self.folder.setText(folder)

    def save(self):
        s = settings()
        s.setValue("music_root", self.folder.text())
        s.setValue("sync_on_start", "true" if self.sync_on_start.isChecked() else "false")
        s.setValue("resume_enabled", "true" if self.resume.isChecked() else "false")
        s.setValue("normalization", self.normalization.currentData())
        s.setValue("fade_pause", "true" if self.fade.isChecked() else "false")
