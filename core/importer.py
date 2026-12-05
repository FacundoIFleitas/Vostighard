import re
from pathlib import Path

from mutagen import File as MutagenFile

from core.scanner import escanear, EXTENSIONES

PATRON_ANIO = re.compile(r"^(?:[\[\(](\d{4})[^\]\)]*[\]\)]|(\d{4})\s+-)\s*(.*)$")


def separar_anio(nombre):
    """'[1995] X', '(1995) X' o '1995 - X' -> (1995, 'X'). Sin año -> (None, nombre)."""
    m = PATRON_ANIO.match(nombre)
    if m:
        return int(m.group(1) or m.group(2)), (m.group(3) or nombre)
    return None, nombre


def leer_tema(ruta):
    """Devuelve (título, duración en segundos) usando los tags del archivo."""
    titulo = Path(ruta).stem
    duracion = None
    try:
        f = MutagenFile(ruta, easy=True)
        if f is not None:
            if f.info is not None:
                duracion = f.info.length
            t = f.get("title")
            if t:
                titulo = t[0]
    except Exception:
        pass  # archivo raro: nos quedamos con el nombre de archivo
    return titulo, duracion


def importar(con, raiz):
    """Sincroniza la base con la carpeta: agrega lo nuevo, relee los tags de los
    archivos que cambiaron y borra lo que ya no está. Se puede repetir sin duplicar.

    Devuelve un dict con la cantidad de álbumes, temas nuevos, actualizados y borrados.
    """
    raiz = Path(raiz)
    if not raiz.is_dir():
        raise FileNotFoundError(f"No existe la carpeta de música: {raiz}")

    conocidos = {f["ruta"]: f["mtime"] for f in con.execute("SELECT ruta, mtime FROM tracks")}
    vistos = set()
    res = {"albumes": 0, "nuevos": 0, "actualizados": 0, "borrados": 0}

    albumes = escanear(raiz)
    for a in albumes:
        ruta_artista = a["ruta_artista"]
        con.execute(
            "INSERT OR IGNORE INTO artists (nombre, ruta) VALUES (?, ?)",
            (a["artista"], ruta_artista),
        )
        artist_id = con.execute(
            "SELECT id FROM artists WHERE ruta = ?", (ruta_artista,)
        ).fetchone()["id"]

        anio, titulo = separar_anio(a["album"])
        con.execute(
            "INSERT INTO albums (artist_id, titulo, anio, ruta) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(ruta) DO UPDATE SET titulo = excluded.titulo, anio = excluded.anio",
            (artist_id, titulo, anio, a["ruta"]),
        )
        album_id = con.execute(
            "SELECT id FROM albums WHERE ruta = ?", (a["ruta"],)
        ).fetchone()["id"]

        for numero_disco, carpeta in enumerate(sorted(a["discos"]), start=1):
            archivos = sorted(
                p for p in Path(carpeta).iterdir()
                if p.is_file() and p.suffix.lower() in EXTENSIONES
            )
            for p in archivos:
                ruta = str(p)
                vistos.add(ruta)
                mtime = p.stat().st_mtime
                if ruta in conocidos and conocidos[ruta] == mtime:
                    continue  # no cambió: no hace falta releer los tags
                titulo_tema, duracion = leer_tema(p)
                con.execute(
                    "INSERT INTO tracks (album_id, titulo, ruta, duracion, disco, mtime) "
                    "VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(ruta) DO UPDATE SET album_id = excluded.album_id, "
                    "titulo = excluded.titulo, duracion = excluded.duracion, "
                    "disco = excluded.disco, mtime = excluded.mtime",
                    (album_id, titulo_tema, ruta, duracion, numero_disco, mtime),
                )
                res["actualizados" if ruta in conocidos else "nuevos"] += 1
        con.commit()
        res["albumes"] += 1

    # Si la carpeta está vacía (por ejemplo, el disco no está montado),
    # no se borra nada: sería perder la biblioteca y las colecciones.
    if albumes:
        res["borrados"] = _borrar_faltantes(con, raiz, vistos)
    return res


def _borrar_faltantes(con, raiz, vistos):
    """Borra temas que ya no existen bajo 'raiz', y álbumes y artistas que quedaron vacíos."""
    prefijo = str(raiz).rstrip("/") + "/"
    faltan = [(f["id"],) for f in con.execute("SELECT id, ruta FROM tracks")
              if f["ruta"].startswith(prefijo) and f["ruta"] not in vistos]
    con.executemany("DELETE FROM tracks WHERE id = ?", faltan)
    con.execute("DELETE FROM albums WHERE id NOT IN (SELECT DISTINCT album_id FROM tracks)")
    con.execute("DELETE FROM artists WHERE id NOT IN (SELECT DISTINCT artist_id FROM albums)")
    # collection_items no tiene clave foránea a los ítems: se limpia a mano
    for tipo, tabla in (("artist", "artists"), ("album", "albums"), ("track", "tracks")):
        con.execute(
            f"DELETE FROM collection_items WHERE tipo = ? AND item_id NOT IN (SELECT id FROM {tabla})",
            (tipo,),
        )
    con.commit()
    return len(faltan)
