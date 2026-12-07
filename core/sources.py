"""What can be played as a whole: a collection, album, artist, artist folder, the most played, or a list of tracks
(the pool of something already playing, when it moves to another device)."""
from core import collection as col
from core import folders as fo
from core import stats

MOST_PLAYED_LIMIT = 100


def tracks_by_ids(con, ids):
    found = {}
    ids = list(ids)
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        rows = con.execute(col._TRACK_DETAIL + f" WHERE t.id IN ({','.join('?' * len(chunk))})", chunk)
        found.update((row["id"], row) for row in rows)
    return [found[i] for i in ids if i in found]


def most_played(con, _id=0):
    return tracks_by_ids(con, stats.most_played(con, MOST_PLAYED_LIMIT))


SOURCES = {
    "collection": col.tracks,
    "most_played": most_played,
    "album": col.tracks_of_album,
    "artist": col.tracks_of_artist,
    "folder": fo.tracks,
}


def tracks_of(con, kind, item_id):
    """The tracks of a source, or None if the kind is unknown."""
    source = SOURCES.get(kind)
    return source(con, item_id) if source is not None else None
