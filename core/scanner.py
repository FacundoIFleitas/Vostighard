import os
import re
from pathlib import Path

EXTENSIONES = {".flac", ".mp3", ".ogg", ".opus", ".m4a", ".wav", ".ape", ".wv"}

# "CD1", "CD 2", "CD-1", "Disc 1", "Disco_2"...
PATRON_DISCO = re.compile(r"^(cd|disc|disco|disk)[\s_-]*\d+$", re.IGNORECASE)
# Carpetas de álbum: "[1995] Herzeleid"
PATRON_ANIO = re.compile(r"^\[\d{4}")


def carpeta_album(carpeta, raiz):
    """Dada una carpeta con audio, devuelve la carpeta del álbum al que pertenece."""
    partes = carpeta.relative_to(raiz).parts
    # 1) La carpeta "[año] ..." más cercana hacia arriba es el álbum
    for n in range(len(partes), 0, -1):
        if PATRON_ANIO.match(partes[n - 1]):
            return raiz.joinpath(*partes[:n])
    # 2) Carpetas tipo CD1/CD-2: el álbum es la carpeta padre
    if partes and PATRON_DISCO.match(carpeta.name):
        return carpeta.parent
    return carpeta


def escanear(raiz):
    """Devuelve una lista de álbumes encontrados bajo la carpeta raíz.

    Álbum   = carpeta "[año] ..." (o la que tiene el audio si no hay ninguna).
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

        carpeta = carpeta_album(Path(ruta), raiz)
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