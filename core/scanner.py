import os
from pathlib import Path

AUDIO_EXTENSIONS = {".flac", ".mp3", ".ogg", ".opus", ".m4a", ".wav", ".ape", ".wv"}
LOOSE_ALBUM = "(sueltos)"


def scan(root):
    """Albums found under root.

    Artist = first-level folder. Album = direct child of the artist; all audio
    inside it, at any depth, belongs to that album. Audio placed directly in the
    artist folder goes to a LOOSE_ALBUM album.
    """
    root = Path(root)
    albums = {}

    for folder, subfolders, files in os.walk(root):
        subfolders[:] = sorted(d for d in subfolders if not d.startswith("."))
        audio = [f for f in files if Path(f).suffix.lower() in AUDIO_EXTENSIONS]
        if not audio:
            continue

        parts = Path(folder).relative_to(root).parts
        if not parts:
            continue

        artist = parts[0]
        artist_path = root / artist
        if len(parts) == 1:
            album_path, album_name = artist_path, LOOSE_ALBUM
        else:
            album_path, album_name = artist_path / parts[1], parts[1]

        key = str(album_path)
        if key not in albums:
            albums[key] = {
                "artist": artist,
                "artist_path": str(artist_path),
                "album": album_name,
                "path": key,
                "tracks": 0,
                "discs": [],
            }
        albums[key]["tracks"] += len(audio)
        albums[key]["discs"].append(folder)

    return sorted(albums.values(), key=lambda a: a["path"])
