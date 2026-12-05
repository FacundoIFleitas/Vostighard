from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

from core.covers import album_cover, artist_image
from ui.style import COVER_SIZE, PANEL


class _Signals(QObject):
    ready = Signal(str, QImage)


class _Task(QRunnable):
    def __init__(self, key, resolve, signals):
        super().__init__()
        self.key, self.resolve, self.signals = key, resolve, signals

    def run(self):
        img = QImage()
        try:
            source = self.resolve()
            if isinstance(source, bytes):
                img = QImage.fromData(source)
            elif source:
                img = QImage(str(source))
            if not img.isNull():
                img = img.scaled(COVER_SIZE, COVER_SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                canvas = QImage(COVER_SIZE, COVER_SIZE, QImage.Format_ARGB32)
                canvas.fill(QColor(PANEL))
                p = QPainter(canvas)
                p.drawImage((COVER_SIZE - img.width()) // 2, (COVER_SIZE - img.height()) // 2, img)
                p.end()
                img = canvas
        except Exception:
            img = QImage()
        self.signals.ready.emit(self.key, img)


class CoverLoader(QObject):
    """Loads images on worker threads, with an in-memory cache."""

    def __init__(self):
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(4)
        self.cache = {}
        self.pending = {}
        self.signals = _Signals()
        self.signals.ready.connect(self._arrived)

    def request(self, key, resolve, callback):
        """callback receives a QPixmap, or None when there is no image."""
        if key in self.cache:
            try:
                callback(self.cache[key])
            except RuntimeError:
                pass
            return
        if key in self.pending:
            self.pending[key].append(callback)
            return
        self.pending[key] = [callback]
        self.pool.start(_Task(key, resolve, self.signals))

    def shutdown(self):
        self.pool.clear()
        self.pool.waitForDone()

    def _arrived(self, key, image):
        pm = None if image.isNull() else QPixmap.fromImage(image)
        self.cache[key] = pm
        for callback in self.pending.pop(key, []):
            try:
                callback(pm)
            except RuntimeError:
                pass  # the widget was destroyed (the view changed)


def resolve_artist(row):
    return artist_image(row["path"])


def resolve_album(row):
    return album_cover(row["path"])
