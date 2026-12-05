def load(con, collection_id):
    rows = con.execute(
        "SELECT track_id, weight FROM track_weights WHERE collection_id = ?", (collection_id,)
    )
    return {row["track_id"]: row["weight"] for row in rows}


def save(con, collection_id, weights):
    con.executemany(
        "INSERT INTO track_weights (collection_id, track_id, weight) VALUES (?, ?, ?) "
        "ON CONFLICT(collection_id, track_id) DO UPDATE SET weight = excluded.weight",
        [(collection_id, tid, w) for tid, w in weights.items()],
    )
    con.commit()


def reset(con, collection_id):
    con.execute("DELETE FROM track_weights WHERE collection_id = ?", (collection_id,))
    con.commit()
