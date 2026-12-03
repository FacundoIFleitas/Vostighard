import os
import re
from pathlib import Path

EXTENSIONES = {".flac", ".mp3", ".ogg", ".opus", ".m4a", ".wav", ".ape", ".wv"}

# Carpetas tipo "CD1", "CD 2", "Disc 1", "Disco 2" (partes de un álbum)
PATRON_DISCO = re.compile(r"^(cd|disc|disco|disk)\s*\d+$", re.IGNORECASE)


def escanear(raiz):
    """Devuelve una lista de álbumes encontrados bajo la carpeta raíz.

    Álbum   = carpeta que tiene audio (o cuyas subcarpetas CD1/CD2 lo tienen).
    Artista = carpeta padre del álbum.
    Géneros = carpetas por encima del artista.
    """
    raiz = Path(raiz)
    albumes = {}  # ruta del álbum -> datos

    for ruta, subcarpetas, archivos in os.walk(raiz):
        subcarpetas.sort()
        temas = sorted(a for a in archivos if Path(a).suffix.lower() in EXTENSIONES)
        if not temas:
            continue

        carpeta = Path(ruta)
        # Si es "CD1", "CD2"..., el álbum real es la carpeta padre
        if PATRON_DISCO.match(carpeta.name) and carpeta != raiz:
            carpeta = carpeta.parent

        partes = carpeta.relative_to(raiz).parts
        if not partes:
            continue  # audio suelto en la raíz: lo ignoramos por ahora

        if len(partes) >= 2:
            artista = partes[-2]
            generos = list(partes[:-2])
        else:
            artista = "(sin artista)"
            generos = []

        clave = str(carpeta)
        if clave not in albumes:
            albumes[clave] = {
                "generos": generos,
                "artista": artista,
                "album": partes[-1],
                "ruta": clave,
                "temas": 0,
                "discos": [],
            }
        albumes[clave]["temas"] += len(temas)
        albumes[clave]["discos"].append(ruta)

    return sorted(albumes.values(), key=lambda a: a["ruta"])