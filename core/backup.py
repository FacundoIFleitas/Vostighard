"""Database backups and a portable export of collections.

Backups are full copies of vostighard.db. The export is JSON keyed by file paths,
so collections, exclusions and weights survive rebuilding the database from scratch.
"""
import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from core import collection as col
from core import folders as fo
from core.paths import data_dir

BACKUP_DIR = data_dir() / "backups"
KEEP = 10


def restore(backup, db_path):
    """Copy a backup over the database through SQLite, never as a plain file: a plain copy
    would be mixed with what the database still has in its WAL file."""
    source = sqlite3.connect(backup)
    target = sqlite3.connect(db_path)
    with target:
        source.backup(target)
    source.close()
    target.close()


def backup_file(db_path, dest=BACKUP_DIR, keep=KEEP):
    """Copy the database (safely, even while open). Identical copies are not kept twice.
    Returns the new backup path, or None if nothing changed or there is no database."""
    db_path = Path(db_path)
    if not db_path.exists():
        return None
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"vostighard-{datetime.now():%Y%m%d-%H%M%S-%f}.db"
    source = sqlite3.connect(db_path)
    copy = sqlite3.connect(target)
    with copy:
        source.backup(copy)
    copy.close()
    source.close()

    previous = _backups(dest)[:-1]
    if previous and _digest(previous[-1]) == _digest(target):
        target.unlink()
        return None
    for old in _backups(dest)[:-keep]:
        old.unlink()
    return target


def _backups(dest):
    return sorted(Path(dest).glob("vostighard-*.db"))


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def export_collections(con):
    data = []
    for c in col.list_all(con):
        cid = c["id"]
        items = [
            {"kind": row["kind"], "path": path}
            for row in con.execute("SELECT kind, item_id FROM collection_items WHERE collection_id = ?", (cid,))
            if (path := _path_of(con, row["kind"], row["item_id"]))
        ]
        exclusions = [
            {"kind": kind, "path": path}
            for kind, item_id in sorted(col.exclusions(con, cid))
            if (path := _path_of(con, kind, item_id))
        ]
        weights = {
            row["path"]: row["weight"]
            for row in con.execute(
                "SELECT t.path, w.weight FROM track_weights w JOIN tracks t ON t.id = w.track_id "
                "WHERE w.collection_id = ?", (cid,))
        }
        data.append({"name": c["name"], "items": items, "exclusions": exclusions, "weights": weights})
    folders = [{"name": f["name"], "artists": [a["path"] for a in fo.members(con, f["id"])]}
               for f in fo.list_all(con)]
    return {"version": 1, "collections": data, "folders": folders}


def import_collections(con, data):
    """Recreate collections from export_collections() output, matching items by path.
    Existing collections with the same name are merged. Returns the paths not found."""
    missing = []
    for c in data["collections"]:
        cid = col.create(con, c["name"])
        for entry in c["items"]:
            item_id = _id_of(con, entry["kind"], entry["path"])
            if item_id is None:
                missing.append(entry["path"])
            else:
                col.add(con, cid, entry["kind"], item_id)
        for entry in c["exclusions"]:
            item_id = _id_of(con, entry["kind"], entry["path"])
            if item_id is not None:
                col.exclude(con, cid, entry["kind"], item_id)
        for path, weight in c["weights"].items():
            track_id = _id_of(con, "track", path)
            if track_id is not None:
                con.execute(
                    "INSERT INTO track_weights (collection_id, track_id, weight) VALUES (?, ?, ?) "
                    "ON CONFLICT(collection_id, track_id) DO UPDATE SET weight = excluded.weight",
                    (cid, track_id, weight))
    existing = {f["name"]: f["id"] for f in fo.list_all(con)}
    for f in data.get("folders", []):
        artist_ids = [i for path in f["artists"] if (i := _id_of(con, "artist", path)) is not None]
        missing += [path for path in f["artists"] if _id_of(con, "artist", path) is None]
        if not artist_ids:
            continue
        if f["name"] in existing:
            fo.add(con, existing[f["name"]], artist_ids)
        else:
            existing[f["name"]] = fo.create(con, f["name"], artist_ids)
    con.commit()
    return missing


def write_export(con, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(export_collections(con), ensure_ascii=False, indent=1))


_TABLES = {"artist": "artists", "album": "albums", "track": "tracks"}


def _path_of(con, kind, item_id):
    row = con.execute(f"SELECT path FROM {_TABLES[kind]} WHERE id = ?", (item_id,)).fetchone()
    return row["path"] if row else None


def _id_of(con, kind, path):
    row = con.execute(f"SELECT id FROM {_TABLES[kind]} WHERE path = ?", (path,)).fetchone()
    return row["id"] if row else None
