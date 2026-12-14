import os
import time
import re
from pathlib import Path

from mutagen import File as MutagenFile

from core import stats
from core.scanner import AUDIO_EXTENSIONS, scan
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


def guess_root(con):
    """Folder of an existing library (parent of its artist folders), or None if it is empty."""
    parents = {os.path.dirname(row["path"]) for row in con.execute("SELECT path FROM artists")}
    return os.path.commonpath(parents) if parents else None


def import_library(con, root, progress=None, prune_outside=False):
    """Sync the database with the folder: add new files, re-read changed ones
    (by mtime) and delete what no longer exists. Safe to repeat.
    progress(done, total) is called after each album; it may raise to stop
    (every album already processed stays committed).
    prune_outside: also delete tracks that are not under 'root' (the library moved).
    A track, album or artist that disappears and reappears elsewhere with the same names
    keeps its collections, weights and plays."""
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"No existe la carpeta de música: {root}")

    known = {row["path"]: row["mtime"] for row in con.execute("SELECT path, mtime FROM tracks")}
    old_ids = {table: {row[0] for row in con.execute(f"SELECT id FROM {table}")}
               for table in ("artists", "albums", "tracks")}
    seen = set()
    result = {"albums": 0, "new": 0, "updated": 0, "deleted": 0, "moved": 0}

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
            "INSERT INTO albums (artist_id, title, year, path, added) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(path) DO UPDATE SET title = excluded.title, year = excluded.year",
            (artist_id, title, year, a["path"], time.time()),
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
        result["deleted"], result["moved"] = _delete_missing(con, root, seen, prune_outside, old_ids)
    return result


# Names that identify an item when its files move: artist name, album title, track title.
_IDENTITY = {
    "tracks": "SELECT t.id, ar.name || char(0) || al.title || char(0) || t.title FROM tracks t "
              "JOIN albums al ON al.id = t.album_id JOIN artists ar ON ar.id = al.artist_id",
    "albums": "SELECT al.id, ar.name || char(0) || al.title FROM albums al "
              "JOIN artists ar ON ar.id = al.artist_id",
    "artists": "SELECT id, name FROM artists",
}
_KIND = {"tracks": "track", "albums": "album", "artists": "artist"}


def _delete_missing(con, root, seen, prune_outside, old_ids):
    prefix = os.path.join(str(Path(root)), "")
    missing = {row["id"] for row in con.execute("SELECT id, path FROM tracks")
               if (prune_outside or row["path"].startswith(prefix)) and row["path"] not in seen}
    moved = _carry_over(con, "tracks", missing, old_ids)
    con.executemany("DELETE FROM tracks WHERE id = ?", [(i,) for i in missing])

    gone = {row[0] for row in con.execute(
        "SELECT id FROM albums WHERE id NOT IN (SELECT DISTINCT album_id FROM tracks)")}
    _carry_over(con, "albums", gone, old_ids)
    con.execute("DELETE FROM albums WHERE id NOT IN (SELECT DISTINCT album_id FROM tracks)")
    gone = {row[0] for row in con.execute(
        "SELECT id FROM artists WHERE id NOT IN (SELECT DISTINCT artist_id FROM albums)")}
    _carry_over(con, "artists", gone, old_ids)
    con.execute("DELETE FROM artists WHERE id NOT IN (SELECT DISTINCT artist_id FROM albums)")
    for kind, table in (("artist", "artists"), ("album", "albums"), ("track", "tracks")):
        for references in ("collection_items", "collection_exclusions"):
            con.execute(
                f"DELETE FROM {references} WHERE kind = ? AND item_id NOT IN (SELECT id FROM {table})",
                (kind,),
            )
    con.execute("DELETE FROM artist_folders WHERE id NOT IN (SELECT folder_id FROM artist_folder_members)")
    con.commit()
    return len(missing) - moved, moved


def _carry_over(con, table, gone, old_ids):
    """Move collection references (and weights, plays) from items that disappear to new
    items with the same names. Returns how many found a match."""
    if not gone:
        return 0
    names = {row[0]: row[1] for row in con.execute(_IDENTITY[table])}
    newcomers = {}
    for item_id, name in names.items():
        if item_id not in old_ids[table]:
            newcomers.setdefault(name, []).append(item_id)
    kind = _KIND[table]
    moved = 0
    for old in sorted(gone):
        candidates = newcomers.get(names.get(old))
        if not candidates:
            continue
        new = candidates.pop(0)
        moved += 1
        for references in ("collection_items", "collection_exclusions"):
            con.execute(f"UPDATE OR IGNORE {references} SET item_id = ? WHERE kind = ? AND item_id = ?",
                        (new, kind, old))
        if kind == "album":   # a moved album is not a new one
            con.execute("UPDATE albums SET added = (SELECT added FROM albums WHERE id = ?) WHERE id = ?", (old, new))
        if kind == "artist":
            con.execute("UPDATE OR IGNORE artist_folder_members SET artist_id = ? WHERE artist_id = ?", (new, old))
        if kind == "track":
            con.execute("UPDATE OR IGNORE track_weights SET track_id = ? WHERE track_id = ?", (new, old))
            stats.carry_over(con, old, new)
    return moved
