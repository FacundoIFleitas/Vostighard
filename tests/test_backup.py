from core import collection as col
from core.backup import backup_file, export_collections, import_collections
from core.database import connect
from core.importer import import_library


def test_backup_skips_identical_copies_and_rotates(tmp_path, library):
    db = tmp_path / "v.db"
    con = connect(db)
    import_library(con, library)
    dest = tmp_path / "backups"
    assert backup_file(db, dest) is not None
    assert backup_file(db, dest) is None
    for n in range(5):
        col.create(con, f"C{n}")
        backup_file(db, dest, keep=3)
    assert len(list(dest.glob("vostighard-*.db"))) == 3


def test_backup_without_database_does_nothing(tmp_path):
    assert backup_file(tmp_path / "missing.db", tmp_path / "b") is None


def test_collections_survive_rebuilding_the_database(tmp_path, library):
    old = connect(tmp_path / "old.db")
    import_library(old, library)
    cid = col.create(old, "Pappo")
    pappo = old.execute("SELECT id FROM artists WHERE name = 'Pappo'").fetchone()[0]
    hansen = old.execute("SELECT id FROM tracks WHERE title = '02 - Hansen'").fetchone()[0]
    col.add(old, cid, "artist", pappo)
    col.exclude(old, cid, "track", hansen)
    old.execute("INSERT INTO track_weights VALUES (?, ?, 0.25)",
                (cid, old.execute("SELECT id FROM tracks WHERE title = '01 - Algo ha cambiado'").fetchone()[0]))
    old.commit()
    data = export_collections(old)

    (library / "Spinetta/suelto.mp3").unlink()
    new = connect(tmp_path / "new.db")
    new.execute("INSERT INTO artists (name, path) VALUES ('relleno', '/x')")   # ids shift
    new.commit()
    import_library(new, library)
    assert import_collections(new, data) == []

    cid2 = col.create(new, "Pappo")
    assert [t["title"] for t in col.tracks(new, cid2)] == ["01 - Algo ha cambiado"]
    weights = {r[0]: r[1] for r in new.execute(
        "SELECT t.title, w.weight FROM track_weights w JOIN tracks t ON t.id = w.track_id")}
    assert weights == {"01 - Algo ha cambiado": 0.25}


def test_import_reports_missing_paths(tmp_path, library, con):
    import_library(con, library)
    data = {"version": 1, "collections": [
        {"name": "X", "items": [{"kind": "album", "path": "/no/existe"}], "exclusions": [], "weights": {}}]}
    assert import_collections(con, data) == ["/no/existe"]
