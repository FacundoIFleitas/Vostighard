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


def track_titles(con, cid):
    return sorted(t["title"] for t in col.tracks(con, cid))


def test_excluded_album_and_track_leave_the_artist(con, library):
    import_library(con, library)
    cid = col.create(con, "Spinetta")
    col.add(con, cid, "artist", id_of(con, "artists", "name", "Spinetta"))
    assert track_titles(con, cid) == ["01 - Tema A", "01 - Tema B", "suelto"]

    col.exclude(con, cid, "album", id_of(con, "albums", "title", "(sueltos)"))
    col.exclude(con, cid, "track", id_of(con, "tracks", "title", "01 - Tema B"))
    assert track_titles(con, cid) == ["01 - Tema A"]

    col.include(con, cid, "track", id_of(con, "tracks", "title", "01 - Tema B"))
    assert track_titles(con, cid) == ["01 - Tema A", "01 - Tema B"]


def test_exclusions_are_per_collection(con, library):
    import_library(con, library)
    pappo = id_of(con, "artists", "name", "Pappo")
    a, b = col.create(con, "A"), col.create(con, "B")
    col.add(con, a, "artist", pappo)
    col.add(con, b, "artist", pappo)
    col.exclude(con, a, "track", id_of(con, "tracks", "title", "02 - Hansen"))
    assert len(col.tracks(con, a)) == 1
    assert len(col.tracks(con, b)) == 2


def test_adding_an_excluded_item_includes_it_again(con, library):
    import_library(con, library)
    cid = col.create(con, "Pappo")
    col.add(con, cid, "artist", id_of(con, "artists", "name", "Pappo"))
    hansen = id_of(con, "tracks", "title", "02 - Hansen")
    col.exclude(con, cid, "track", hansen)
    col.add(con, cid, "track", hansen)
    assert len(col.tracks(con, cid)) == 2
    assert col.exclusions(con, cid) == set()


def test_removing_the_artist_forgets_its_exclusions(con, library):
    import_library(con, library)
    cid = col.create(con, "Pappo")
    pappo = id_of(con, "artists", "name", "Pappo")
    col.add(con, cid, "artist", pappo)
    col.exclude(con, cid, "track", id_of(con, "tracks", "title", "02 - Hansen"))
    col.remove(con, cid, "artist", pappo)
    assert col.exclusions(con, cid) == set()
    col.add(con, cid, "artist", pappo)
    assert len(col.tracks(con, cid)) == 2


def test_explicit_track_survives_album_exclusion(con, library):
    import_library(con, library)
    cid = col.create(con, "Mezcla")
    col.add(con, cid, "artist", id_of(con, "artists", "name", "Pappo"))
    col.add(con, cid, "track", id_of(con, "tracks", "title", "02 - Hansen"))
    col.exclude(con, cid, "album", id_of(con, "albums", "title", "Pappo's Blues Vol 1"))
    assert track_titles(con, cid) == ["02 - Hansen"]


def collection_names(con, kind, item_id):
    return [c["name"] for c in col.collections_with(con, kind, item_id)]


def test_collections_with_follows_artist_album_and_exclusions(con, library):
    import_library(con, library)
    pappo = id_of(con, "artists", "name", "Pappo")
    vol1 = id_of(con, "albums", "title", "Pappo's Blues Vol 1")
    hansen = id_of(con, "tracks", "title", "02 - Hansen")
    by_artist, by_album, by_track = col.create(con, "Artista"), col.create(con, "Disco"), col.create(con, "Tema")
    col.add(con, by_artist, "artist", pappo)
    col.add(con, by_album, "album", vol1)
    col.add(con, by_track, "track", hansen)

    assert collection_names(con, "artist", pappo) == ["Artista"]
    assert collection_names(con, "album", vol1) == ["Artista", "Disco"]
    assert collection_names(con, "track", hansen) == ["Artista", "Disco", "Tema"]

    col.exclude(con, by_artist, "track", hansen)
    assert collection_names(con, "track", hansen) == ["Disco", "Tema"]


def test_take_out_removes_direct_items_and_excludes_inherited_ones(con, library):
    import_library(con, library)
    pappo = id_of(con, "artists", "name", "Pappo")
    vol1 = id_of(con, "albums", "title", "Pappo's Blues Vol 1")
    hansen = id_of(con, "tracks", "title", "02 - Hansen")
    cid = col.create(con, "Pappo")
    col.add(con, cid, "artist", pappo)
    col.add(con, cid, "track", hansen)

    col.take_out(con, cid, "track", hansen)
    assert collection_names(con, "track", hansen) == []
    assert len(col.tracks(con, cid)) == 1

    col.take_out(con, cid, "album", vol1)
    assert col.tracks(con, cid) == []
    assert collection_names(con, "artist", pappo) == ["Pappo"]

    col.take_out(con, cid, "artist", pappo)
    assert col.items(con, cid) == ([], [], []) and col.exclusions(con, cid) == set()


def test_overlap_finds_same_files_and_same_titles(con, tmp_path):
    root = tmp_path / "Musica"
    for f in ["Almendra/[1969] Almendra/01 - Muchacha (ojos de papel).flac",
              "Almendra/[1969] Almendra/02 - Color humano.flac",
              "Almendra/[1980] En vivo/01 - Muchacha (Ojos de Papel).flac",
              "Almendra/[1980] En vivo/02 - Rutas argentinas.flac",
              "Spinetta/[1990] Otro/01 - Muchacha (ojos de papel).flac"]:
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_bytes(b"")
    import_library(con, root)
    cid = col.create(con, "A")
    studio = id_of(con, "albums", "title", "Almendra")
    live = id_of(con, "albums", "title", "En vivo")
    col.add(con, cid, "album", studio)

    adding, already, same = col.overlap(con, cid, [("album", studio)])
    assert len(adding) == len(already) == 2 and same == []

    adding, already, same = col.overlap(con, cid, [("album", live)])
    assert already == []
    assert [(new["album"], old["album"]) for new, old in same] == [("En vivo", "Almendra")]

    other = id_of(con, "albums", "title", "Otro")
    assert col.overlap(con, cid, [("album", other)])[2] == []   # same title, another artist


def test_title_key_ignores_accents_case_punctuation_and_track_number():
    assert col.title_key("03 - Canción  para mi muerte!") == col.title_key("cancion para mi muerte")
    assert col.title_key("1999") == "1999"


def test_missing_refs_and_absorb(con, library):
    import_library(con, library)
    cid = col.create(con, "A")
    spinetta = id_of(con, "artists", "name", "Spinetta")
    manana = id_of(con, "albums", "title", "Un mañana")
    loose = id_of(con, "tracks", "title", "suelto")
    tema_a = con.execute("SELECT id FROM tracks WHERE title LIKE '%Tema A'").fetchone()[0]
    tema_b = con.execute("SELECT id FROM tracks WHERE title LIKE '%Tema B'").fetchone()[0]
    assert col.missing_refs(con, cid, [("artist", spinetta)]) == [("artist", spinetta)]

    col.add(con, cid, "track", tema_a)
    refs = col.missing_refs(con, cid, [("artist", spinetta)])
    assert ("track", tema_b) in refs
    assert ("album", id_of(con, "albums", "title", "(sueltos)")) in refs and len(refs) == 2
    assert col.missing_refs(con, cid, [("track", tema_a)]) == []

    col.add(con, cid, "album", manana)
    col.add(con, cid, "artist", spinetta)
    col.absorb(con, cid, [("artist", spinetta)])
    artists, albums, loose_tracks = col.items(con, cid)
    assert [a["id"] for a in artists] == [spinetta] and not albums and not loose_tracks
    assert col.is_direct(con, cid, "artist", spinetta) and not col.is_direct(con, cid, "track", loose)
