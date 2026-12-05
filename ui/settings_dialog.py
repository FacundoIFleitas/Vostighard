from PySide6.QtCore import QSettings, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QVBoxLayout)


def settings():
    return QSettings("Vostighard", "Vostighard")


class SettingsDialog(QDialog):
    def __init__(self, parent, music_root, backup_dir, clear_covers):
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
        form.addRow("Copias de seguridad", backup_row)
        clear = QPushButton("Borrar caché de portadas")
        clear.setToolTip("Si cambiaste una imagen y la app sigue mostrando la anterior")
        clear.clicked.connect(lambda: (clear_covers(), clear.setText("Caché borrada"), clear.setEnabled(False)))
        form.addRow("Portadas", clear)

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
