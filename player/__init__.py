import os
import sys
from pathlib import Path

if sys.platform == "win32":
    # libmpv-2.dll goes in the project's mpv folder (the installer will put it there too).
    _MPV = Path(__file__).resolve().parent.parent / "mpv"
    if _MPV.is_dir():
        os.environ["PATH"] = str(_MPV) + os.pathsep + os.environ.get("PATH", "")
