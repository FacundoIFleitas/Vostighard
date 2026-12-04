from pathlib import Path

from mutagen import File as MutagenFile

from core.scanner import EXTENSIONES

IMAGENES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
PREFERIDOS_ARTISTA = ("portada", "cover", "folder", "artista", "artist", "foto", "poster")
PREFERIDOS_ALBUM = ("portada", "tapa", "front", "cover", "folder", "caratula", "carátula")
DESCARTADOS = ("contra", "back", "trasera", "interior", "interna", "inside",
               "ficha", "vinilo", "disco", "cd", "booklet", "label")


def _imagenes(carpeta):
    try:
        return sorted(p for p in Path(carpeta).iterdir()
                      if p.is_file() and p.suffix.lower() in IMAGENES)
    except OSError:
        return []


def _es_descartada(p):
    nombre = p.stem.lower()
    return any(d in nombre for d in DESCARTADOS)


def _por_nombre(imagenes, preferidos):
    for palabra in preferidos:
        for p in imagenes:
            if palabra in p.stem.lower() and not _es_descartada(p):
                return p
    return None


def _portada_album(carpeta_album):
    """Busca en el álbum y un nivel más abajo (ej. 'Tapas & Art')."""
    imagenes = _imagenes(carpeta_album)
    for sub in sorted(d for d in Path(carpeta_album).iterdir() if d.is_dir()):
        imagenes += _imagenes(sub)
    elegida = _por_nombre(imagenes, PREFERIDOS_ALBUM)
    if elegida:
        return elegida
    validas = [p for p in imagenes if not _es_descartada(p)]
    return validas[0] if validas else None


def _tiene_arte_incrustado(ruta):
    try:
        f = MutagenFile(ruta)
        if f is None:
            return False
        if getattr(f, "pictures", None):          # FLAC
            return True
        return bool(f.tags and any(k.startswith("APIC") for k in f.tags.keys()))  # MP3
    except Exception:
        return False


def imagen_artista(carpeta_artista):
    """Devuelve (origen, ruta) o None.

    origen: 'artista' (imagen en la carpeta del artista), 'album' (portada de un
    disco) o 'incrustada' (ruta es el archivo de audio que contiene la imagen).
    """
    carpeta = Path(carpeta_artista)

    propias = _imagenes(carpeta)
    p = _por_nombre(propias, PREFERIDOS_ARTISTA)
    if p:
        return "artista", p
    if propias:
        return "artista", propias[0]

    albumes = sorted(d for d in carpeta.iterdir() if d.is_dir())
    for album in albumes:
        p = _portada_album(album)
        if p:
            return "album", p

    for album in albumes:
        for audio in sorted(album.rglob("*")):
            if audio.suffix.lower() in EXTENSIONES and _tiene_arte_incrustado(audio):
                return "incrustada", audio
    return None

def imagen_album(carpeta_album):
    """Ruta de la portada de un álbum, o None."""
    try:
        return _portada_album(carpeta_album)
    except OSError:
        return None