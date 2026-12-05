from pathlib import Path

from mutagen import File as MutagenFile

from core.scanner import EXTENSIONES

IMAGENES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
EXT_ARTISTA = {".jpg", ".jpeg", ".png", ".webp"}   # folder.* en la carpeta del artista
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


def arte_incrustado(ruta):
    """Bytes de la imagen incrustada en un archivo de audio, o None."""
    try:
        f = MutagenFile(ruta)
        if f is None:
            return None
        if getattr(f, "pictures", None):                       # FLAC, Ogg
            return f.pictures[0].data
        if f.tags:
            for k in f.tags.keys():
                if k.startswith("APIC"):                         # MP3
                    return f.tags[k].data
            if "covr" in f.tags and f.tags["covr"]:              # M4A
                return bytes(f.tags["covr"][0])
    except Exception:
        pass
    return None


def _primer_arte_incrustado(carpeta):
    for audio in sorted(Path(carpeta).rglob("*")):
        if audio.suffix.lower() in EXTENSIONES:
            datos = arte_incrustado(audio)
            if datos:
                return datos
    return None


def imagen_artista(carpeta_artista):
    """Imagen del artista: una ruta de archivo, los bytes de una imagen incrustada, o None.

    Orden: folder.* en la carpeta del artista, la portada del primer álbum que
    tenga, y por último la imagen incrustada en el audio.
    """
    carpeta = Path(carpeta_artista)
    for p in _imagenes(carpeta):
        if p.stem.lower() == "folder" and p.suffix.lower() in EXT_ARTISTA:
            return p

    try:
        albumes = sorted(d for d in carpeta.iterdir() if d.is_dir())
    except OSError:
        return None
    for album in albumes:
        p = _portada_album(album)
        if p:
            return p
    for album in albumes:
        datos = _primer_arte_incrustado(album)
        if datos:
            return datos
    return None


def imagen_album(carpeta_album):
    """Portada del álbum: una ruta de archivo, los bytes de una imagen incrustada, o None."""
    try:
        return _portada_album(carpeta_album) or _primer_arte_incrustado(carpeta_album)
    except OSError:
        return None
