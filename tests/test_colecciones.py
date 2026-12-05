from core import colecciones as col
from core.importer import importar


def id_de(con, tabla, campo, valor):
    return con.execute(f"SELECT id FROM {tabla} WHERE {campo} = ?", (valor,)).fetchone()[0]


def test_temas_expande_artistas_albumes_y_temas_sueltos(con, biblioteca):
    importar(con, biblioteca)
    cid = col.crear(con, "Mezcla")
    col.agregar(con, cid, "artist", id_de(con, "artists", "nombre", "Pappo"))      # 2 temas
    col.agregar(con, cid, "album", id_de(con, "albums", "titulo", "Un mañana"))     # 2 temas
    col.agregar(con, cid, "track", id_de(con, "tracks", "titulo", "suelto"))         # 1 tema
    col.agregar(con, cid, "album", id_de(con, "albums", "titulo", "Pappo's Blues Vol 1"))  # repetido
    assert len(col.temas(con, cid)) == 5
    assert len(col.temas_detalle(con, cid)) == 5


def test_tema_por_id(con, biblioteca):
    importar(con, biblioteca)
    tid = id_de(con, "tracks", "titulo", "suelto")
    t = col.tema_por_id(con, tid)
    assert t["artista"] == "Spinetta" and t["album"] == "(sueltos)"
    assert col.tema_por_id(con, 9999) is None


def test_crear_es_idempotente_y_borrar_limpia_items(con, biblioteca):
    importar(con, biblioteca)
    cid = col.crear(con, "A")
    assert col.crear(con, "A") == cid
    col.agregar(con, cid, "artist", 1)
    col.borrar(con, cid)
    assert con.execute("SELECT COUNT(*) FROM collection_items").fetchone()[0] == 0
