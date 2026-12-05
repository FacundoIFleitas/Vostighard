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

def buscar_albumes(con, texto):
    return con.execute(
        "SELECT al.id, ar.nombre AS artista, al.anio, al.titulo "
        "FROM albums al JOIN artists ar ON ar.id = al.artist_id "
        "WHERE al.titulo LIKE ? ORDER BY ar.nombre, al.anio",
        (f"%{texto}%",),
    ).fetchall()


def id_por_nombre(con, nombre):
    fila = con.execute(
        "SELECT id FROM collections WHERE nombre = ?", (nombre,)
    ).fetchone()
    return fila["id"] if fila else None


def borrar(con, coleccion_id):
    con.execute("DELETE FROM collections WHERE id = ?", (coleccion_id,))
    con.commit()


def renombrar(con, coleccion_id, nuevo):
    con.execute("UPDATE collections SET nombre = ? WHERE id = ?", (nuevo, coleccion_id))
    con.commit()


def contenido(con, coleccion_id):
    """Qué hay en la colección: artistas y álbumes (y temas sueltos)."""
    filas = []
    for r in con.execute(
        "SELECT a.nombre FROM collection_items i JOIN artists a ON a.id = i.item_id "
        "WHERE i.collection_id = ? AND i.tipo = 'artist' ORDER BY a.nombre",
        (coleccion_id,),
    ):
        filas.append(("artista", r["nombre"]))
    for r in con.execute(
        "SELECT ar.nombre || ' - ' || al.titulo AS n FROM collection_items i "
        "JOIN albums al ON al.id = i.item_id JOIN artists ar ON ar.id = al.artist_id "
        "WHERE i.collection_id = ? AND i.tipo = 'album' ORDER BY n",
        (coleccion_id,),
    ):
        filas.append(("álbum", r["n"]))
    for r in con.execute(
        "SELECT t.titulo FROM collection_items i JOIN tracks t ON t.id = i.item_id "
        "WHERE i.collection_id = ? AND i.tipo = 'track' ORDER BY t.titulo",
        (coleccion_id,),
    ):
        filas.append(("tema", r["titulo"]))
    return filas

_DETALLE = """
    SELECT t.id, t.titulo, t.ruta, t.duracion,
           al.id AS album_id, al.titulo AS album, al.anio, al.ruta AS album_ruta,
           ar.id AS artist_id, ar.nombre AS artista
    FROM tracks t
    JOIN albums al ON al.id = t.album_id
    JOIN artists ar ON ar.id = al.artist_id
"""
_ORDEN = " ORDER BY ar.nombre COLLATE NOCASE, al.anio, al.id, t.disco, t.ruta"

def items_coleccion(con, coleccion_id):
    """Lo que se agregó a la colección, tal cual: (artistas, álbumes, temas sueltos)."""
    artistas = con.execute(
        "SELECT a.id, a.nombre FROM collection_items i "
        "JOIN artists a ON a.id = i.item_id "
        "WHERE i.collection_id = ? AND i.tipo = 'artist' "
        "ORDER BY a.nombre COLLATE NOCASE",
        (coleccion_id,),
    ).fetchall()
    albumes = con.execute(
        "SELECT al.id, al.titulo, al.anio, ar.id AS artist_id, ar.nombre AS artista "
        "FROM collection_items i "
        "JOIN albums al ON al.id = i.item_id "
        "JOIN artists ar ON ar.id = al.artist_id "
        "WHERE i.collection_id = ? AND i.tipo = 'album' "
        "ORDER BY ar.nombre COLLATE NOCASE, al.anio, al.titulo COLLATE NOCASE",
        (coleccion_id,),
    ).fetchall()
    temas = con.execute(
        _DETALLE
        + " WHERE t.id IN (SELECT item_id FROM collection_items "
        "WHERE collection_id = ? AND tipo = 'track')"
        + _ORDEN,
        (coleccion_id,),
    ).fetchall()
    return artistas, albumes, temas


def temas_detalle(con, coleccion_id):
    """Temas de la colección con artista y álbum, para mostrar en tabla."""
    return con.execute(
        _DETALLE + """
        WHERE t.id IN (SELECT item_id FROM collection_items
                       WHERE collection_id = ? AND tipo = 'track')
           OR t.album_id IN (SELECT item_id FROM collection_items
                             WHERE collection_id = ? AND tipo = 'album')
           OR al.artist_id IN (SELECT item_id FROM collection_items
                               WHERE collection_id = ? AND tipo = 'artist')
        """ + _ORDEN,
        (coleccion_id, coleccion_id, coleccion_id),
    ).fetchall()


def temas_de_album(con, album_id):
    return con.execute(_DETALLE + " WHERE al.id = ?" + _ORDEN, (album_id,)).fetchall()


def albumes_de_artista(con, artist_id):
    return con.execute(
        "SELECT id, titulo, anio, ruta FROM albums WHERE artist_id = ? "
        "ORDER BY anio, titulo COLLATE NOCASE",
        (artist_id,),
    ).fetchall()

def temas_de_artista(con, artist_id):
    return con.execute(_DETALLE + " WHERE ar.id = ?" + _ORDEN, (artist_id,)).fetchall()

def tema_por_id(con, track_id):
    """Un tema con artista y álbum, o None si no existe."""
    return con.execute(_DETALLE + " WHERE t.id = ?", (track_id,)).fetchone()
