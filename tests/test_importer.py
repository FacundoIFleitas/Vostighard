import os
import sqlite3

import pytest

from core import collection as col
from core.database import connect
from core.importer import import_library, split_year


@pytest.mark.parametrize("name, expected", [
    ("[1995] Algo", (1995, "Algo")),
    ("(1973) Vol 3", (1973, "Vol 3")),
    ("2006 - Un mañana", (2006, "Un mañana")),
    ("[1982 Remaster] Pubis", (1982, "Pubis")),
    ("Sin año", (None, "Sin año")),
])
def test_split_year(name, expected):
    assert split_year(name) == expected


def names(con, table, column="name"):
    return sorted(row[0] for row in con.execute(f"SELECT {column} FROM {table}"))


def count(con, table):
    return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_library_structure(con, library):
    import_library(con, library)
    assert names(con, "artists") == ["Pappo", "Pappo's Blues", "Spinetta"]
    assert names(con, "albums", "title") == ["(sueltos)", "Pappo's Blues Vol 1", "Un mañana", "Vol 3"]
    discs = con.execute(
        "SELECT t.disc FROM tracks t JOIN albums a ON a.id = t.album_id "
        "WHERE a.title = 'Un mañana' ORDER BY t.disc").fetchall()
    assert [d[0] for d in discs] == [1, 2]
    assert count(con, "tracks") == 6


def test_reimport_does_not_duplicate_or_reread(con, library):
    import_library(con, library)
    r = import_library(con, library)
    assert r["new"] == r["updated"] == r["deleted"] == 0
    assert count(con, "tracks") == 6


def test_deletes_missing_files_and_cleans_collections(con, library):
    import_library(con, library)
    cid = col.create(con, "Prueba")
    album_id = con.execute("SELECT id FROM albums WHERE title = 'Vol 3'").fetchone()[0]
    col.add(con, cid, "album", album_id)

    (library / "Pappo's Blues/(1973) Vol 3/01 - Stratocaster boogie.flac").unlink()
    r = import_library(con, library)

    assert r["deleted"] == 1
    assert "Pappo's Blues" not in names(con, "artists")
    assert col.items(con, cid) == ([], [], [])


def test_modified_file_is_reread_keeping_its_id(con, library):
    import_library(con, library)
    path = library / "Pappo/[1971] Pappo's Blues Vol 1/02 - Hansen.flac"
    track_id = con.execute("SELECT id FROM tracks WHERE path = ?", (str(path),)).fetchone()[0]
    os.utime(path, (1, 1))
    assert import_library(con, library)["updated"] == 1
    assert con.execute("SELECT id FROM tracks WHERE path = ?", (str(path),)).fetchone()[0] == track_id


def test_missing_folder_raises(con, tmp_path):
    with pytest.raises(FileNotFoundError):
        import_library(con, tmp_path / "missing")


def test_empty_folder_deletes_nothing(con, library, tmp_path):
    import_library(con, library)
    empty = tmp_path / "empty"
    empty.mkdir()
    import_library(con, empty)
    assert count(con, "tracks") == 6


def test_old_spanish_database_is_migrated(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE artists (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, ruta TEXT NOT NULL UNIQUE);
        CREATE TABLE albums (id INTEGER PRIMARY KEY, artist_id INTEGER NOT NULL REFERENCES artists(id),
                             titulo TEXT NOT NULL, anio INTEGER, ruta TEXT NOT NULL UNIQUE);
        CREATE TABLE tracks (id INTEGER PRIMARY KEY, album_id INTEGER NOT NULL REFERENCES albums(id),
                             titulo TEXT NOT NULL, ruta TEXT NOT NULL UNIQUE, duracion REAL,
                             disco INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE collections (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL UNIQUE);
        CREATE TABLE collection_items (
            collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
            tipo TEXT NOT NULL CHECK (tipo IN ('artist', 'album', 'track')),
            item_id INTEGER NOT NULL, PRIMARY KEY (collection_id, tipo, item_id));
        INSERT INTO artists VALUES (1, 'Almendra', '/m/Almendra');
        INSERT INTO albums VALUES (1, 1, 'Almendra II', 1970, '/m/Almendra/II');
        INSERT INTO tracks VALUES (1, 1, 'Rutas argentinas', '/m/Almendra/II/01.flac', 200.0, 1);
        INSERT INTO collections VALUES (1, 'Rock');
        INSERT INTO collection_items VALUES (1, 'artist', 1);
    """)
    old.close()

    con = connect(path)
    t = col.track(con, 1)
    assert (t["title"], t["artist"], t["album"], t["year"]) == ("Rutas argentinas", "Almendra", "Almendra II", 1970)
    assert [t["id"] for t in col.tracks(con, 1)] == [1]
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO collection_items VALUES (1, 'wrong', 1)")


def test_progress_reports_each_album_and_can_stop(con, library):
    calls = []
    import_library(con, library, lambda done, total: calls.append((done, total)))
    total = calls[0][1]
    assert calls == [(n, total) for n in range(1, total + 1)]

    class Stop(Exception):
        pass

    def stop_after_first(done, total):
        raise Stop

    con.execute("DELETE FROM tracks")
    try:
        import_library(con, library, stop_after_first)
    except Stop:
        pass
    albums = con.execute("SELECT COUNT(DISTINCT album_id) FROM tracks").fetchone()[0]
    assert albums == 1


def track_id(con, title):
    return con.execute("SELECT id FROM tracks WHERE title = ?", (title,)).fetchone()[0]


def test_renamed_album_folder_keeps_collections_weights_and_plays(con, library):
    from core import stats, weights
    import_library(con, library)
    cid = col.create(con, "Prueba")
    album = con.execute("SELECT id FROM albums WHERE title = 'Pappo''s Blues Vol 1'").fetchone()[0]
    col.add(con, cid, "album", album)
    col.exclude(con, cid, "track", track_id(con, "01 - Algo ha cambiado"))
    hansen = track_id(con, "02 - Hansen")
    col.add(con, cid, "track", hansen)
    weights.save(con, cid, {hansen: 0.25})
    stats.record(con, hansen, when=100)
    stats.record(con, hansen, when=200)

    (library / "Pappo/[1971] Pappo's Blues Vol 1").rename(library / "Pappo/(1971) Pappo's Blues Vol 1")
    r = import_library(con, library)

    assert (r["new"], r["deleted"], r["moved"]) == (2, 0, 2)
    new_hansen = track_id(con, "02 - Hansen")
    new_album = con.execute("SELECT id FROM albums WHERE title = 'Pappo''s Blues Vol 1'").fetchone()[0]
    assert new_hansen != hansen
    assert {("album", new_album), ("track", new_hansen)} <= {
        (row["kind"], row["item_id"]) for row in con.execute("SELECT kind, item_id FROM collection_items")}
    assert col.exclusions(con, cid) == {("track", track_id(con, "01 - Algo ha cambiado"))}
    assert weights.load(con, cid) == {new_hansen: 0.25}
    assert stats.of_tracks(con, [new_hansen]) == {new_hansen: (2, 200)}


def test_library_moved_to_another_folder_keeps_everything(con, library, tmp_path):
    import_library(con, library)
    cid = col.create(con, "Prueba")
    col.add(con, cid, "artist", con.execute("SELECT id FROM artists WHERE name = 'Spinetta'").fetchone()[0])
    moved = tmp_path / "Disco nuevo" / "Musica"
    moved.parent.mkdir()
    library.rename(moved)

    r = import_library(con, moved, prune_outside=True)

    assert r["deleted"] == 0 and r["moved"] == count(con, "tracks")
    assert all(p.startswith(str(moved)) for p in names(con, "tracks", "path"))
    assert len(col.tracks(con, cid)) == 3


def test_vanished_track_is_deleted_even_if_another_appears(con, library):
    import_library(con, library)
    (library / "Pappo/[1971] Pappo's Blues Vol 1/02 - Hansen.flac").unlink()
    (library / "Pappo/[1971] Pappo's Blues Vol 1/03 - Otro.flac").write_bytes(b"")
    r = import_library(con, library)
    assert (r["new"], r["deleted"], r["moved"]) == (1, 1, 0)


def test_guess_root(con, library):
    from core.importer import guess_root
    assert guess_root(con) is None
    import_library(con, library)
    assert guess_root(con) == str(library)


def test_old_database_next_to_the_code_moves_to_the_data_folder(tmp_path):
    from core.database import database_path
    legacy, target = tmp_path / "proyecto" / "vostighard.db", tmp_path / "datos" / "vostighard.db"
    legacy.parent.mkdir()
    legacy.write_bytes(b"base vieja")
    assert database_path(legacy, target) == target
    assert target.read_bytes() == b"base vieja" and not legacy.exists()
    legacy.write_bytes(b"otra")                       # never overwrites an existing database
    database_path(legacy, target)
    assert target.read_bytes() == b"base vieja"


def test_first_run_creates_the_data_folder(tmp_path):
    from core.database import connect, database_path
    target = database_path(tmp_path / "no-hay", tmp_path / "nuevo" / "datos" / "vostighard.db")
    connect(target).close()
    assert target.exists()
