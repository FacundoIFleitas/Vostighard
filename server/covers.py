"""Cover thumbnails for the app, cached on disk and keyed by the folder's mtime."""
import hashlib
import os
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage

from core.covers import album_cover, artist_image
from core.paths import cache_dir

CACHE_DIR = cache_dir() / "server-covers"
SIZES = (160, 320, 640)


def _load(source):
    if source is None:
        return None
    image = QImage()
    if isinstance(source, bytes):
        image.loadFromData(source)
    else:
        image.load(str(source))
    return None if image.isNull() else image


def thumbnail(kind, row, size, cache_dir=CACHE_DIR):
    """JPEG bytes of the artist image or album cover, at most size x size, or None."""
    size = min(SIZES, key=lambda s: abs(s - size))
    try:
        mtime = os.stat(row["path"]).st_mtime_ns
    except OSError:
        return None
    digest = hashlib.sha1(f"{kind}:{row['path']}:{size}".encode()).hexdigest()[:20]
    cached = Path(cache_dir) / f"{digest}-{mtime}.jpg"
    if cached.exists():
        return cached.read_bytes()
    if cached.with_suffix(".none").exists():
        return None
    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    for old in Path(cache_dir).glob(f"{digest}-*"):
        old.unlink(missing_ok=True)
    image = _load(artist_image(row["path"]) if kind == "artist" else album_cover(row["path"]))
    if image is None:
        cached.with_suffix(".none").touch()
        return None
    if image.width() > size or image.height() > size:
        image = image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "JPG", 88)
    buffer.close()
    cached.write_bytes(bytes(data))
    return bytes(data)
