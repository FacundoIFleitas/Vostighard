import urllib.request
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)

from server import PORT, devices

QR_MODULE = 8   # pixels per QR square


def when(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%d/%m/%Y %H:%M") if timestamp else "nunca"


def server_running(port=PORT):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/info", timeout=1) as reply:
            return reply.status == 200
    except OSError:
        return False


def qr_pixmap(text):
    """The QR code as a pixmap, or None if python3-qrcode is missing."""
    try:
        import qrcode
    except ImportError:
        return None
    qr = qrcode.QRCode(border=3, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(text)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    image = QImage(len(matrix), len(matrix), QImage.Format_RGB32)
    image.fill(QColor("white"))
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                image.setPixelColor(x, y, QColor("black"))
    size = len(matrix) * QR_MODULE
    return QPixmap.fromImage(image.scaled(size, size, Qt.IgnoreAspectRatio, Qt.FastTransformation))


class QrDialog(QDialog):
    def __init__(self, parent, name, code):
        super().__init__(parent)
        self.setWindowTitle("Vincular celular")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Escaneá este código con la app de Vostighard en «{name}»."))
        qr = QLabel()
        qr.setAlignment(Qt.AlignCenter)
        pixmap = qr_pixmap(code)
        if pixmap is None:
            qr.setText("Para ver el código instalá python3-qrcode (sudo apt install python3-qrcode).")
        else:
            qr.setPixmap(pixmap)
        lay.addWidget(qr)
        help_ = QLabel("El código se muestra solo esta vez: es la clave del celular. No lo compartas.\n"
                       "Si cerrás esta ventana sin escanearlo, desvinculá ese celular y vinculalo de nuevo.")
        help_.setObjectName("help")
        lay.addWidget(help_)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Listo")
        buttons.rejected.connect(self.accept)
        lay.addWidget(buttons)


class PhonesDialog(QDialog):
    """Pair phones with a QR code, see them and unpair them. Changes apply at once."""

    def __init__(self, parent, con):
        super().__init__(parent)
        self.con = con
        self.setWindowTitle("Celulares")
        self.setMinimumWidth(480)
        self.list = QListWidget()
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.status = QLabel()
        self.status.setObjectName("help")
        self.status.setWordWrap(True)

        pair = QPushButton("Vincular un celular...")
        pair.setObjectName("primary")
        pair.clicked.connect(self._pair)
        self.revoke = QPushButton("Desvincular")
        self.revoke.clicked.connect(self._revoke)
        row = QHBoxLayout()
        row.addWidget(pair)
        row.addStretch(1)
        row.addWidget(self.revoke)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Cerrar")
        buttons.rejected.connect(self.accept)
        lay = QVBoxLayout(self)
        lay.addWidget(self.list, 1)
        lay.addLayout(row)
        lay.addWidget(self.status)
        lay.addWidget(buttons)
        self._refresh()

    def _refresh(self):
        self.list.clear()
        for d in devices.list_all(self.con):
            item = QListWidgetItem(f"{d['name']}   ·   vinculado {when(d['created'])}, "
                                   f"última conexión {when(d['last_seen'])}")
            item.setData(Qt.UserRole, d["id"])
            item.setData(Qt.UserRole + 1, d["name"])
            self.list.addItem(item)
        if not self.list.count():
            self.list.addItem(QListWidgetItem("Ningún celular vinculado"))
            self.list.item(0).setFlags(Qt.NoItemFlags)
        notes = []
        if not server_running():
            notes.append("El servidor para el celular no está andando: instalalo con "
                         "python -m tools.install_server.")
        notes.append("Escuchar desde el celular necesita Tailscale en la PC y en el celular, con la misma cuenta.")
        self.status.setText("\n".join(notes))
        self._update_buttons()

    def _update_buttons(self):
        item = self.list.currentItem()
        self.revoke.setEnabled(bool(self.list.selectedItems()) and item.data(Qt.UserRole) is not None)

    def _pair(self):
        url = devices.tailscale_url()
        if url is None:
            QMessageBox.warning(self, "Vincular celular",
                                "No encuentro Tailscale en esta PC: instalalo y conectalo con «sudo tailscale up».")
            return
        name, ok = QInputDialog.getText(self, "Vincular celular", "Nombre del celular:", text="Celular")
        name = name.strip()
        if not ok or not name:
            return
        token = devices.pair(self.con, name)
        self._refresh()
        QrDialog(self, name, devices.pairing_code(url, token)).exec()

    def _revoke(self):
        item = self.list.currentItem()
        device_id, name = item.data(Qt.UserRole), item.data(Qt.UserRole + 1)
        answer = QMessageBox.question(
            self, "Desvincular",
            f"«{name}» deja de poder conectarse a esta PC. Para volver a usarlo hay que vincularlo de nuevo.")
        if answer == QMessageBox.Yes:
            devices.revoke(self.con, device_id)
            self._refresh()
