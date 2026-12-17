import shutil
import sqlite3
from pathlib import Path

from core.paths import data_dir

DATA_DIR = data_dir()
DB_PATH = DATA_DIR / "vostighard.db"
LEGACY_DB_PATH = Path(__file__).resolve().parent.parent / "vostighard.db"   # before 0.2: next to the code


def database_path(legacy=LEGACY_DB_PATH, target=DB_PATH):
    """The user's database, moved once from the project folder where older versions kept it."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() and legacy.exists():
        shutil.move(legacy, target)
    return target

SCHEMA = """
CREATE TABLE IF NOT EXISTS artists (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS albums (
    id        INTEGER PRIMARY KEY,
    artist_id INTEGER NOT NULL REFERENCES artists(id),
    title     TEXT NOT NULL,
    year      INTEGER,
    path      TEXT NOT NULL UNIQUE,
    added     REAL
);

CREATE TABLE IF NOT EXISTS tracks (
    id       INTEGER PRIMARY KEY,
    album_id INTEGER NOT NULL REFERENCES albums(id),
    title    TEXT NOT NULL,
    path     TEXT NOT NULL UNIQUE,
    duration REAL,
    disc     INTEGER NOT NULL DEFAULT 1,
    mtime    REAL
);

CREATE TABLE IF NOT EXISTS collections (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS collection_items (
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL CHECK (kind IN ('artist', 'album', 'track')),
    item_id       INTEGER NOT NULL,
    PRIMARY KEY (collection_id, kind, item_id)
);

CREATE TABLE IF NOT EXISTS collection_exclusions (
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL CHECK (kind IN ('album', 'track')),
    item_id       INTEGER NOT NULL,
    PRIMARY KEY (collection_id, kind, item_id)
);

CREATE TABLE IF NOT EXISTS track_weights (
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    track_id      INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    weight        REAL NOT NULL,
    PRIMARY KEY (collection_id, track_id)
);

CREATE TABLE IF NOT EXISTS play_stats (
    track_id    INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    plays       INTEGER NOT NULL DEFAULT 0,
    last_played REAL
);

CREATE TABLE IF NOT EXISTS loudness (
    track_id INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    lufs     REAL,
    peak     REAL,
    mtime    REAL
);

CREATE TABLE IF NOT EXISTS artist_folders (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artist_folder_members (
    artist_id INTEGER PRIMARY KEY REFERENCES artists(id) ON DELETE CASCADE,
    folder_id INTEGER NOT NULL REFERENCES artist_folders(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS devices (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created    REAL NOT NULL,
    last_seen  REAL,
    guest      INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_albums_artist ON albums(artist_id);
CREATE INDEX IF NOT EXISTS idx_tracks_album ON tracks(album_id);
"""

# Spanish column names used by databases created before the translation.
_RENAMED_COLUMNS = {
    "artists": {"nombre": "name", "ruta": "path"},
    "albums": {"titulo": "title", "anio": "year", "ruta": "path"},
    "tracks": {"titulo": "title", "ruta": "path", "duracion": "duration", "disco": "disc"},
    "collections": {"nombre": "name"},
    "collection_items": {"tipo": "kind"},
}


BUSY_SECONDS = 30


def connect(path=None):
    """WAL: the phone server reading (a song streams for minutes) and the app writing never
    block each other; a write that waits for another write gets BUSY_SECONDS."""
    con = sqlite3.connect(path or database_path(), timeout=BUSY_SECONDS)
    con.execute("PRAGMA journal_mode = WAL")
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    _migrate(con)
    con.executescript(SCHEMA)
    return con


def _columns(con, table):
    return {row["name"] for row in con.execute(f"PRAGMA table_info({table})")}


def _migrate(con):
    for table, renames in _RENAMED_COLUMNS.items():
        columns = _columns(con, table)
        for old, new in renames.items():
            if old in columns:
                con.execute(f"ALTER TABLE {table} RENAME COLUMN {old} TO {new}")
    if _columns(con, "tracks") and "mtime" not in _columns(con, "tracks"):
        con.execute("ALTER TABLE tracks ADD COLUMN mtime REAL")
    if _columns(con, "albums") and "added" not in _columns(con, "albums"):
        # Before this column existed, the newest file of an album says when it arrived.
        con.execute("ALTER TABLE albums ADD COLUMN added REAL")
        con.execute("UPDATE albums SET added = (SELECT MAX(mtime) FROM tracks WHERE album_id = albums.id)")
    if _columns(con, "devices") and "guest" not in _columns(con, "devices"):
        con.execute("ALTER TABLE devices ADD COLUMN guest INTEGER NOT NULL DEFAULT 0")
    con.commit()
