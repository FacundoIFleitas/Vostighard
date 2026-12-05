from core.importer import import_library
from core.search import fold, search


def test_fold_ignores_case_and_accents():
    assert fold("García ÑANDÚ") == "garcia nandu"


def test_search_matches_every_word_across_fields(con, library):
    import_library(con, library)
    artists, albums, tracks = search(con, "pappo")
    assert [a["name"] for a in artists] == ["Pappo", "Pappo's Blues"]
    assert len(albums) == 2 and len(tracks) == 3

    _, _, tracks = search(con, "pappo hansen")
    assert [t["title"] for t in tracks] == ["02 - Hansen"]

    _, albums, _ = search(con, "MANANA")
    assert [a["title"] for a in albums] == ["Un mañana"]


def test_search_empty_and_special_characters(con, library):
    import_library(con, library)
    assert search(con, "   ") == ([], [], [])
    assert search(con, "%") == ([], [], [])
    assert search(con, "_") == ([], [], [])
