import unicodedata

from core.collection import _TRACK_DETAIL, _TRACK_ORDER

TRACK_LIMIT = 300


def fold(text):
    """Lowercase without accents: 'García' -> 'garcia'."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _match(expression, words):
    """Every word must appear somewhere in 'expression'."""
    sql = " AND ".join(f"fold({expression}) LIKE ? ESCAPE '\\'" for _ in words)
    params = ["%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for w in words]
    return sql, params


def search(con, query):
    """(artists, albums, tracks) matching every word of the query, ignoring case and accents."""
    words = fold(query).split()
    if not words:
        return [], [], []
    con.create_function("fold", 1, fold, deterministic=True)

    sql, params = _match("name", words)
    artists = con.execute(
        f"SELECT id, name, path FROM artists WHERE {sql} ORDER BY name COLLATE NOCASE", params).fetchall()

    sql, params = _match("al.title || ' ' || ar.name", words)
    albums = con.execute(
        "SELECT al.id, al.title, al.year, al.path, ar.id AS artist_id, ar.name AS artist "
        "FROM albums al JOIN artists ar ON ar.id = al.artist_id "
        f"WHERE {sql} ORDER BY ar.name COLLATE NOCASE, al.year", params).fetchall()

    sql, params = _match("t.title || ' ' || al.title || ' ' || ar.name", words)
    tracks = con.execute(f"{_TRACK_DETAIL} WHERE {sql} {_TRACK_ORDER} LIMIT {TRACK_LIMIT}", params).fetchall()
    return artists, albums, tracks
