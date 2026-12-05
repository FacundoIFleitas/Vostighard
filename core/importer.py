import re
from pathlib import Path

from mutagen import File as MutagenFile

from core.scanner import AUDIO_EXTENSIONS, scan

MUSIC_ROOT = "/mnt/general/Musica"
YEAR_PATTERN = re.compile(r"^(?:[\[\(](\d{4})[^\]\)]*[\]\)]|(\d{4})\s+-)\s*(.*)$")


def split_year(name):
    """'[1995] X', '(1995) X' or '1995 - X' -> (1995, 'X'). No year -> (None, name)."""
    m = YEAR_PATTERN.match(name)
    if m:
        return int(m.group(1) or m.group(2)), (m.group(3) or name)
    return None, name


def read_track(path):
    """(title, duration in seconds) from the file tags; title falls back to the file name."""
    title = Path(path).stem
    duration = None
    try:
        f = MutagenFile(path, easy=True)
        if f is not None:
            if f.info is not None:
                duration = f.info.length
            tag = f.get("title")
            if tag:
                title = tag[0]
    except Exception:
        pass
    return title, duration


def import_library(con, root, progress=None):
    """Sync the database with the folder: add new files, re-read changed ones
    (by mtime) and delete what no longer exists. Safe to repeat.
    progress(done, total) is called after each album; it may raise to stop
    (every album already processed stays committed)."""
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"No existe la carpeta de música: {root}")

    known = {row["path"]: row["mtime"] for row in con.execute("SELECT path, mtime FROM tracks")}
    seen = set()
    result = {"albums": 0, "new": 0, "updated": 0, "deleted": 0}

    albums = scan(root)
    for a in albums:
        con.execute(
            "INSERT OR IGNORE INTO artists (name, path) VALUES (?, ?)",
            (a["artist"], a["artist_path"]),
        )
        artist_id = con.execute(
            "SELECT id FROM artists WHERE path = ?", (a["artist_path"],)
        ).fetchone()["id"]

        year, title = split_year(a["album"])
        con.execute(
            "INSERT INTO albums (artist_id, title, year, path) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(path) DO UPDATE SET title = excluded.title, year = excluded.year",
            (artist_id, title, year, a["path"]),
        )
        album_id = con.execute(
            "SELECT id FROM albums WHERE path = ?", (a["path"],)
        ).fetchone()["id"]

        for disc, folder in enumerate(sorted(a["discs"]), start=1):
            files = sorted(
                p for p in Path(folder).iterdir()
                if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS
            )
            for p in files:
                path = str(p)
                seen.add(path)
                mtime = p.stat().st_mtime
                if known.get(path) == mtime:
                    continue
                track_title, duration = read_track(p)
                con.execute(
                    "INSERT INTO tracks (album_id, title, path, duration, disc, mtime) "
                    "VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(path) DO UPDATE SET album_id = excluded.album_id, "
                    "title = excluded.title, duration = excluded.duration, "
                    "disc = excluded.disc, mtime = excluded.mtime",
                    (album_id, track_title, path, duration, disc, mtime),
                )
                result["updated" if path in known else "new"] += 1
        con.commit()
        result["albums"] += 1
        if progress is not None:
            progress(result["albums"], len(albums))

    # An empty scan usually means the drive is not mounted: deleting would wipe
    # the library and every collection.
    if albums:
        result["deleted"] = _delete_missing(con, root, seen)
    return result


def _delete_missing(con, root, seen):
    prefix = str(root).rstrip("/") + "/"
    missing = [(row["id"],) for row in con.execute("SELECT id, path FROM tracks")
               if row["path"].startswith(prefix) and row["path"] not in seen]
    con.executemany("DELETE FROM tracks WHERE id = ?", missing)
    con.execute("DELETE FROM albums WHERE id NOT IN (SELECT DISTINCT album_id FROM tracks)")
    con.execute("DELETE FROM artists WHERE id NOT IN (SELECT DISTINCT artist_id FROM albums)")
    for kind, table in (("artist", "artists"), ("album", "albums"), ("track", "tracks")):
        for references in ("collection_items", "collection_exclusions"):
            con.execute(
                f"DELETE FROM {references} WHERE kind = ? AND item_id NOT IN (SELECT id FROM {table})",
                (kind,),
            )
    con.commit()
    return len(missing)
