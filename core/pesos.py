def cargar(con, coleccion_id):
    filas = con.execute(
        "SELECT track_id, weight FROM track_weights WHERE collection_id = ?",
        (coleccion_id,),
    )
    return {f["track_id"]: f["weight"] for f in filas}


def guardar(con, coleccion_id, pesos):
    con.executemany(
        "INSERT INTO track_weights (collection_id, track_id, weight) VALUES (?, ?, ?) "
        "ON CONFLICT(collection_id, track_id) DO UPDATE SET weight = excluded.weight",
        [(coleccion_id, tid, p) for tid, p in pesos.items()],
    )
    con.commit()


def reset(con, coleccion_id):
    con.execute("DELETE FROM track_weights WHERE collection_id = ?", (coleccion_id,))
    con.commit()