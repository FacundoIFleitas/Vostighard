import time


def record(con, track_id, when=None):
    con.execute(
        "INSERT INTO play_stats (track_id, plays, last_played) VALUES (?, 1, ?) "
        "ON CONFLICT(track_id) DO UPDATE SET plays = plays + 1, last_played = excluded.last_played",
        (track_id, when if when is not None else time.time()))
    con.commit()


def of_tracks(con, track_ids):
    """{track_id: (plays, last_played)} for the tracks that were ever listened to."""
    ids = list(track_ids)
    result = {}
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        rows = con.execute(
            f"SELECT track_id, plays, last_played FROM play_stats "
            f"WHERE track_id IN ({','.join('?' * len(chunk))})", chunk)
        result.update({row["track_id"]: (row["plays"], row["last_played"]) for row in rows})
    return result


def most_played(con, limit=100):
    """Track ids, most played first."""
    return [row["track_id"] for row in con.execute(
        "SELECT track_id FROM play_stats WHERE plays > 0 "
        "ORDER BY plays DESC, last_played DESC LIMIT ?", (limit,))]


def carry_over(con, old_id, new_id):
    """Add the plays of a track that disappeared to the one that replaces it."""
    con.execute(
        "INSERT INTO play_stats (track_id, plays, last_played) "
        "SELECT ?, plays, last_played FROM play_stats WHERE track_id = ? "
        "ON CONFLICT(track_id) DO UPDATE SET plays = plays + excluded.plays, "
        "last_played = max(coalesce(last_played, 0), coalesce(excluded.last_played, 0))",
        (new_id, old_id))
