import sqlite3
import sys
import html

try:
    from player.mpris import Mpris
except ImportError:
    Mpris = None


from PySide6.QtCore import QObject, QRect, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal, QSettings
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPixmap, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QSplitter, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QTreeWidget, QTreeWidgetItem,
                               QComboBox, QSlider, QStyle, QDockWidget, QCheckBox)

from core import colecciones as col
from core.database import conectar
from core.portadas import imagen_album, imagen_artista
from player.motor import Motor

TAM = 180
FONDO = "#16161A"
NARANJA = "#D9822B"

ESTILO = f"""
QMainWindow, QSplitter, QStackedWidget, QWidget#pagina {{ background: {FONDO}; }}
QLabel {{ color: #E6E1D8; }}
QLabel#titulo {{ font-size: 20px; font-weight: bold; }}
QListWidget {{ background: transparent; color: #E6E1D8; border: none; outline: none; }}
QListWidget#panel {{ background: #1C1C21; }}
QListWidget::item {{ padding: 6px; }}
QListWidget::item:hover {{ background: #26262D; }}
QListWidget::item:selected {{ background: #3A2A1A; color: {NARANJA}; }}
QPushButton {{ background: #26262D; color: #E6E1D8; border: none; padding: 8px 12px; border-radius: 4px; }}
QPushButton:hover {{ background: #3A2A1A; color: {NARANJA}; }}
QTableWidget {{ background: transparent; color: #E6E1D8; border: none; gridline-color: transparent;
               alternate-background-color: #1A1A1F; selection-background-color: #3A2A1A;
               selection-color: {NARANJA}; }}
QHeaderView::section {{ background: {FONDO}; color: #8F8A80; border: none; padding: 6px; }}
QTreeWidget {{ background: transparent; color: #E6E1D8; border: none; outline: none;
              alternate-background-color: #1A1A1F; }}
QTreeWidget::item {{ padding: 4px; }}
QTreeWidget::item:hover {{ background: #26262D; }}
QTreeWidget::item:selected {{ background: #3A2A1A; color: {NARANJA}; }}
QWidget#barra {{ background: #1C1C21; border-top: 1px solid #2A2A30; }}
QLabel#np_titulo {{ font-size: 14px; font-weight: bold; }}
QLabel#np_sub, QLabel#tiempo {{ color: #8F8A80; }}
QPushButton#ctl {{ background: transparent; font-size: 15px; padding: 6px 10px; }}
QPushButton#play {{ background: {NARANJA}; color: #16161A; font-size: 15px; border-radius: 18px;
                   min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px; padding: 0; }}
QPushButton#play:hover {{ background: #E8963F; color: #16161A; }}
QSlider::groove:horizontal {{ height: 4px; background: #333; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {NARANJA}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: #E6E1D8; width: 12px; margin: -4px 0; border-radius: 6px; }}
QComboBox {{ background: #26262D; color: #E6E1D8; border: none; padding: 6px 10px; border-radius: 4px; }}
QComboBox QAbstractItemView {{ background: #1C1C21; color: #E6E1D8;
                              selection-background-color: #3A2A1A; selection-color: {NARANJA}; }}
                              
QDockWidget {{ color: #8F8A80; }}
QDockWidget::title {{ background: #1C1C21; padding: 8px; }}
QListWidget#cola {{ background: #1C1C21; }}
QCheckBox {{ color: #8F8A80; padding: 6px 8px; }}
QMenu {{ background: #1C1C21; color: #E6E1D8; border: 1px solid #333; }}
QMenu::item:selected {{ background: #3A2A1A; color: {NARANJA}; }}
"""


def fmt_duracion(seg):
    if not seg:
        return ""
    m, s = divmod(int(seg), 60)
    return f"{m}:{s:02d}"


# ---------- carga de portadas en segundo plano ----------

class _Senales(QObject):
    listo = Signal(str, QImage)


class _Tarea(QRunnable):
    def __init__(self, clave, resolver, senales):
        super().__init__()
        self.clave, self.resolver, self.senales = clave, resolver, senales

    def run(self):
        img = QImage()
        try:
            ruta = self.resolver()
            if ruta:
                img = QImage(str(ruta))
                if not img.isNull():
                    img = img.scaled(TAM, TAM, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    lienzo = QImage(TAM, TAM, QImage.Format_ARGB32)
                    lienzo.fill(QColor("#1C1C21"))
                    p = QPainter(lienzo)
                    p.drawImage((TAM - img.width()) // 2, (TAM - img.height()) // 2, img)
                    p.end()
                    img = lienzo
        except Exception:
            img = QImage()
        self.senales.listo.emit(self.clave, img)


class Portadas(QObject):
    """Busca y carga imágenes en hilos aparte, con caché en memoria."""

    def __init__(self):
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(4)
        self.cache = {}
        self.pendientes = {}
        self.senales = _Senales()
        self.senales.listo.connect(self._llego)

    def pedir(self, clave, resolver, callback):
        if clave in self.cache:
            try:
                callback(self.cache[clave])
            except RuntimeError:
                pass
            return
        if clave in self.pendientes:
            self.pendientes[clave].append(callback)
            return
        self.pendientes[clave] = [callback]
        self.pool.start(_Tarea(clave, resolver, self.senales))

    def _llego(self, clave, imagen):
        pm = None if imagen.isNull() else QPixmap.fromImage(imagen)
        self.cache[clave] = pm
        for cb in self.pendientes.pop(clave, []):
            try:
                cb(pm)  # pm es None si no hay imagen
            except RuntimeError:
                pass  # el ítem ya no existe (se cambió de vista)


def _resolver_artista(fila):
    r = imagen_artista(fila["ruta"])
    return r[1] if r and r[0] != "incrustada" else None


def _resolver_album(fila):
    return imagen_album(fila["ruta"])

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

# ---------- ventana ----------

class Ventana(QMainWindow):
    def __init__(self):
        super().__init__()
        self.con = conectar()
        self.portadas = Portadas()
        self.contexto = None   # ("coleccion", id) cuando se ve una colección
        self.volver = None     # función del botón "Volver" de la vista de temas
        self.coleccion_actual = None
        self._ph = {}          # caché de recuadros con nombre

        vacio = QPixmap(TAM, TAM)
        vacio.fill(QColor("#26262D"))
        self.vacio = QIcon(vacio)

        # panel izquierdo
        self.panel = PanelLista()
        self.panel.setObjectName("panel")
        self.panel.itemDoubleClicked.connect(self._doble_panel)
        self.panel.currentItemChanged.connect(self._cambio_panel)
        self.panel.setContextMenuPolicy(Qt.CustomContextMenu)
        self.panel.customContextMenuRequested.connect(self._menu_coleccion)
        boton_nueva = QPushButton("+ Nueva colección")
        boton_nueva.clicked.connect(self._nueva_coleccion)
        izq = QWidget()
        izq.setMinimumWidth(190)
        izq.setMaximumWidth(280)
        lay = QVBoxLayout(izq)
        lay.setContentsMargins(0, 0, 0, 8)
        lay.addWidget(self.panel)
        lay.addWidget(boton_nueva)

        # página 0: artistas
        self.grilla_artistas = self._grilla()
        self.grilla_artistas.itemDoubleClicked.connect(self._abrir_artista)
        self.grilla_artistas.customContextMenuRequested.connect(
            lambda pos: self._menu_agregar(self.grilla_artistas, pos, "artist"))
        p0 = self._pagina(QLabel("Artistas"), None, self.grilla_artistas)

        # página 1: álbumes de un artista
        self.titulo_artista = QLabel()
        volver_lib = QPushButton("← Biblioteca")
        volver_lib.clicked.connect(self._mostrar_biblioteca)
        self.grilla_albumes = self._grilla()
        self.grilla_albumes.itemDoubleClicked.connect(self._abrir_album)
        self.grilla_albumes.customContextMenuRequested.connect(
            lambda pos: self._menu_agregar(self.grilla_albumes, pos, "album"))
        p1 = self._pagina(self.titulo_artista, volver_lib, self.grilla_albumes)

        # página 2: lista de temas
        self.titulo_temas = QLabel()
        self.boton_volver = QPushButton("← Volver")
        self.boton_volver.clicked.connect(lambda: self.volver and self.volver())
        self.tabla = QTableWidget(0, 5)
        self.tabla.setHorizontalHeaderLabels(["#", "Título", "Artista", "Álbum", "Duración"])
        self.tabla.verticalHeader().hide()
        self.tabla.setShowGrid(False)
        self.tabla.setAlternatingRowColors(True)
        self.tabla.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabla.cellClicked.connect(
            lambda f, c: QTimer.singleShot(0, lambda: self._clic_tabla(f, c)))
        self.tabla.cellDoubleClicked.connect(self._doble_tabla)
        self.tabla.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabla.customContextMenuRequested.connect(self._menu_tabla)
        cab = self.tabla.horizontalHeader()
        cab.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        cab.setSectionResizeMode(1, QHeaderView.Stretch)
        cab.setSectionResizeMode(2, QHeaderView.Stretch)
        cab.setSectionResizeMode(3, QHeaderView.Stretch)
        cab.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        p2 = self._pagina(self.titulo_temas, self.boton_volver, self.tabla)

        # página 3: colección como árbol
        self.titulo_coleccion = QLabel()
        self.arbol = QTreeWidget()
        self.arbol.setHeaderLabels(["Título", "Artista", "Álbum", "Duración"])
        self.arbol.setAlternatingRowColors(True)
        self.arbol.setUniformRowHeights(True)
        self.arbol.setContextMenuPolicy(Qt.CustomContextMenu)
        self.arbol.customContextMenuRequested.connect(self._menu_arbol)
        self.arbol.itemClicked.connect(
            lambda it, c: QTimer.singleShot(0, lambda: self._clic_arbol(it, c)))
        cab_arbol = self.arbol.header()
        cab_arbol.setSectionResizeMode(0, QHeaderView.Stretch)
        cab_arbol.setSectionResizeMode(1, QHeaderView.Stretch)
        cab_arbol.setSectionResizeMode(2, QHeaderView.Stretch)
        cab_arbol.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        p3 = self._pagina(self.titulo_coleccion, None, self.arbol)
        self.arbol.setExpandsOnDoubleClick(False)
        self.arbol.itemDoubleClicked.connect(self._doble_arbol)

        self.pila = QStackedWidget()
        for p in (p0, p1, p2, p3):
            self.pila.addWidget(p)

        split = QSplitter()
        split.addWidget(izq)
        split.addWidget(self.pila)
        split.setStretchFactor(1, 1)
        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(split, 1)
        v.addWidget(self._crear_barra())
        self._crear_atajos()
        self._crear_cola()
        self.setCentralWidget(central)
        self.setWindowTitle("Vostighard")
        self.resize(1280, 780)

        self._refrescar_panel(0)
        self._mostrar_biblioteca()

    # ----- construcción -----

    def _grilla(self):
        g = QListWidget()
        g.setViewMode(QListWidget.IconMode)
        g.setIconSize(QSize(TAM, TAM))
        g.setGridSize(QSize(TAM + 28, TAM + 84))
        g.setResizeMode(QListWidget.Adjust)
        g.setMovement(QListWidget.Static)
        g.setUniformItemSizes(True)
        g.setWordWrap(True)
        g.setContextMenuPolicy(Qt.CustomContextMenu)
        return g

    def _pagina(self, titulo, boton, contenido):
        w = QWidget()
        w.setObjectName("pagina")
        lay = QVBoxLayout(w)
        cab = QHBoxLayout()
        titulo.setObjectName("titulo")
        if boton:
            cab.addWidget(boton)
        cab.addWidget(titulo)
        cab.addStretch()
        lay.addLayout(cab)
        lay.addWidget(contenido)
        return w

    def _llenar(self, grilla, filas, clave, texto, resolver):
        grilla.clear()
        for f in filas:
            t = texto(f)
            it = QListWidgetItem(self.vacio, t)
            it.setData(Qt.UserRole, f["id"])
            it.setToolTip(t)
            grilla.addItem(it)
            self.portadas.pedir(
                f"{clave}:{f['id']}",
                lambda f=f: resolver(f),
                lambda pm, it=it, t=t: it.setIcon(
                    QIcon(pm) if pm is not None else self._placeholder(t)),
            )

    def _placeholder(self, texto):
        """Recuadro con el nombre, para lo que no tiene imagen."""
        if texto in self._ph:
            return self._ph[texto]
        tonos = ["#2A2420", "#242A2A", "#262230", "#2A2226", "#222A22", "#2A2A22"]
        pm = QPixmap(TAM, TAM)
        pm.fill(QColor(tonos[sum(map(ord, texto)) % len(tonos)]))
        p = QPainter(pm)
        fuente = QFont()
        fuente.setPointSize(15)
        fuente.setBold(True)
        p.setFont(fuente)
        p.setPen(QColor(NARANJA))
        p.drawText(QRect(12, 12, TAM - 24, TAM - 24), Qt.AlignCenter | Qt.TextWordWrap, texto)
        p.end()
        icono = QIcon(pm)
        self._ph[texto] = icono
        return icono

    # ----- panel de colecciones -----

    def _id_panel(self):
        it = self.panel.currentItem()
        return it.data(Qt.UserRole) if it else 0

    def _refrescar_panel(self, seleccion_id):
        self.panel.blockSignals(True)
        self.panel.clear()
        lib = QListWidgetItem("Biblioteca")
        lib.setData(Qt.UserRole, 0)
        self.panel.addItem(lib)
        for c in col.listar(self.con):
            it = QListWidgetItem(c["nombre"])
            it.setData(Qt.UserRole, c["id"])
            self.panel.addItem(it)
        for i in range(self.panel.count()):
            if self.panel.item(i).data(Qt.UserRole) == seleccion_id:
                self.panel.setCurrentRow(i)
        self.panel.blockSignals(False)

    def _cambio_panel(self, actual, _anterior):
        if actual is None:
            return
        cid = actual.data(Qt.UserRole)
        if cid == 0:
            self._mostrar_biblioteca()
        else:
            self._mostrar_coleccion(cid)

    def _nueva_coleccion(self):
        nombre, ok = QInputDialog.getText(self, "Nueva colección", "Nombre:")
        nombre = nombre.strip()
        if not ok or not nombre:
            return None
        cid = col.crear(self.con, nombre)
        self._refrescar_panel(self._id_panel())
        return cid

    def _menu_coleccion(self, pos):
        it = self.panel.itemAt(pos)
        if it is None or it.data(Qt.UserRole) == 0:
            return
        cid = it.data(Qt.UserRole)
        nombre = it.text()
        menu = QMenu(self)
        a_play = menu.addAction("▶ Reproducir")
        a_sig = menu.addAction("⏭ Reproducir a continuación")
        a_cola = menu.addAction("＋ Agregar a la cola")
        menu.addSeparator()
        a_ren = menu.addAction("Renombrar...")
        a_bor = menu.addAction("Borrar")
        elegido = menu.exec(self.panel.viewport().mapToGlobal(pos))
        if elegido is None:
            return
        if elegido is a_play:
            self._reproducir_coleccion(cid)
        elif elegido is a_sig or elegido is a_cola:
            self._encolar("coleccion", cid, elegido is a_sig)
        elif elegido is a_ren:
            nuevo, ok = QInputDialog.getText(self, "Renombrar", "Nuevo nombre:", text=nombre)
            nuevo = nuevo.strip()
            if ok and nuevo:
                try:
                    col.renombrar(self.con, cid, nuevo)
                except sqlite3.IntegrityError:
                    QMessageBox.warning(self, "Vostighard", "Ya existe una colección con ese nombre.")
                self._refrescar_panel(self._id_panel())
        elif elegido is a_bor:
            r = QMessageBox.question(self, "Borrar", f"¿Borrar la colección '{nombre}'?")
            if r == QMessageBox.Yes:
                abierta = self._id_panel()
                col.borrar(self.con, cid)
                if abierta == cid:
                    self._refrescar_panel(0)
                    self._mostrar_biblioteca()
                else:
                    self._refrescar_panel(abierta)

    # ----- clic derecho: agregar a colección -----

    def _menu_agregar(self, grilla, pos, tipo):
        item = grilla.itemAt(pos)
        if item is None:
            return
        item_id = item.data(Qt.UserRole)
        menu = QMenu(self)
        a_play = menu.addAction("▶ Reproducir ahora")
        a_sig = menu.addAction("⏭ Reproducir a continuación")
        a_cola = menu.addAction("＋ Agregar a la cola")
        menu.addSeparator()
        sub = menu.addMenu("Agregar a colección")
        for c in col.listar(self.con):
            sub.addAction(c["nombre"]).setData(c["id"])
        sub.addSeparator()
        nueva = sub.addAction("Nueva colección...")
        elegido = menu.exec(grilla.viewport().mapToGlobal(pos))
        if elegido is None:
            return
        if elegido is a_play:
            pool = self._temas_de(tipo, item_id)
            if pool:
                self.motor.reproducir(pool[0], pool, None)
            return
        if elegido is a_sig or elegido is a_cola:
            self._encolar(tipo, item_id, elegido is a_sig)
            return
        self._agregar_a_coleccion(tipo, item_id, None if elegido is nueva else elegido.data(),
                                  elegido is nueva)

    def _agregar_a_coleccion(self, tipo, item_id, cid, crear):
        if crear:
            cid = self._nueva_coleccion()
        if cid is None:
            return
        col.agregar(self.con, cid, tipo, item_id)
        self._refrescar_panel(self._id_panel())
        if self.contexto == ("coleccion", cid):
            self._mostrar_coleccion(cid)

    # ----- vistas -----

    def _mostrar_biblioteca(self):
        self.contexto = None
        filas = self.con.execute(
            "SELECT id, nombre, ruta FROM artists ORDER BY nombre COLLATE NOCASE").fetchall()
        self._llenar(self.grilla_artistas, filas, "artista",
                     lambda f: f["nombre"], _resolver_artista)
        self.pila.setCurrentIndex(0)

    def _seleccionar_biblioteca(self):
        self.panel.blockSignals(True)
        self.panel.setCurrentRow(0)  # la fila 0 es "Biblioteca"
        self.panel.blockSignals(False)

    def _abrir_artista(self, item):
        self._ir_artista(item.data(Qt.UserRole))

    def _ir_artista(self, aid):
        fila = self.con.execute("SELECT nombre FROM artists WHERE id = ?", (aid,)).fetchone()
        self._seleccionar_biblioteca()
        self.contexto = None
        self.titulo_artista.setText(fila["nombre"])
        self.artista_actual = (aid, fila["nombre"])
        filas = col.albumes_de_artista(self.con, aid)
        self._llenar(self.grilla_albumes, filas, "album",
                     lambda f: f"{f['anio']} · {f['titulo']}" if f["anio"] else f["titulo"],
                     _resolver_album)
        self.pila.setCurrentIndex(1)

    def _abrir_album(self, item):
        self._mostrar_album(item.data(Qt.UserRole))

    def _mostrar_album(self, album_id):
        fila = self.con.execute("SELECT titulo FROM albums WHERE id = ?", (album_id,)).fetchone()
        self.contexto = None
        self._mostrar_temas(f"{self.artista_actual[1]} — {fila['titulo']}",
                            col.temas_de_album(self.con, album_id),
                            lambda: self.pila.setCurrentIndex(1), "← Álbumes")

    def _ir_album(self, album_id):
        fila = self.con.execute("SELECT artist_id FROM albums WHERE id = ?", (album_id,)).fetchone()
        self._ir_artista(fila["artist_id"])
        self._mostrar_album(album_id)

    def _clic_tabla(self, fila, columna):
        if columna not in (2, 3):
            return
        item = self.tabla.item(fila, columna)
        dato = item.data(Qt.UserRole) if item else None
        if dato is None:
            return
        if columna == 2:
            self._ir_artista(dato)
        else:
            self._ir_album(dato)

    def _mostrar_coleccion(self, cid):
        nombre = self.con.execute(
            "SELECT nombre FROM collections WHERE id = ?", (cid,)).fetchone()["nombre"]
        self.contexto = ("coleccion", cid)
        self.coleccion_actual = cid
        n = len(col.temas(self.con, cid))
        self.titulo_coleccion.setText(f"{nombre}  ({n} temas)")

        artistas, albumes, temas = col.items_coleccion(self.con, cid)
        self.arbol.clear()

        for a in artistas:
            lista = col.albumes_de_artista(self.con, a["id"])
            it = QTreeWidgetItem([a["nombre"], "", f"{len(lista)} álbumes", ""])
            it.setData(0, Qt.UserRole, ("artist", a["id"], True))
            total = 0
            for al in lista:
                hijo, seg = self._item_album(
                    al["id"], a["id"], a["nombre"], al["titulo"], al["anio"])
                it.addChild(hijo)
                total += seg
            it.setText(3, fmt_duracion(total))
            self.arbol.addTopLevelItem(it)

        for al in albumes:
            it, _seg = self._item_album(
                al["id"], al["artist_id"], al["artista"], al["titulo"], al["anio"], top=True)
            self.arbol.addTopLevelItem(it)

        for t in temas:
            self.arbol.addTopLevelItem(self._item_tema(t, top=True))

        self.pila.setCurrentIndex(3)

    def _item_tema(self, f, top=False):
        it = QTreeWidgetItem([f["titulo"], f["artista"], f["album"], fmt_duracion(f["duracion"])])
        it.setData(0, Qt.UserRole, ("track", f["id"], top))
        it.setData(1, Qt.UserRole, f["artist_id"])
        it.setData(2, Qt.UserRole, f["album_id"])
        it.setForeground(1, QColor("#C9A27A"))
        it.setForeground(2, QColor("#C9A27A"))
        return it

    def _item_album(self, album_id, artist_id, artista, titulo, anio, top=False):
        temas = col.temas_de_album(self.con, album_id)
        seg = sum(t["duracion"] or 0 for t in temas)
        nombre = f"{anio} · {titulo}" if anio else titulo
        it = QTreeWidgetItem([nombre, artista, f"{len(temas)} temas", fmt_duracion(seg)])
        it.setData(0, Qt.UserRole, ("album", album_id, top))
        it.setData(1, Qt.UserRole, artist_id)
        it.setForeground(1, QColor("#C9A27A"))
        for t in temas:
            it.addChild(self._item_tema(t))
        return it, seg

    def _clic_arbol(self, item, columna):
        if columna not in (1, 2):
            return
        dato = item.data(columna, Qt.UserRole)
        if dato is None:
            return
        if columna == 1:
            self._ir_artista(dato)
        else:
            self._ir_album(dato)

    def _menu_arbol(self, pos):
        item = self.arbol.itemAt(pos)
        if item is None:
            return
        tipo, iid, es_top = item.data(0, Qt.UserRole)
        if tipo == "artist":
            aid, alid = iid, None
        elif tipo == "album":
            aid, alid = item.data(1, Qt.UserRole), iid
        else:
            aid, alid = item.data(1, Qt.UserRole), item.data(2, Qt.UserRole)

        menu = QMenu(self)
        a_artista = menu.addAction("Ir al artista")
        a_album = menu.addAction("Ir al álbum") if alid is not None else None
        a_quitar = None
        if es_top:
            menu.addSeparator()
            a_quitar = menu.addAction("Quitar de la colección")

        elegido = menu.exec(self.arbol.viewport().mapToGlobal(pos))
        if elegido is None:
            return
        if elegido is a_artista:
            self._ir_artista(aid)
        elif elegido is a_album:
            self._ir_album(alid)
        elif elegido is a_quitar:
            cid = self.coleccion_actual
            col.quitar(self.con, cid, tipo, iid)
            self._refrescar_panel(cid)
            self._mostrar_coleccion(cid)

    # ----- barra de reproducción -----

    def _crear_barra(self):
        ajustes = QSettings("Vostighard", "Vostighard")
        self.motor = Motor(self.con)
        self.cover_id = None
        self.cover_vacio = QPixmap(60, 60)
        self.cover_vacio.fill(QColor("#26262D"))

        barra = QWidget()
        barra.setObjectName("barra")
        barra.setFixedHeight(88)
        lay = QHBoxLayout(barra)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(16)

        # izquierda: portada y títulos
        self.np_cover = QLabel()
        self.np_cover.setFixedSize(60, 60)
        self.np_cover.setPixmap(self.cover_vacio)
        self.np_titulo = QLabel("Nada sonando")
        self.np_titulo.setObjectName("np_titulo")
        self.np_titulo.setMinimumWidth(1)
        self.np_sub = QLabel("")
        self.np_sub.setObjectName("np_sub")
        self.np_sub.setMinimumWidth(1)
        textos = QVBoxLayout()
        textos.addStretch()
        textos.addWidget(self.np_titulo)
        textos.addWidget(self.np_sub)
        textos.addStretch()
        izq = QWidget()
        izq.setFixedWidth(330)
        li = QHBoxLayout(izq)
        li.setContentsMargins(0, 0, 0, 0)
        li.addWidget(self.np_cover)
        li.addLayout(textos)
        lay.addWidget(izq)

        # centro: controles y progreso
        self.b_ant = QPushButton("◀◀")
        self.b_ant.setObjectName("ctl")
        self.b_play = QPushButton("▶")
        self.b_play.setObjectName("play")
        self.b_sig = QPushButton("▶▶")
        self.b_sig.setObjectName("ctl")
        controles = QHBoxLayout()
        controles.addStretch()
        for b in (self.b_ant, self.b_play, self.b_sig):
            controles.addWidget(b)
        controles.addStretch()
        self.t_actual = QLabel("0:00")
        self.t_actual.setObjectName("tiempo")
        self.t_total = QLabel("0:00")
        self.t_total.setObjectName("tiempo")
        self.progreso = Deslizador(Qt.Horizontal)
        self.progreso.setRange(0, 0)
        fila_prog = QHBoxLayout()
        fila_prog.addWidget(self.t_actual)
        fila_prog.addWidget(self.progreso, 1)
        fila_prog.addWidget(self.t_total)
        centro = QVBoxLayout()
        centro.addLayout(controles)
        centro.addLayout(fila_prog)
        lay.addLayout(centro, 1)

        # derecha: modo y volumen
        self.combo_modo = QComboBox()
        for texto, clave in (("Decaimiento", "decaimiento"),
                             ("Aleatorio", "aleatorio"),
                             ("Secuencial", "secuencial")):
            self.combo_modo.addItem(texto, clave)
        self.vol = Deslizador(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setFixedWidth(110)
        self.vol_txt = QLabel()
        self.vol_txt.setObjectName("tiempo")
        self.vol_txt.setFixedWidth(30)
        fila_vol = QHBoxLayout()
        fila_vol.addWidget(QLabel("Vol"))
        fila_vol.addWidget(self.vol)
        fila_vol.addWidget(self.vol_txt)
        der = QVBoxLayout()
        self.b_cola = QPushButton("☰ Cola")
        self.b_cola.setObjectName("ctl")
        self.b_cola.setCheckable(True)
        self.b_cola.setFocusPolicy(Qt.NoFocus)
        fila_modo = QHBoxLayout()
        fila_modo.addWidget(self.combo_modo, 1)
        fila_modo.addWidget(self.b_cola)
        der.addLayout(fila_modo)
        der.addLayout(fila_vol)
        lay.addLayout(der)

        # conexiones
        self.b_ant.clicked.connect(lambda: self.motor.anterior())
        self.b_play.clicked.connect(lambda: self.motor.alternar_pausa())
        self.b_sig.clicked.connect(lambda: self.motor.siguiente())
        self.combo_modo.currentIndexChanged.connect(
            lambda _i: self.motor.cambiar_modo(self.combo_modo.currentData()))
        self.progreso.soltado.connect(self.motor.buscar)
        self.progreso.valueChanged.connect(self._mover_tiempo)
        self.motor.tema_cambiado.connect(self._ahora_suena)
        self.motor.posicion.connect(self._al_posicion)
        self.motor.pausa.connect(lambda p: self.b_play.setText("▶" if p else "❚❚"))
        self.motor.detenido.connect(self._nada_suena)
        self.motor.error.connect(self.np_sub.setText)

        v0 = int(ajustes.value("volumen", 100))
        self.vol.setValue(v0)
        self.vol_txt.setText(str(v0))
        self.motor.volumen(v0)
        self.vol.valueChanged.connect(self._cambiar_volumen)
        for w in (self.b_ant, self.b_play, self.b_sig, self.combo_modo):
            w.setFocusPolicy(Qt.NoFocus)
        return barra

    def _ahora_suena(self, t):
        self.np_titulo.setText(t["titulo"])
        self.np_titulo.setToolTip(t["titulo"])
        self.np_sub.setText(f"{t['artista']} — {t['album']}")
        self.b_play.setText("❚❚")
        self.t_actual.setText("0:00")
        self.t_total.setText(fmt_duracion(t["duracion"]) or "0:00")
        if not self.progreso.arrastrando:
            self.progreso.setRange(0, int(t["duracion"] or 0))
            self.progreso.setValue(0)
        aid = t["album_id"]
        self.cover_id = aid
        self.np_cover.setPixmap(self.cover_vacio)
        self.portadas.pedir(
            f"album:{aid}",
            lambda: imagen_album(t["album_ruta"]),
            lambda pm, aid=aid: self._poner_cover(aid, pm),
        )

    def _poner_cover(self, aid, pm):
        if aid != self.cover_id:
            return  # llegó tarde: ya suena otro disco
        if pm is None:
            self.np_cover.setPixmap(self.cover_vacio)
        else:
            self.np_cover.setPixmap(pm.scaled(60, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _nada_suena(self):
        self.np_titulo.setText("Nada sonando")
        self.np_sub.setText("")
        self.np_cover.setPixmap(self.cover_vacio)
        self.b_play.setText("▶")
        self.progreso.setRange(0, 0)

    def _al_posicion(self, seg, dur):
        if self.progreso.arrastrando:
            return
        self.progreso.setRange(0, int(dur))
        self.progreso.setValue(int(seg))
        self.t_actual.setText(fmt_duracion(seg) or "0:00")
        self.t_total.setText(fmt_duracion(dur) or "0:00")

    def _mover_tiempo(self, v):
        if self.progreso.arrastrando:
            self.t_actual.setText(fmt_duracion(v) or "0:00")

    def _cambiar_volumen(self, v):
        self.vol_txt.setText(str(v))
        self.motor.volumen(v)
        QSettings("Vostighard", "Vostighard").setValue("volumen", v)

    def _doble_arbol(self, item, _columna):
        while item.childCount():          # artista/álbum: baja hasta su primer tema
            item = item.child(0)
        tipo, tid, _top = item.data(0, Qt.UserRole)
        if tipo != "track":
            return
        cid = self.coleccion_actual
        pool = col.temas_detalle(self.con, cid)
        tema = next((t for t in pool if t["id"] == tid), None)
        if tema is not None:
            self.motor.reproducir(tema, pool, cid)

    def _doble_tabla(self, fila, _columna):
        if 0 <= fila < len(self.filas_tabla):
            self.motor.reproducir(self.filas_tabla[fila], self.filas_tabla, None)

    def _crear_atajos(self):
        QShortcut(QKeySequence(Qt.Key_Space), self,
                  activated=lambda: self.motor.alternar_pausa())

        self.mpris = Mpris() if Mpris is not None else None
        if self.mpris is None:
            print("Teclas de medios desactivadas: falta 'pip install dbus-next'")
            return
        m = self.motor
        self.mpris.alternar.connect(m.alternar_pausa)
        self.mpris.pausar.connect(m.pausar)
        self.mpris.reanudar.connect(m.reanudar)
        self.mpris.siguiente.connect(lambda: m.siguiente())
        self.mpris.anterior.connect(lambda: m.anterior())
        m.tema_cambiado.connect(self.mpris.actualizar_tema)
        m.pausa.connect(self.mpris.actualizar_pausa)
        m.detenido.connect(self.mpris.detener)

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

    def _temas_de(self, tipo, iid):
        if tipo == "artist":
            return col.temas_de_artista(self.con, iid)
        if tipo == "album":
            return col.temas_de_album(self.con, iid)
        if tipo == "track":
            t = col.tema_por_id(self.con, iid)
            return [t] if t else []
        if tipo == "coleccion":
            return col.temas_detalle(self.con, iid)
        return []

    def _encolar(self, tipo, iid, a_continuacion):
        temas = self._temas_de(tipo, iid)
        if not temas:
            return
        if a_continuacion:
            self.motor.a_continuacion(temas)
        else:
            self.motor.agregar_a_cola(temas)

    def _doble_panel(self, item):
        self._reproducir_coleccion(item.data(Qt.UserRole))

    def _reproducir_coleccion(self, cid):
        if not cid:
            return  # "Biblioteca"
        pool = col.temas_detalle(self.con, cid)
        if not pool:
            self.np_sub.setText("Esa colección está vacía")
            return
        self.motor.reproducir(None, pool, cid)   # el modo elige el primero

    def _menu_tabla(self, pos):
        item = self.tabla.itemAt(pos)
        if item is None:
            return
        fila = item.row()
        if not 0 <= fila < len(self.filas_tabla):
            return
        t = self.filas_tabla[fila]
        menu = QMenu(self)
        a_play = menu.addAction("▶ Reproducir este tema")
        a_sig = menu.addAction("⏭ Reproducir a continuación")
        a_cola = menu.addAction("＋ Agregar a la cola")
        menu.addSeparator()
        sub = menu.addMenu("Agregar a colección")
        for c in col.listar(self.con):
            sub.addAction(c["nombre"]).setData(c["id"])
        sub.addSeparator()
        nueva = sub.addAction("Nueva colección...")
        menu.addSeparator()
        a_artista = menu.addAction("Ir al artista")
        a_album = menu.addAction("Ir al álbum")
        elegido = menu.exec(self.tabla.viewport().mapToGlobal(pos))
        if elegido is None:
            return
        if elegido is a_play:
            self.motor.reproducir(t, self.filas_tabla, None)
        elif elegido is a_sig:
            self.motor.a_continuacion([t])
        elif elegido is a_cola:
            self.motor.agregar_a_cola([t])
        elif elegido is a_artista:
            self._ir_artista(t["artist_id"])
        elif elegido is a_album:
            self._ir_album(t["album_id"])
        else:
            self._agregar_a_coleccion("track", t["id"],
                                      None if elegido is nueva else elegido.data(),
                                      elegido is nueva)

    def closeEvent(self, evento):
        self.portadas.pool.clear()        # descarta las portadas que no empezaron
        self.portadas.pool.waitForDone()  # y espera las que ya se están cargando
        self.motor.cerrar()
        super().closeEvent(evento)

    def _mostrar_temas(self, titulo, filas, volver, texto_boton):
        self.filas_tabla = list(filas)
        self.titulo_temas.setText(titulo)
        self.volver = volver
        self.boton_volver.setVisible(volver is not None)
        self.boton_volver.setText(texto_boton)
        self.tabla.setRowCount(len(filas))
        for i, f in enumerate(filas):
            valores = [str(i + 1), f["titulo"], f["artista"], f["album"], fmt_duracion(f["duracion"])]
            for j, v in enumerate(valores):
                celda = QTableWidgetItem(v)
                if j == 2:
                    celda.setData(Qt.UserRole, f["artist_id"])
                    celda.setForeground(QColor("#C9A27A"))
                elif j == 3:
                    celda.setData(Qt.UserRole, f["album_id"])
                    celda.setForeground(QColor("#C9A27A"))
                self.tabla.setItem(i, j, celda)
        self.pila.setCurrentIndex(2)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(ESTILO)
    ventana = Ventana()
    ventana.show()
    sys.exit(app.exec())