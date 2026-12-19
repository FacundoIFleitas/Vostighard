"""Tracks that jam guests lend: files in a temporary folder, never in the library or the database.
Their ids are negative, so nothing mistakes them for the library's."""
import shutil
import time
from pathlib import Path

from mutagen import File as MutagenFile

from core.paths import cache_dir
from core.scanner import AUDIO_EXTENSIONS

FOLDER = cache_dir() / "jam"
MAX_TEXT = 200
KEPT_HISTORY = 10   # tracks already played one can still go back to

_last_id = 0


def is_lent(track):
    return track["id"] < 0


def clean(text, fallback=""):
    """What a guest wrote, safe to show anywhere (some widgets would read <tags>)."""
    text = "".join(c if c.isprintable() else " " for c in str(text or ""))
    return " ".join(text.replace("<", "‹").replace(">", "›").split())[:MAX_TEXT] or fallback


def new_id():
    """Different in every jam too: covers and browsers remember ids."""
    global _last_id
    _last_id = max(_last_id + 1, int(time.time()))
    return -_last_id


def lent_track(path, folder, title, artist, album):
    """The received file as a track like the database's, or ValueError if it is not one.
    folder: where every file of this PC's jams lives."""
    path, folder = Path(path).resolve(), Path(folder).resolve()
    if path.parent.parent != folder or path.suffix.lower() not in AUDIO_EXTENSIONS:
        raise ValueError("Ese archivo no es un tema")
    try:
        duration = MutagenFile(path).info.length
    except Exception:
        duration = 0
    if not duration or duration <= 0:
        raise ValueError("Ese archivo no es un tema que se pueda reproducir")
    number = new_id()
    return {"id": number, "title": clean(title, "Sin título"), "path": str(path), "duration": float(duration),
            "album_id": number, "album": clean(album, "Sin disco"), "year": None, "album_path": str(path.parent),
            "artist_id": number, "artist": clean(artist, "Artista desconocido")}


def delete(track):
    shutil.rmtree(Path(track["path"]).parent, ignore_errors=True)


def delete_except(folder, tracks):
    """Delete the received files, but not those of these tracks. One in use on Windows stays
    until the next time."""
    keep = {Path(t["path"]).resolve().parent for t in tracks}
    try:
        folders = [f for f in Path(folder).iterdir() if f.is_dir()]
    except OSError:
        return
    for one in folders:
        if one.resolve() not in keep:
            shutil.rmtree(one, ignore_errors=True)
