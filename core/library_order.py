"""The library grid's entries (artist folders and loose artists) in the chosen order."""
from core import folders as fo
from core.search import fold

BY_NAME, RECENT, MOST_PLAYED = "name", "recent", "plays"


def initial(name):
    """The letter an entry files under: A-Z without accents, or '#'."""
    first = fold(name).lstrip()[:1].upper()
    return first if "A" <= first <= "Z" else "#"


def entries(con, order=BY_NAME):
    """[(kind, row)] with kind "folder" or "artist". By name, folders come first; otherwise
    everything mixes, a folder counting as its newest artist or as all its plays together."""
    folders = fo.list_all(con)
    artists = fo.loose_artists(con)
    if order == BY_NAME:
        return ([("folder", f) for f in sorted(folders, key=lambda f: fold(f["name"]))]
                + [("artist", a) for a in sorted(artists, key=lambda a: fold(a["name"]))])
    value, combine = _values(con, order)
    rows = [("artist", a, value.get(a["id"], 0)) for a in artists]
    for f in folders:
        rows.append(("folder", f, combine([value.get(a["id"], 0) for a in fo.members(con, f["id"])] or [0])))
    rows.sort(key=lambda r: (-r[2], fold(r[1]["name"])))
    return [(kind, row) for kind, row, _ in rows]


def sort_artists(con, artists, order=BY_NAME):
    """Artist rows (a folder's members) in the chosen order."""
    if order == BY_NAME:
        return sorted(artists, key=lambda a: fold(a["name"]))
    value, _ = _values(con, order)
    return sorted(artists, key=lambda a: (-value.get(a["id"], 0), fold(a["name"])))


def _values(con, order):
    """{artist_id: when its newest album arrived, or how many plays it has}, and how a folder adds them up."""
    if order == RECENT:
        return {r[0]: r[1] or 0 for r in con.execute("SELECT artist_id, MAX(added) FROM albums GROUP BY artist_id")}, max
    return {r[0]: r[1] for r in con.execute(
        "SELECT al.artist_id, SUM(s.plays) FROM play_stats s JOIN tracks t ON t.id = s.track_id "
        "JOIN albums al ON al.id = t.album_id GROUP BY al.artist_id")}, sum
