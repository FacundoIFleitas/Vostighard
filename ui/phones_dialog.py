import sys
import urllib.request
from datetime import datetime

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QRadioButton, QVBoxLayout)

from server import PORT, devices, publish

QR_MODULE = 8   # pixels per QR square


def when(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%d/%m/%Y %H:%M") if timestamp else "nunca"


WINDOWS = sys.platform == "win32"
NO_TAILSCALE = ("No encuentro Tailscale en esta PC: instalalo desde tailscale.com/download e iniciá sesión."
                if WINDOWS else "No encuentro Tailscale en esta PC: instalalo y conectalo con «sudo tailscale up».")
PERMISSION_HINT = "" if WINDOWS else "\nSi es un permiso: sudo tailscale set --operator=$USER"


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


class PairDialog(QDialog):
    """Name of the phone, and whether it is a guest's."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Vincular celular")
        self.name = QLineEdit("Celular")
        self.name.selectAll()
        self.guest = QCheckBox("Invitado: solo escucha")
        self.guest.setChecked(True)
        help_ = QLabel("Un invitado no suma escuchas ni cambia el aleatorio de tus colecciones, no las edita "
                       "y no maneja esta PC.\nDestildalo solo para tus propios celulares.")
        help_.setObjectName("help")
        help_.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow("Nombre", self.name)
        form.addRow("", self.guest)
        form.addRow("", help_)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Mostrar código")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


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
        self.start_server = QPushButton("Iniciar el servidor (y con cada inicio de Windows)")
        self.start_server.clicked.connect(self._start_server)
        self.start_server.hide()

        pair = QPushButton("Vincular un celular...")
        pair.setObjectName("primary")
        pair.clicked.connect(self._pair)
        self.revoke = QPushButton("Desvincular")
        self.revoke.clicked.connect(self._revoke)
        self.guest = QPushButton()
        self.guest.clicked.connect(self._toggle_guest)
        row = QHBoxLayout()
        row.addWidget(pair)
        row.addStretch(1)
        row.addWidget(self.guest)
        row.addWidget(self.revoke)

        self.easy = QRadioButton("Fácil: cualquier celular con el código se conecta por internet")
        self.private = QRadioButton("Privada: solo celulares con Tailscale en tu cuenta (más segura)")
        self.modes = QButtonGroup(self)
        self.modes.addButton(self.easy)
        self.modes.addButton(self.private)
        self.modes.buttonClicked.connect(self._change_connection)
        self.connection = QLabel()
        self.connection.setObjectName("help")
        self.connection.setWordWrap(True)
        self.connection.setOpenExternalLinks(True)
        self.connection.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.process = None

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Cerrar")
        buttons.rejected.connect(self.accept)
        lay = QVBoxLayout(self)
        lay.addWidget(self.list, 1)
        lay.addLayout(row)
        title = QLabel("Conexión")
        title.setObjectName("section")
        lay.addWidget(title)
        lay.addWidget(self.easy)
        lay.addWidget(self.private)
        lay.addWidget(self.connection)
        lay.addWidget(self.status)
        lay.addWidget(self.start_server)
        lay.addWidget(buttons)
        self._refresh()
        self._show_connection(publish.status())

    def _show_connection(self, mode, note=None):
        for button in (self.easy, self.private):
            button.setEnabled(self.process is None)
        self.easy.setChecked(mode == publish.EASY)
        self.private.setChecked(mode == publish.PRIVATE)
        if note:
            self.connection.setText(note)
        elif mode == publish.EASY:
            self.connection.setText("Para conectar un celular alcanza con la app y el código. "
                                    "Nadie entra sin el código de un celular vinculado.")
        elif mode == publish.PRIVATE:
            self.connection.setText("Cada celular necesita Tailscale, con tu cuenta o con esta PC compartida.")
        else:
            self.connection.setText("Tailscale no está publicando el servidor: elegí una de las dos.")

    def _change_connection(self, button):
        if self.process is not None:
            return
        steps = publish.commands(publish.EASY if button is self.easy else publish.PRIVATE, publish.status())
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self._show_connection(None, "Cambiando la conexión…")
        output = []

        def read():
            output.append(bytes(self.process.readAll()).decode(errors="replace"))
            link = publish.CONSENT_LINK.search("".join(output))
            if link:
                self.connection.setText(
                    f'Tailscale pide permiso una sola vez para publicar por internet: <a href="{link.group()}">'
                    "abrí este enlace</a> y aceptá. Esto sigue solo cuando termines.")

        def finished(code, _status):
            if code == 0 and steps:
                start()
                return
            self.process = None
            failed = None if code == 0 else ("No se pudo cambiar: " + "".join(output).strip()[-300:]
                                             + PERMISSION_HINT)
            self._show_connection(publish.status(), failed)

        def start():
            command = steps.pop(0)
            self.process.start(command[0], command[1:])

        self.process.readyRead.connect(read)
        self.process.finished.connect(finished)
        self.process.errorOccurred.connect(
            lambda error: error == QProcess.FailedToStart and finished(1, None))
        start()

    def done(self, result):
        if self.process is not None:
            self.process.finished.disconnect()
            self.process.kill()
            self.process.waitForFinished(1000)
            self.process = None
        super().done(result)

    def _refresh(self):
        self.list.clear()
        for d in devices.list_all(self.con):
            kind = "invitado   ·   " if d["guest"] else ""
            item = QListWidgetItem(f"{d['name']}   ·   {kind}vinculado {when(d['created'])}, "
                                   f"última conexión {when(d['last_seen'])}")
            item.setData(Qt.UserRole, d["id"])
            item.setData(Qt.UserRole + 1, d["name"])
            item.setData(Qt.UserRole + 2, bool(d["guest"]))
            self.list.addItem(item)
        if not self.list.count():
            self.list.addItem(QListWidgetItem("Ningún celular vinculado"))
            self.list.item(0).setFlags(Qt.NoItemFlags)
        running = server_running()
        if running:
            self.status.setText("")
        elif WINDOWS:
            self.status.setText("El servidor para el celular no está andando.")
        else:
            self.status.setText("El servidor para el celular no está andando: instalalo con "
                                "python -m tools.install_server.")
        self.start_server.setVisible(WINDOWS and not running)
        self._update_buttons()

    def _start_server(self):
        from tools.install_server import start_windows_server
        try:
            start_windows_server()
        except OSError as e:
            self.status.setText(f"No pude iniciar el servidor: {e}")
            return
        self.start_server.setEnabled(False)
        self.status.setText("Iniciando el servidor...")
        QTimer.singleShot(3000, self._server_started)

    def _server_started(self):
        self.start_server.setEnabled(True)
        self._refresh()

    def _update_buttons(self):
        item = self.list.currentItem()
        chosen = bool(self.list.selectedItems()) and item.data(Qt.UserRole) is not None
        self.revoke.setEnabled(chosen)
        self.guest.setEnabled(chosen)
        self.guest.setText("Hacer propio" if chosen and item.data(Qt.UserRole + 2) else "Hacer invitado")

    def _toggle_guest(self):
        item = self.list.currentItem()
        devices.set_guest(self.con, item.data(Qt.UserRole), not item.data(Qt.UserRole + 2))
        row = self.list.currentRow()
        self._refresh()
        self.list.setCurrentRow(row)

    def _pair(self):
        url = devices.tailscale_url()
        if url is None:
            QMessageBox.warning(self, "Vincular celular", NO_TAILSCALE)
            return
        dialog = PairDialog(self)
        name = dialog.name.text().strip() if dialog.exec() == QDialog.Accepted else ""
        if not name:
            return
        token = devices.pair(self.con, name, guest=dialog.guest.isChecked())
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
