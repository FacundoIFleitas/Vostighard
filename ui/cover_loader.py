import hashlib
import os
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

from core.covers import album_cover, artist_image
from core.paths import cache_dir
from ui.style import COVER_SIZE, PANEL

COVER_CACHE = cache_dir() / "covers"


class _Signals(QObject):
    ready = Signal(str, QImage)


class _Task(QRunnable):
    def __init__(self, key, resolve, signals, folder, cache_dir):
        super().__init__()
        self.key, self.resolve, self.signals = key, resolve, signals
        self.folder, self.cache_dir = folder, cache_dir

    def run(self):
        cached = self._cache_file()
        if cached is not None:
            if cached.exists():
                self.signals.ready.emit(self.key, QImage(str(cached)))
                return
            if cached.with_suffix(".none").exists():
                self.signals.ready.emit(self.key, QImage())
                return
            for old in cached.parent.glob(cached.name.split("-")[0] + "-*"):
                old.unlink(missing_ok=True)
        img = self._load()
        if cached is not None:
            try:
                if img.isNull():
                    cached.with_suffix(".none").touch()
                else:
                    img.save(str(cached), "JPG", 90)
            except OSError:
                pass
        self.signals.ready.emit(self.key, img)

    def _cache_file(self):
        """Thumbnail path; it changes when the folder changes (files added, removed or renamed)."""
        if self.folder is None or self.cache_dir is None:
            return None
        try:
            mtime = os.stat(self.folder).st_mtime_ns
            Path(self.cache_dir).mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        kind = self.key.split(":")[0]
        digest = hashlib.sha1(f"{kind}:{COVER_SIZE}:{self.folder}".encode()).hexdigest()
        return Path(self.cache_dir) / f"{digest}-{mtime}.jpg"

    def _load(self):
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
        return img


class CoverLoader(QObject):
    """Loads images on worker threads, with an in-memory cache and thumbnails on disk."""

    def __init__(self, cache_dir=COVER_CACHE):
        super().__init__()
        self.cache_dir = cache_dir
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(4)
        self.cache = {}
        self.pending = {}
        self.signals = _Signals()
        self.signals.ready.connect(self._arrived)

    def request(self, key, resolve, callback, folder=None):
        """callback receives a QPixmap, or None when there is no image.
        With 'folder' (the artist's or album's), the thumbnail is kept on disk."""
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
        self.pool.start(_Task(key, resolve, self.signals, folder, self.cache_dir))

    def clear(self):
        """Forget every thumbnail, in memory and on disk."""
        self.cache.clear()
        for f in Path(self.cache_dir).glob("*"):
            f.unlink(missing_ok=True)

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
