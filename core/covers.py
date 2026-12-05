"""Cover lookup. Results are a file path, the bytes of an embedded image, or None."""
from pathlib import Path

from mutagen import File as MutagenFile

from core.scanner import AUDIO_EXTENSIONS

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
ARTIST_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALBUM_PREFERRED = ("portada", "tapa", "front", "cover", "folder", "caratula", "carátula")
DISCARDED = ("contra", "back", "trasera", "interior", "interna", "inside",
             "ficha", "vinilo", "disco", "cd", "booklet", "label")


def _images(folder):
    try:
        return sorted(p for p in Path(folder).iterdir()
                      if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS)
    except OSError:
        return []


def _is_discarded(p):
    name = p.stem.lower()
    return any(d in name for d in DISCARDED)


def _album_cover_file(album_folder):
    """Searches the album folder and one level below (e.g. 'Tapas & Art')."""
    images = _images(album_folder)
    for sub in sorted(d for d in Path(album_folder).iterdir() if d.is_dir()):
        images += _images(sub)
    for word in ALBUM_PREFERRED:
        for p in images:
            if word in p.stem.lower() and not _is_discarded(p):
                return p
    valid = [p for p in images if not _is_discarded(p)]
    return valid[0] if valid else None


def embedded_art(path):
    try:
        f = MutagenFile(path)
        if f is None:
            return None
        if getattr(f, "pictures", None):
            return f.pictures[0].data
        if f.tags:
            for key in f.tags.keys():
                if key.startswith("APIC"):
                    return f.tags[key].data
            if f.tags.get("covr"):
                return bytes(f.tags["covr"][0])
    except Exception:
        pass
    return None


def _first_embedded_art(folder):
    for audio in sorted(Path(folder).rglob("*")):
        if audio.suffix.lower() in AUDIO_EXTENSIONS:
            data = embedded_art(audio)
            if data:
                return data
    return None


def artist_image(artist_folder):
    """folder.* in the artist folder, else the first album cover, else embedded art."""
    folder = Path(artist_folder)
    for p in _images(folder):
        if p.stem.lower() == "folder" and p.suffix.lower() in ARTIST_IMAGE_EXTENSIONS:
            return p
    try:
        albums = sorted(d for d in folder.iterdir() if d.is_dir())
    except OSError:
        return None
    for album in albums:
        p = _album_cover_file(album)
        if p:
            return p
    for album in albums:
        data = _first_embedded_art(album)
        if data:
            return data
    return None


def album_cover(album_folder):
    try:
        return _album_cover_file(album_folder) or _first_embedded_art(album_folder)
    except OSError:
        return None


def album_cover_file(album_folder):
    try:
        return _album_cover_file(album_folder)
    except OSError:
        return None
