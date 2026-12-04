import sqlite3
import sys


from PySide6.QtCore import QObject, QRect, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QSplitter, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QTreeWidget, QTreeWidgetItem)

from core import colecciones as col
from core.database import conectar
from core.portadas import imagen_album, imagen_artista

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
        self.panel = QListWidget()
        self.panel.setObjectName("panel")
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

        self.pila = QStackedWidget()
        for p in (p0, p1, p2, p3):
            self.pila.addWidget(p)

        split = QSplitter()
        split.addWidget(izq)
        split.addWidget(self.pila)
        split.setStretchFactor(1, 1)
        self.setCentralWidget(split)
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
        menu = QMenu(self)
        a_ren = menu.addAction("Renombrar...")
        a_bor = menu.addAction("Borrar")
        elegido = menu.exec(self.panel.viewport().mapToGlobal(pos))
        if elegido is a_ren:
            nuevo, ok = QInputDialog.getText(self, "Renombrar", "Nuevo nombre:", text=it.text())
            nuevo = nuevo.strip()
            if ok and nuevo:
                try:
                    col.renombrar(self.con, cid, nuevo)
                except sqlite3.IntegrityError:
                    QMessageBox.warning(self, "Vostighard", "Ya existe una colección con ese nombre.")
                self._refrescar_panel(self._id_panel())
        elif elegido is a_bor:
            r = QMessageBox.question(self, "Borrar", f"¿Borrar la colección '{it.text()}'?")
            if r == QMessageBox.Yes:
                col.borrar(self.con, cid)
                self._refrescar_panel(0)
                self._mostrar_biblioteca()

    # ----- clic derecho: agregar a colección -----

    def _menu_agregar(self, grilla, pos, tipo):
        item = grilla.itemAt(pos)
        if item is None:
            return
        item_id = item.data(Qt.UserRole)
        menu = QMenu(self)
        sub = menu.addMenu("Agregar a colección")
        for c in col.listar(self.con):
            sub.addAction(c["nombre"]).setData(c["id"])
        sub.addSeparator()
        nueva = sub.addAction("Nueva colección...")
        elegido = menu.exec(grilla.viewport().mapToGlobal(pos))
        if elegido is None:
            return
        if elegido is nueva:
            cid = self._nueva_coleccion()
        else:
            cid = elegido.data()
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

    def _mostrar_temas(self, titulo, filas, volver, texto_boton):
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