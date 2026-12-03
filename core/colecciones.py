TIPOS = ("artist", "album", "track")


def crear(con, nombre):
    """Crea la colección (si no existe) y devuelve su id."""
    con.execute("INSERT OR IGNORE INTO collections (nombre) VALUES (?)", (nombre,))
    con.commit()
    return con.execute(
        "SELECT id FROM collections WHERE nombre = ?", (nombre,)
    ).fetchone()["id"]


def agregar(con, coleccion_id, tipo, item_id):
    if tipo not in TIPOS:
        raise ValueError(f"tipo inválido: {tipo}")
    con.execute(
        "INSERT OR IGNORE INTO collection_items (collection_id, tipo, item_id) "
        "VALUES (?, ?, ?)",
        (coleccion_id, tipo, item_id),
    )
    con.commit()


def quitar(con, coleccion_id, tipo, item_id):
    con.execute(
        "DELETE FROM collection_items WHERE collection_id = ? AND tipo = ? AND item_id = ?",
        (coleccion_id, tipo, item_id),
    )
    con.commit()


def listar(con):
    """Colecciones con la cantidad de ítems que tiene cada una."""
    return con.execute(
        "SELECT c.id, c.nombre, COUNT(i.item_id) AS items "
        "FROM collections c LEFT JOIN collection_items i ON i.collection_id = c.id "
        "GROUP BY c.id ORDER BY c.nombre"
    ).fetchall()


def buscar_artistas(con, texto):
    return con.execute(
        "SELECT id, nombre FROM artists WHERE nombre LIKE ? ORDER BY nombre",
        (f"%{texto}%",),
    ).fetchall()


def temas(con, coleccion_id):
    """Todos los temas de la colección, expandiendo artistas y álbumes."""
    return con.execute(
        """
        SELECT DISTINCT t.id, t.titulo, t.ruta, t.duracion
        FROM tracks t
        WHERE t.id IN (SELECT item_id FROM collection_items
                       WHERE collection_id = ? AND tipo = 'track')
           OR t.album_id IN (SELECT item_id FROM collection_items
                             WHERE collection_id = ? AND tipo = 'album')
           OR t.album_id IN (SELECT id FROM albums WHERE artist_id IN
                             (SELECT item_id FROM collection_items
                              WHERE collection_id = ? AND tipo = 'artist'))
        """,
        (coleccion_id, coleccion_id, coleccion_id),
    ).fetchall()