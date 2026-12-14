import sqlite3

from core import folders as fo
from core import library_order as lo
from core import stats
from core.database import connect
from core.importer import import_library


def ids(con, name):
    return con.execute("SELECT id FROM artists WHERE name = ?", (name,)).fetchone()[0]


def names(entries):
    return [(kind, row["name"]) for kind, row in entries]


def test_initial_letters_ignore_accents_and_put_the_rest_under_hash():
    assert [lo.initial(n) for n in ("Ángel", "ñandú", "pappo", "2 Minutos", "(hed) p.e.", "")] == \
        ["A", "N", "P", "#", "#", "#"]


def test_by_name_folders_first_and_accents_sort_with_their_letter(con, library, tmp_path):
    (library / "Ángeles/[1990] Uno").mkdir(parents=True)
    (library / "Ángeles/[1990] Uno/01 - A.flac").write_bytes(b"")
    import_library(con, library)
    fo.create(con, "Zeta", [ids(con, "Spinetta")])
    assert names(lo.entries(con)) == [("folder", "Zeta"), ("artist", "Ángeles"), ("artist", "Pappo"),
                                      ("artist", "Pappo's Blues")]


def test_recent_and_most_played_mix_folders_in(con, library):
    import_library(con, library)
    added = {"Pappo": 100, "Pappo's Blues": 300, "Spinetta": 200}
    for name, when in added.items():
        con.execute("UPDATE albums SET added = ? WHERE artist_id = ?", (when, ids(con, name)))
    fo.create(con, "Blues", [ids(con, "Pappo")])
    assert names(lo.entries(con, lo.RECENT)) == [("artist", "Pappo's Blues"), ("artist", "Spinetta"), ("folder", "Blues")]

    hansen = con.execute("SELECT id FROM tracks WHERE title = '02 - Hansen'").fetchone()[0]
    for _ in range(3):
        stats.record(con, hansen)
    assert names(lo.entries(con, lo.MOST_PLAYED))[0] == ("folder", "Blues")
    members = fo.members(con, fo.list_all(con)[0]["id"])
    assert [a["name"] for a in lo.sort_artists(con, members, lo.MOST_PLAYED)] == ["Pappo"]


def test_a_moved_album_keeps_when_it_arrived(con, library, tmp_path):
    import_library(con, library)
    con.execute("UPDATE albums SET added = 5")
    con.commit()
    moved = library / "Pappo/[1971] Pappo's Blues Vol 1"
    moved.rename(library / "Pappo/Pappo's Blues Vol 1")   # a new path, the same names
    (library / "Otro/[2020] Nuevo").mkdir(parents=True)
    (library / "Otro/[2020] Nuevo/01 - X.flac").write_bytes(b"")
    import_library(con, library)
    added = {r[0]: r[1] for r in con.execute("SELECT title, added FROM albums")}
    assert added["Pappo's Blues Vol 1"] == 5
    assert added["Nuevo"] > 1_000_000_000


def test_old_databases_learn_when_albums_arrived_from_their_files(tmp_path):
    db = tmp_path / "old.db"
    old = sqlite3.connect(db)
    old.executescript("""
        CREATE TABLE artists (id INTEGER PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL UNIQUE);
        CREATE TABLE albums (id INTEGER PRIMARY KEY, artist_id INTEGER NOT NULL, title TEXT NOT NULL,
                             year INTEGER, path TEXT NOT NULL UNIQUE);
        CREATE TABLE tracks (id INTEGER PRIMARY KEY, album_id INTEGER NOT NULL, title TEXT NOT NULL,
                             path TEXT NOT NULL UNIQUE, duration REAL, disc INTEGER, mtime REAL);
        INSERT INTO artists VALUES (1, 'A', '/m/A');
        INSERT INTO albums VALUES (1, 1, 'Uno', NULL, '/m/A/Uno');
        INSERT INTO tracks VALUES (1, 1, 't1', '/m/A/Uno/1.flac', 1, 1, 10), (2, 1, 't2', '/m/A/Uno/2.flac', 1, 1, 30);
    """)
    old.close()
    assert connect(db).execute("SELECT added FROM albums").fetchone()[0] == 30
