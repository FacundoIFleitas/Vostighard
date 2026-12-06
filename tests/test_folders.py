import shutil

from core import folders as fo
from core.backup import export_collections, import_collections
from core.database import connect
from core.importer import import_library


def ids(con):
    return {row["name"]: row["id"] for row in con.execute("SELECT id, name FROM artists")}


def names(rows):
    return [row["name"] for row in rows]


def test_folder_groups_artists_without_merging_them(con, library):
    import_library(con, library)
    a = ids(con)
    folder = fo.create(con, "Pappo y cía", [a["Pappo's Blues"], a["Pappo"]])
    assert names(fo.members(con, folder)) == ["Pappo", "Pappo's Blues"]
    assert names(fo.loose_artists(con)) == ["Spinetta"]
    assert con.execute("SELECT COUNT(*) FROM artists").fetchone()[0] == 3   # still three artists
    assert fo.folder_of(con, a["Pappo"])["name"] == "Pappo y cía"
    assert [t["title"] for t in fo.tracks(con, folder)] == [
        "01 - Algo ha cambiado", "02 - Hansen", "01 - Stratocaster boogie"]


def test_an_artist_is_in_one_folder_and_empty_folders_go_away(con, library):
    import_library(con, library)
    a = ids(con)
    first = fo.create(con, "Uno", [a["Pappo"]])
    second = fo.create(con, "Dos", [a["Spinetta"]])
    fo.add(con, second, [a["Pappo"]])   # moves it: "Uno" is left empty
    assert names(fo.list_all(con)) == ["Dos"]
    assert fo.folder(con, first) is None
    fo.take_out(con, [a["Pappo"]])
    assert names(fo.members(con, second)) == ["Spinetta"]
    fo.rename(con, second, "Otra")
    assert fo.list_all(con)[0]["name"] == "Otra"
    fo.dissolve(con, second)
    assert fo.list_all(con) == []
    assert len(fo.loose_artists(con)) == 3


def test_deleted_artist_leaves_its_folder(con, library):
    import_library(con, library)
    a = ids(con)
    folder = fo.create(con, "Blues", [a["Pappo"], a["Pappo's Blues"]])
    shutil.rmtree(library / "Pappo's Blues")
    import_library(con, library)
    assert names(fo.members(con, folder)) == ["Pappo"]
    shutil.rmtree(library / "Pappo")
    import_library(con, library)
    assert fo.list_all(con) == []


def test_moved_library_keeps_folders(tmp_path, library):
    con = connect(tmp_path / "db.db")
    import_library(con, library)
    a = ids(con)
    fo.create(con, "Blues", [a["Pappo"], a["Pappo's Blues"]])
    moved = shutil.move(library, tmp_path / "Otra")
    import_library(con, moved, prune_outside=True)
    assert names(fo.members(con, fo.list_all(con)[0]["id"])) == ["Pappo", "Pappo's Blues"]


def test_folders_survive_rebuilding_the_database(tmp_path, library):
    old = connect(tmp_path / "old.db")
    import_library(old, library)
    a = ids(old)
    fo.create(old, "Blues", [a["Pappo"], a["Pappo's Blues"]])
    data = export_collections(old)
    new = connect(tmp_path / "new.db")
    new.execute("INSERT INTO artists (name, path) VALUES ('relleno', '/x')")
    new.commit()
    import_library(new, library)
    assert import_collections(new, data) == []
    assert names(fo.members(new, fo.list_all(new)[0]["id"])) == ["Pappo", "Pappo's Blues"]
