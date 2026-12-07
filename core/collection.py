KINDS = ("artist", "album", "track")

_TRACK_DETAIL = """
    SELECT t.id, t.title, t.path, t.duration,
           al.id AS album_id, al.title AS album, al.year, al.path AS album_path,
           ar.id AS artist_id, ar.name AS artist
    FROM tracks t
    JOIN albums al ON al.id = t.album_id
    JOIN artists ar ON ar.id = al.artist_id
"""
_TRACK_ORDER = " ORDER BY ar.name COLLATE NOCASE, al.year, al.id, t.disc, t.path"


def create(con, name):
    """Create the collection if needed and return its id."""
    con.execute("INSERT OR IGNORE INTO collections (name) VALUES (?)", (name,))
    con.commit()
    return con.execute("SELECT id FROM collections WHERE name = ?", (name,)).fetchone()["id"]


def rename(con, collection_id, name):
    con.execute("UPDATE collections SET name = ? WHERE id = ?", (name, collection_id))
    con.commit()


def delete(con, collection_id):
    con.execute("DELETE FROM collections WHERE id = ?", (collection_id,))
    con.commit()


def name_of(con, collection_id):
    return con.execute("SELECT name FROM collections WHERE id = ?", (collection_id,)).fetchone()["name"]


def list_all(con):
    return con.execute(
        "SELECT c.id, c.name, COUNT(i.item_id) AS items "
        "FROM collections c LEFT JOIN collection_items i ON i.collection_id = c.id "
        "GROUP BY c.id ORDER BY c.name"
    ).fetchall()


def add(con, collection_id, kind, item_id):
    if kind not in KINDS:
        raise ValueError(f"invalid kind: {kind}")
    con.execute(
        "INSERT OR IGNORE INTO collection_items (collection_id, kind, item_id) VALUES (?, ?, ?)",
        (collection_id, kind, item_id),
    )
    include(con, collection_id, kind, item_id)


def remove(con, collection_id, kind, item_id):
    """Remove a top-level item, together with the exclusions made inside it."""
    con.execute(
        "DELETE FROM collection_items WHERE collection_id = ? AND kind = ? AND item_id = ?",
        (collection_id, kind, item_id),
    )
    include_inside(con, collection_id, kind, item_id)


def include_inside(con, collection_id, kind, item_id):
    """Forget the exclusions made inside an artist or album."""
    if kind == "artist":
        albums = "SELECT id FROM albums WHERE artist_id = :i"
    elif kind == "album":
        albums = "SELECT :i"
    else:
        albums = None
    if albums:
        con.execute(
            f"DELETE FROM collection_exclusions WHERE collection_id = :c AND ("
            f"(kind = 'album' AND item_id IN ({albums})) OR "
            f"(kind = 'track' AND item_id IN (SELECT id FROM tracks WHERE album_id IN ({albums}))))",
            {"c": collection_id, "i": item_id},
        )
    con.commit()


def exclude(con, collection_id, kind, item_id):
    """Hide an album or track that is in the collection through its artist or album."""
    if kind not in ("album", "track"):
        raise ValueError(f"only albums and tracks can be excluded: {kind}")
    con.execute(
        "INSERT OR IGNORE INTO collection_exclusions (collection_id, kind, item_id) VALUES (?, ?, ?)",
        (collection_id, kind, item_id),
    )
    con.commit()


def include(con, collection_id, kind, item_id):
    con.execute(
        "DELETE FROM collection_exclusions WHERE collection_id = ? AND kind = ? AND item_id = ?",
        (collection_id, kind, item_id),
    )
    con.commit()


def exclusions(con, collection_id):
    """{(kind, item_id)} excluded in the collection."""
    return {(row["kind"], row["item_id"]) for row in con.execute(
        "SELECT kind, item_id FROM collection_exclusions WHERE collection_id = ?", (collection_id,))}


def items(con, collection_id):
    """What was added to the collection, as is: (artists, albums, loose tracks)."""
    artists = con.execute(
        "SELECT a.id, a.name FROM collection_items i "
        "JOIN artists a ON a.id = i.item_id "
        "WHERE i.collection_id = ? AND i.kind = 'artist' "
        "ORDER BY a.name COLLATE NOCASE",
        (collection_id,),
    ).fetchall()
    albums = con.execute(
        "SELECT al.id, al.title, al.year, ar.id AS artist_id, ar.name AS artist "
        "FROM collection_items i "
        "JOIN albums al ON al.id = i.item_id "
        "JOIN artists ar ON ar.id = al.artist_id "
        "WHERE i.collection_id = ? AND i.kind = 'album' "
        "ORDER BY ar.name COLLATE NOCASE, al.year, al.title COLLATE NOCASE",
        (collection_id,),
    ).fetchall()
    tracks_ = con.execute(
        _TRACK_DETAIL
        + " WHERE t.id IN (SELECT item_id FROM collection_items "
        "WHERE collection_id = ? AND kind = 'track')"
        + _TRACK_ORDER,
        (collection_id,),
    ).fetchall()
    return artists, albums, tracks_


def tracks(con, collection_id):
    """Every track in the collection: loose tracks, plus the tracks of its albums and
    artists that were not excluded."""
    return con.execute(
        _TRACK_DETAIL + """
        WHERE t.id IN (SELECT item_id FROM collection_items
                       WHERE collection_id = :c AND kind = 'track')
           OR ((t.album_id IN (SELECT item_id FROM collection_items
                               WHERE collection_id = :c AND kind = 'album')
                OR al.artist_id IN (SELECT item_id FROM collection_items
                                    WHERE collection_id = :c AND kind = 'artist'))
               AND t.album_id NOT IN (SELECT item_id FROM collection_exclusions
                                      WHERE collection_id = :c AND kind = 'album')
               AND t.id NOT IN (SELECT item_id FROM collection_exclusions
                                WHERE collection_id = :c AND kind = 'track'))
        """ + _TRACK_ORDER,
        {"c": collection_id},
    ).fetchall()


def artists(con):
    return con.execute("SELECT id, name, path FROM artists ORDER BY name COLLATE NOCASE").fetchall()


def artist(con, artist_id):
    return con.execute("SELECT id, name, path FROM artists WHERE id = ?", (artist_id,)).fetchone()


def album(con, album_id):
    return con.execute(
        "SELECT id, artist_id, title, year, path FROM albums WHERE id = ?", (album_id,)
    ).fetchone()


def albums_of_artist(con, artist_id):
    return con.execute(
        "SELECT id, title, year, path FROM albums WHERE artist_id = ? "
        "ORDER BY year, title COLLATE NOCASE",
        (artist_id,),
    ).fetchall()


def tracks_of_album(con, album_id):
    return con.execute(_TRACK_DETAIL + " WHERE al.id = ?" + _TRACK_ORDER, (album_id,)).fetchall()


def tracks_of_artist(con, artist_id):
    return con.execute(_TRACK_DETAIL + " WHERE ar.id = ?" + _TRACK_ORDER, (artist_id,)).fetchall()


def track(con, track_id):
    return con.execute(_TRACK_DETAIL + " WHERE t.id = ?", (track_id,)).fetchone()


_IN_COLLECTION = {
    "artist": """
        EXISTS (SELECT 1 FROM collection_items i
                WHERE i.collection_id = c.id AND i.kind = 'artist' AND i.item_id = :id)""",
    "album": """
        EXISTS (SELECT 1 FROM collection_items i
                WHERE i.collection_id = c.id AND i.kind = 'album' AND i.item_id = :id)
        OR (EXISTS (SELECT 1 FROM collection_items i JOIN albums al ON al.artist_id = i.item_id
                    WHERE i.collection_id = c.id AND i.kind = 'artist' AND al.id = :id)
            AND NOT EXISTS (SELECT 1 FROM collection_exclusions e
                            WHERE e.collection_id = c.id AND e.kind = 'album' AND e.item_id = :id))""",
    "track": """
        EXISTS (SELECT 1 FROM collection_items i
                WHERE i.collection_id = c.id AND i.kind = 'track' AND i.item_id = :id)
        OR ((EXISTS (SELECT 1 FROM collection_items i JOIN tracks t ON t.album_id = i.item_id
                     WHERE i.collection_id = c.id AND i.kind = 'album' AND t.id = :id)
             OR EXISTS (SELECT 1 FROM collection_items i
                        JOIN albums al ON al.artist_id = i.item_id
                        JOIN tracks t ON t.album_id = al.id
                        WHERE i.collection_id = c.id AND i.kind = 'artist' AND t.id = :id))
            AND NOT EXISTS (SELECT 1 FROM collection_exclusions e JOIN tracks t ON t.album_id = e.item_id
                            WHERE e.collection_id = c.id AND e.kind = 'album' AND t.id = :id)
            AND NOT EXISTS (SELECT 1 FROM collection_exclusions e
                            WHERE e.collection_id = c.id AND e.kind = 'track' AND e.item_id = :id))""",
}


def collections_with(con, kind, item_id):
    """Collections where the artist, album or track currently is, directly or through
    its artist/album."""
    return con.execute(
        f"SELECT c.id, c.name FROM collections c WHERE {_IN_COLLECTION[kind]} ORDER BY c.name",
        {"id": item_id},
    ).fetchall()


def take_out(con, collection_id, kind, item_id):
    """Make the item leave the collection: drop it if it was added directly, and exclude
    it if it is still there through its artist or album."""
    remove(con, collection_id, kind, item_id)
    if kind != "artist" and any(c["id"] == collection_id for c in collections_with(con, kind, item_id)):
        exclude(con, collection_id, kind, item_id)


def tracks_of(con, kind, item_id):
    if kind == "artist":
        return tracks_of_artist(con, item_id)
    if kind == "album":
        return tracks_of_album(con, item_id)
    t = track(con, item_id)
    return [t] if t is not None else []


def title_key(title):
    """Comparable form of a title: no accents, case, punctuation or leading track number."""
    from core.search import fold
    words = "".join(c if c.isalnum() else " " for c in fold(title)).split()
    if len(words) > 1 and words[0].isdigit():
        words = words[1:]
    return " ".join(words)


def overlap(con, collection_id, refs):
    """What adding refs [(kind, id)] would repeat. Returns (adding, already, same_name):
    every track of refs, the ones already in the collection, and (new track, track in
    the collection) pairs of the same artist and title but another file."""
    inside = tracks(con, collection_id)
    ids = {t["id"] for t in inside}
    by_name = {(t["artist_id"], title_key(t["title"])): t for t in inside}
    adding = {}
    for kind, item_id in refs:
        for t in tracks_of(con, kind, item_id):
            adding.setdefault(t["id"], t)
    adding = list(adding.values())
    already = [t for t in adding if t["id"] in ids]
    same_name = [(t, by_name[key]) for t in adding
                 if t["id"] not in ids and (key := (t["artist_id"], title_key(t["title"]))) in by_name]
    return adding, already, same_name


def missing_refs(con, collection_id, refs):
    """The fewest refs that add only what the collection doesn't have yet: an artist with
    an album already in becomes its other albums, an album with some tracks in becomes
    its missing tracks."""
    inside = {t["id"] for t in tracks(con, collection_id)}

    def album_refs(album_id):
        album_tracks = tracks_of_album(con, album_id)
        missing = [t for t in album_tracks if t["id"] not in inside]
        if len(missing) == len(album_tracks):
            return [("album", album_id)]
        return [("track", t["id"]) for t in missing]

    out = []
    for kind, item_id in refs:
        if kind == "artist":
            parts = [r for a in albums_of_artist(con, item_id) for r in album_refs(a["id"])]
            whole = all(k == "album" for k, _ in parts) and len(parts) == len(albums_of_artist(con, item_id))
            out += [("artist", item_id)] if whole else parts
        elif kind == "album":
            out += album_refs(item_id)
        elif item_id not in inside:
            out.append((kind, item_id))
    return list(dict.fromkeys(out))


def is_direct(con, collection_id, kind, item_id):
    return con.execute("SELECT 1 FROM collection_items WHERE collection_id = ? AND kind = ? AND item_id = ?",
                       (collection_id, kind, item_id)).fetchone() is not None


def absorb(con, collection_id, refs):
    """Drop the items added on their own that are now inside an added artist or album,
    so the collection shows them once."""
    for kind, item_id in refs:
        if kind == "artist":
            con.execute(
                "DELETE FROM collection_items WHERE collection_id = :c AND ("
                "(kind = 'album' AND item_id IN (SELECT id FROM albums WHERE artist_id = :i)) OR "
                "(kind = 'track' AND item_id IN (SELECT t.id FROM tracks t JOIN albums al ON al.id = t.album_id "
                "WHERE al.artist_id = :i)))", {"c": collection_id, "i": item_id})
        elif kind == "album":
            con.execute("DELETE FROM collection_items WHERE collection_id = ? AND kind = 'track' "
                        "AND item_id IN (SELECT id FROM tracks WHERE album_id = ?)", (collection_id, item_id))
    con.commit()


def add_refs(con, collection_id, refs, skip_repeated=False):
    """Add refs [(kind, id)]; with skip_repeated, only what is not there yet (by file, or by
    artist and title from another disc). Returns how many tracks the collection gained."""
    leave_out = []
    if skip_repeated:
        _adding, _already, same_name = overlap(con, collection_id, refs)
        refs = missing_refs(con, collection_id, refs)
        leave_out = [new for new, _ in same_name]
    before = len(tracks(con, collection_id))
    for kind, item_id in refs:
        add(con, collection_id, kind, item_id)
        include_inside(con, collection_id, kind, item_id)
    absorb(con, collection_id, refs)
    for t in leave_out:
        take_out(con, collection_id, "track", t["id"])
    con.commit()
    return len(tracks(con, collection_id)) - before
