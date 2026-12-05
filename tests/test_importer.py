import os

import pytest

from core import colecciones as col
from core.importer import importar, separar_anio


@pytest.mark.parametrize("nombre, esperado", [
    ("[1995] Algo", (1995, "Algo")),
    ("(1973) Vol 3", (1973, "Vol 3")),
    ("2006 - Un mañana", (2006, "Un mañana")),
    ("[1982 Remaster] Pubis", (1982, "Pubis")),
    ("Sin año", (None, "Sin año")),
])
def test_separar_anio(nombre, esperado):
    assert separar_anio(nombre) == esperado


def nombres(con, tabla, campo="nombre"):
    return sorted(f[0] for f in con.execute(f"SELECT {campo} FROM {tabla}"))


def test_estructura_de_la_biblioteca(con, biblioteca):
    importar(con, biblioteca)
    # los artistas nunca se fusionan
    assert nombres(con, "artists") == ["Pappo", "Pappo's Blues", "Spinetta"]
    assert nombres(con, "albums", "titulo") == ["(sueltos)", "Pappo's Blues Vol 1", "Un mañana", "Vol 3"]
    # CD1 y CD2 son discos del mismo álbum
    discos = con.execute(
        "SELECT t.disco FROM tracks t JOIN albums a ON a.id = t.album_id "
        "WHERE a.titulo = 'Un mañana' ORDER BY t.disco").fetchall()
    assert [d[0] for d in discos] == [1, 2]
    assert con.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 6


def test_reimportar_no_duplica_ni_relee(con, biblioteca):
    importar(con, biblioteca)
    r = importar(con, biblioteca)
    assert r["nuevos"] == r["actualizados"] == r["borrados"] == 0
    assert con.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 6


def test_borra_lo_que_ya_no_esta_y_limpia_colecciones(con, biblioteca):
    importar(con, biblioteca)
    cid = col.crear(con, "Prueba")
    album = con.execute("SELECT id FROM albums WHERE titulo = 'Vol 3'").fetchone()[0]
    col.agregar(con, cid, "album", album)

    (biblioteca / "Pappo's Blues/(1973) Vol 3/01 - Stratocaster boogie.flac").unlink()
    r = importar(con, biblioteca)

    assert r["borrados"] == 1
    assert "Pappo's Blues" not in nombres(con, "artists")    # quedó vacío
    assert col.items_coleccion(con, cid) == ([], [], [])


def test_archivo_modificado_se_relee_sin_cambiar_de_id(con, biblioteca):
    importar(con, biblioteca)
    ruta = biblioteca / "Pappo/[1971] Pappo's Blues Vol 1/02 - Hansen.flac"
    tid = con.execute("SELECT id FROM tracks WHERE ruta = ?", (str(ruta),)).fetchone()[0]
    os.utime(ruta, (1, 1))   # simula que el archivo cambió
    r = importar(con, biblioteca)
    assert r["actualizados"] == 1
    assert con.execute("SELECT id FROM tracks WHERE ruta = ?", (str(ruta),)).fetchone()[0] == tid


def test_carpeta_inexistente_da_error(con, tmp_path):
    with pytest.raises(FileNotFoundError):
        importar(con, tmp_path / "no_existe")


def test_carpeta_vacia_no_borra_nada(con, biblioteca, tmp_path):
    importar(con, biblioteca)
    vacia = tmp_path / "vacia"
    vacia.mkdir()
    importar(con, vacia)
    assert con.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 6
