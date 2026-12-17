"""The album cover as a file, for the system's media controls (they take a path, not bytes)."""
from pathlib import Path

from core.covers import album_cover
from core.paths import cache_dir

ART_CACHE = cache_dir()


def cover_path(t):
    """Path of the track's album cover; an embedded one is written to the cache once. None if none."""
    cover = album_cover(t["album_path"])
    if isinstance(cover, bytes):
        ART_CACHE.mkdir(parents=True, exist_ok=True)
        extension = ".png" if cover.startswith(b"\x89PNG") else ".jpg"
        path = ART_CACHE / f"album-{t['album_id']}{extension}"
        if not path.exists():
            path.write_bytes(cover)
        return path
    return Path(cover) if cover else None
