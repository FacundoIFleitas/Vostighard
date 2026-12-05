import sqlite3
from pathlib import Path

# La base queda en la raíz del proyecto. Git la ignora (*.db en .gitignore).
DB_PATH = Path(__file__).resolve().parent.parent / "vostighard.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS artists (
    id     INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    ruta   TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS albums (
    id        INTEGER PRIMARY KEY,
    artist_id INTEGER NOT NULL REFERENCES artists(id),
    titulo    TEXT NOT NULL,
    anio      INTEGER,
    ruta      TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS tracks (
    id       INTEGER PRIMARY KEY,
    album_id INTEGER NOT NULL REFERENCES albums(id),
    titulo   TEXT NOT NULL,
    ruta     TEXT NOT NULL UNIQUE,
    duracion REAL,
    disco    INTEGER NOT NULL DEFAULT 1,
    mtime    REAL
);
    CREATE TABLE IF NOT EXISTS collections (
    id     INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS collection_items (
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    tipo          TEXT NOT NULL CHECK (tipo IN ('artist', 'album', 'track')),
    item_id       INTEGER NOT NULL,
    PRIMARY KEY (collection_id, tipo, item_id)
);
    
    CREATE TABLE IF NOT EXISTS track_weights (
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    track_id      INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    weight        REAL NOT NULL,
    PRIMARY KEY (collection_id, track_id)
);

CREATE INDEX IF NOT EXISTS idx_albums_artist ON albums(artist_id);
CREATE INDEX IF NOT EXISTS idx_tracks_album ON tracks(album_id);
"""


def conectar(path=DB_PATH):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    _migrar(con)
    return con


def _migrar(con):
    """Agrega a una base vieja las columnas que se sumaron después."""
    columnas = {f["name"] for f in con.execute("PRAGMA table_info(tracks)")}
    if "mtime" not in columnas:
        # mtime: fecha de modificación del archivo; si no cambió, no se releen los tags
        con.execute("ALTER TABLE tracks ADD COLUMN mtime REAL")
        con.commit()