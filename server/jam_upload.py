"""Receives a track that a jam guest lends: a line of JSON (names, format, size of the cover),
the cover (JPEG) and the audio file, untouched."""
import json
import shutil
import uuid
from pathlib import Path

from core.scanner import AUDIO_EXTENSIONS

MAX_FILE = 600 * 1024 * 1024
MAX_HEADER = 8 * 1024
MAX_COVER = 2 * 1024 * 1024
SPARE_SPACE = 1024 * 1024 * 1024   # always left free on the disk


class UploadRefused(Exception):
    """The text is for the guest."""


def check_size(length, folder):
    """Before reading anything. length: what the request says it brings."""
    if length is None or length <= 0:
        raise UploadRefused("Falta el archivo")
    if length > MAX_FILE:
        raise UploadRefused(f"El archivo es demasiado grande (hasta {MAX_FILE // 1024 ** 2} MB)")
    Path(folder).mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < length + SPARE_SPACE:
        raise UploadRefused("No hay lugar en la PC de la jam")


async def receive(chunks, length, folder):
    """Write it in a folder of its own; returns (path, names). What is half received is deleted."""
    place = Path(folder) / uuid.uuid4().hex
    try:
        buffer, names, cover_left, audio, received = b"", None, 0, None, 0
        place.mkdir()
        try:
            async for chunk in chunks:
                received += len(chunk)
                if received > length:
                    raise UploadRefused("Llegó más de lo anunciado")
                if audio is not None:
                    audio.write(chunk)
                    continue
                buffer += chunk
                if names is None:
                    line, found, rest = buffer.partition(b"\n")
                    if not found:
                        if len(buffer) > MAX_HEADER:
                            raise UploadRefused("Pedido mal armado")
                        continue
                    names, extension, cover_left = _header(line)
                    buffer = rest
                if len(buffer) < cover_left:
                    continue
                cover, buffer = buffer[:cover_left], buffer[cover_left:]
                if cover.startswith(b"\xff\xd8"):
                    (place / "cover.jpg").write_bytes(cover)
                path = place / f"tema{extension}"
                audio = open(path, "wb")
                audio.write(buffer)
                buffer = b""
        finally:
            if audio is not None:
                audio.close()
        if audio is None or received != length:
            raise UploadRefused("El tema llegó incompleto")
        return path, names
    except BaseException:   # also when the guest goes away halfway
        shutil.rmtree(place, ignore_errors=True)
        raise


def _header(line):
    try:
        head = json.loads(line)
        extension, cover = f".{head['format']}".lower(), int(head["cover"])
        names = {k: str(head.get(k) or "") for k in ("title", "artist", "album")}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise UploadRefused("Pedido mal armado") from None
    if extension not in AUDIO_EXTENSIONS or not 0 <= cover <= MAX_COVER:
        raise UploadRefused("Ese archivo no es un tema")
    return names, extension, cover
