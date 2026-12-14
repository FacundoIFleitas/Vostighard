"""Where Vostighard keeps its data and caches on each system."""
import os
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"


def _local_appdata():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Vostighard"


def data_dir():
    """The database, backups and pairing data."""
    if WINDOWS:
        return _local_appdata()
    return Path.home() / ".local" / "share" / "vostighard"


def cache_dir():
    """Thumbnails and other files that can be rebuilt."""
    if WINDOWS:
        return _local_appdata() / "cache"
    return Path.home() / ".cache" / "vostighard"
