"""Folders that group artists in the library view. Only for tidying up: a folder is not
a collection and never merges its artists. An artist is in at most one folder."""
from core import collection as col


def list_all(con):
    return con.execute(
        "SELECT f.id, f.name, COUNT(m.artist_id) AS count FROM artist_folders f "
        "JOIN artist_folder_members m ON m.folder_id = f.id GROUP BY f.id ORDER BY f.name COLLATE NOCASE"
    ).fetchall()


def folder(con, folder_id):
    return con.execute("SELECT id, name FROM artist_folders WHERE id = ?", (folder_id,)).fetchone()


def members(con, folder_id):
    return con.execute(
        "SELECT a.id, a.name, a.path FROM artists a JOIN artist_folder_members m ON m.artist_id = a.id "
        "WHERE m.folder_id = ? ORDER BY a.name COLLATE NOCASE", (folder_id,)).fetchall()


def loose_artists(con):
    """Artists that are not inside any folder."""
    return con.execute(
        "SELECT id, name, path FROM artists WHERE id NOT IN (SELECT artist_id FROM artist_folder_members) "
        "ORDER BY name COLLATE NOCASE").fetchall()


def folder_of(con, artist_id):
    return con.execute(
        "SELECT f.id, f.name FROM artist_folders f JOIN artist_folder_members m ON m.folder_id = f.id "
        "WHERE m.artist_id = ?", (artist_id,)).fetchone()


def create(con, name, artist_ids):
    folder_id = con.execute("INSERT INTO artist_folders (name) VALUES (?)", (name,)).lastrowid
    add(con, folder_id, artist_ids)
    return folder_id


def add(con, folder_id, artist_ids):
    """Put artists in a folder (moving them out of any other one)."""
    con.executemany(
        "INSERT INTO artist_folder_members (artist_id, folder_id) VALUES (?, ?) "
        "ON CONFLICT(artist_id) DO UPDATE SET folder_id = excluded.folder_id",
        [(a, folder_id) for a in artist_ids])
    prune(con)


def take_out(con, artist_ids):
    con.executemany("DELETE FROM artist_folder_members WHERE artist_id = ?", [(a,) for a in artist_ids])
    prune(con)


def rename(con, folder_id, name):
    con.execute("UPDATE artist_folders SET name = ? WHERE id = ?", (name, folder_id))
    con.commit()


def dissolve(con, folder_id):
    """Delete the folder; its artists go back to the library (no music is touched)."""
    con.execute("DELETE FROM artist_folders WHERE id = ?", (folder_id,))
    con.commit()


def prune(con):
    """Delete folders left empty."""
    con.execute("DELETE FROM artist_folders WHERE id NOT IN (SELECT folder_id FROM artist_folder_members)")
    con.commit()


def tracks(con, folder_id):
    return [t for a in members(con, folder_id) for t in col.tracks_of_artist(con, a["id"])]
