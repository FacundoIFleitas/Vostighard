from core import collection as col
from core.importer import import_library


def id_of(con, table, column, value):
    return con.execute(f"SELECT id FROM {table} WHERE {column} = ?", (value,)).fetchone()[0]


def test_tracks_expands_artists_albums_and_loose_tracks(con, library):
    import_library(con, library)
    cid = col.create(con, "Mezcla")
    col.add(con, cid, "artist", id_of(con, "artists", "name", "Pappo"))
    col.add(con, cid, "album", id_of(con, "albums", "title", "Un mañana"))
    col.add(con, cid, "track", id_of(con, "tracks", "title", "suelto"))
    col.add(con, cid, "album", id_of(con, "albums", "title", "Pappo's Blues Vol 1"))
    assert len(col.tracks(con, cid)) == 5


def test_track(con, library):
    import_library(con, library)
    t = col.track(con, id_of(con, "tracks", "title", "suelto"))
    assert t["artist"] == "Spinetta" and t["album"] == "(sueltos)"
    assert col.track(con, 9999) is None


def test_create_is_idempotent_and_delete_cleans_items(con, library):
    import_library(con, library)
    cid = col.create(con, "A")
    assert col.create(con, "A") == cid
    col.add(con, cid, "artist", 1)
    col.delete(con, cid)
    assert con.execute("SELECT COUNT(*) FROM collection_items").fetchone()[0] == 0
