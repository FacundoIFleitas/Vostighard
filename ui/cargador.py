"""Carga de portadas en segundo plano, con caché en memoria."""
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

from core.portadas import imagen_album, imagen_artista
from ui.estilo import TAM


class _Senales(QObject):
    listo = Signal(str, QImage)

class _Tarea(QRunnable):
    def __init__(self, clave, resolver, senales):
        super().__init__()
        self.clave, self.resolver, self.senales = clave, resolver, senales

    def run(self):
        img = QImage()
        try:
            origen = self.resolver()   # ruta de archivo o bytes (imagen incrustada)
            if isinstance(origen, bytes):
                img = QImage.fromData(origen)
            elif origen:
                img = QImage(str(origen))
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
    return imagen_artista(fila["ruta"])


def _resolver_album(fila):
    return imagen_album(fila["ruta"])
