import os
from pathlib import Path

EXTENSIONES = {".flac", ".mp3", ".ogg", ".opus", ".m4a", ".wav", ".ape", ".wv"}


def escanear(raiz):
    """Devuelve los álbumes encontrados bajo la carpeta raíz.

    Artista = carpeta de primer nivel.
    Álbum   = carpeta hija directa del artista; todo el audio que tenga
              adentro (a cualquier profundidad) pertenece a ese álbum.
    Audio suelto en la carpeta del artista = álbum "(sueltos)".
    """
    raiz = Path(raiz)
    albumes = {}  # ruta del álbum -> datos

    for ruta, subcarpetas, archivos in os.walk(raiz):
        subcarpetas[:] = sorted(d for d in subcarpetas if not d.startswith("."))
        temas = [a for a in archivos if Path(a).suffix.lower() in EXTENSIONES]
        if not temas:
            continue

        partes = Path(ruta).relative_to(raiz).parts
        if not partes:
            continue  # audio suelto en la raíz: se ignora

        artista = partes[0]
        ruta_artista = raiz / artista
        if len(partes) == 1:
            carpeta_album, nombre_album = ruta_artista, "(sueltos)"
        else:
            carpeta_album, nombre_album = ruta_artista / partes[1], partes[1]

        clave = str(carpeta_album)
        if clave not in albumes:
            albumes[clave] = {
                "artista": artista,
                "ruta_artista": str(ruta_artista),
                "album": nombre_album,
                "ruta": clave,
                "temas": 0,
                "discos": [],
            }
        albumes[clave]["temas"] += len(temas)
        albumes[clave]["discos"].append(ruta)

    return sorted(albumes.values(), key=lambda a: a["ruta"])