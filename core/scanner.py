import os
from pathlib import Path

EXTENSIONES = {".flac", ".mp3", ".ogg", ".opus", ".m4a", ".wav", ".ape", ".wv"}


def escanear(raiz):
    """Devuelve una lista de álbumes encontrados bajo la carpeta raíz.

    Álbum   = carpeta que tiene archivos de audio directamente.
    Artista = carpeta padre del álbum.
    Géneros = carpetas por encima del artista.
    """
    raiz = Path(raiz)
    albumes = []

    for ruta, subcarpetas, archivos in os.walk(raiz):
        subcarpetas.sort()
        temas = sorted(a for a in archivos if Path(a).suffix.lower() in EXTENSIONES)
        if not temas:
            continue

        partes = Path(ruta).relative_to(raiz).parts
        if len(partes) >= 2:
            artista = partes[-2]
            generos = list(partes[:-2])
        else:
            artista = "(sin artista)"
            generos = []

        albumes.append({
            "generos": generos,
            "artista": artista,
            "album": partes[-1] if partes else raiz.name,
            "ruta": ruta,
            "temas": len(temas),
        })

    return albumes