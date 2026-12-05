"""Panel de cola: lo que sonó, lo que suena y lo que viene."""
import html

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QDockWidget, QLabel, QListWidget, QListWidgetItem, QMenu, QVBoxLayout, QWidget

from ui.estilo import NARANJA


class ColaMixin:
    """Métodos de la ventana que manejan el panel de cola."""

    def _crear_cola(self):
        self.cola_filas = []
        self.cola_estados = []
        self.dock = QDockWidget("Cola", self)
        self.dock.setFeatures(QDockWidget.DockWidgetClosable)

        self.lista_cola = QListWidget()
        self.lista_cola.setObjectName("cola")
        self.lista_cola.itemDoubleClicked.connect(self._saltar_cola)
        self.lista_cola.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista_cola.customContextMenuRequested.connect(self._menu_cola)

        self.dock.setWidget(self.lista_cola)
        self.dock.setMinimumWidth(320)
        self.addDockWidget(Qt.RightDockWidgetArea, self.dock)
        self.dock.hide()

        self.b_cola.toggled.connect(self.dock.setVisible)
        self.dock.visibilityChanged.connect(self.b_cola.setChecked)
        self.dock.visibilityChanged.connect(
            lambda visible: self._refrescar_cola() if visible else None)
        self.motor.tema_cambiado.connect(lambda _t: self._refrescar_cola())
        self.combo_modo.currentIndexChanged.connect(lambda _i: self._refrescar_cola())
        self.motor.cola_cambiada.connect(self._refrescar_cola)

    ALTO_FILA_COLA = 48

    def _refrescar_cola(self):
        titulo, filas = self.motor.cola()
        self.dock.setWindowTitle(titulo)
        self.cola_filas = [t for t, _e in filas]
        self.cola_estados = [e for _t, e in filas]
        self.lista_cola.clear()
        fila_actual = -1
        for i, (t, estado) in enumerate(filas):
            it = QListWidgetItem()
            if estado == "encabezado":
                it.setFlags(Qt.NoItemFlags)
                lbl = QLabel(html.escape(t))
                lbl.setStyleSheet("color: #8F8A80; font-size: 11px; font-weight: bold; "
                                  "padding: 8px 8px 0 8px;")
                lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
                it.setSizeHint(QSize(0, 30))
                self.lista_cola.addItem(it)
                self.lista_cola.setItemWidget(it, lbl)
                continue
            it.setToolTip(f"{t['titulo']} — {t['artista']} ({t['album']})")
            w = self._fila_cola(t, estado)
            it.setSizeHint(QSize(0, self.ALTO_FILA_COLA))
            self.lista_cola.addItem(it)
            self.lista_cola.setItemWidget(it, w)
            if estado == "actual":
                fila_actual = i
        if fila_actual >= 0:
            self.lista_cola.scrollToItem(self.lista_cola.item(fila_actual))

    def _fila_cola(self, t, estado):
        color_titulo = NARANJA if estado == "actual" else "#8F8A80" if estado == "pasado" else "#E6E1D8"
        color_link = "#C9A27A"
        w = QWidget()
        w.setContextMenuPolicy(Qt.NoContextMenu)  # el clic derecho llega a la lista
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(2)

        titulo = QLabel(html.escape(t["titulo"]))
        titulo.setStyleSheet(f"color: {color_titulo}; font-size: 13px; font-weight: bold;")
        titulo.setMinimumWidth(1)  # un título largo no ensancha el panel
        titulo.setContextMenuPolicy(Qt.NoContextMenu)
        titulo.setAttribute(Qt.WA_TransparentForMouseEvents)

        sub = QLabel(
            f'<a href="a:{t["artist_id"]}" style="color:{color_link}; text-decoration:none">'
            f'{html.escape(t["artista"])}</a>'
            f' <span style="color:#6E6A62">·</span> '
            f'<a href="d:{t["album_id"]}" style="color:#8F8A80; text-decoration:none">'
            f'{html.escape(t["album"])}</a>')
        sub.setStyleSheet("font-size: 11px;")
        sub.setTextFormat(Qt.RichText)
        sub.setMinimumWidth(1)
        sub.setContextMenuPolicy(Qt.NoContextMenu)
        sub.linkActivated.connect(self._link_cola)

        lay.addWidget(titulo)
        lay.addWidget(sub)
        return w

    def _link_cola(self, enlace):
        tipo, _, num = enlace.partition(":")
        if tipo == "a":
            self._ir_artista(int(num))
        elif tipo == "d":
            self._ir_album(int(num))

    def _saltar_cola(self, item):
        fila = self.lista_cola.row(item)
        if not 0 <= fila < len(self.cola_filas):
            return
        estado = self.cola_estados[fila]
        if estado == "encabezado":
            return
        self.motor.ir_a(self.cola_filas[fila], de_cola=(estado == "cola"))

    def _menu_cola(self, pos):
        item = self.lista_cola.itemAt(pos)
        if item is None:
            return
        fila = self.lista_cola.row(item)
        if not 0 <= fila < len(self.cola_filas):
            return
        estado = self.cola_estados[fila]
        if estado == "encabezado":
            return
        t = self.cola_filas[fila]
        menu = QMenu(self)
        a_play = menu.addAction("▶ Reproducir este tema")
        a_sig = menu.addAction("⏭ Reproducir a continuación")
        a_cola = menu.addAction("＋ Agregar a la cola")
        a_quitar = menu.addAction("Quitar de la cola") if estado == "cola" else None
        menu.addSeparator()
        a_artista = menu.addAction("Ir al artista")
        a_album = menu.addAction("Ir al álbum")
        elegido = menu.exec(self.lista_cola.viewport().mapToGlobal(pos))
        if elegido is None:
            return
        if elegido is a_play:
            self.motor.ir_a(t, de_cola=(estado == "cola"))
        elif elegido is a_sig:
            self.motor.a_continuacion([t])
        elif elegido is a_cola:
            self.motor.agregar_a_cola([t])
        elif elegido is a_quitar:
            self.motor.quitar_de_cola(t)
        elif elegido is a_artista:
            self._ir_artista(t["artist_id"])
        elif elegido is a_album:
            self._ir_album(t["album_id"])
