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
    """Escanea la raíz y guarda artistas, álbumes y temas. Se puede repetir sin duplicar."""
    cantidad = 0
    for a in escanear(raiz):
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
            "INSERT OR IGNORE INTO albums (artist_id, titulo, anio, ruta) VALUES (?, ?, ?, ?)",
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
                titulo_tema, duracion = leer_tema(p)
                con.execute(
                    "INSERT OR IGNORE INTO tracks (album_id, titulo, ruta, duracion, disco) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (album_id, titulo_tema, str(p), duracion, numero_disco),
                )
        con.commit()
        cantidad += 1
    return cantidad