"""Installs the launcher in ~/.local/share/applications so Vostighard shows up in the
app menu and in the desktop media control. Run it with the project's Python:

    .venv/bin/python -m tools.install_desktop
"""
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
TARGET = Path.home() / ".local/share/applications/vostighard.desktop"

ENTRY = f"""[Desktop Entry]
Type=Application
Name=Vostighard
GenericName=Reproductor de música
Comment=Gestor y reproductor de música
Exec="{sys.executable}" "{PROJECT / 'main.py'}"
Path={PROJECT}
Icon={PROJECT / 'assets' / 'vostighard.svg'}
Terminal=false
Categories=AudioVideo;Audio;Player;
StartupWMClass=vostighard
"""

TARGET.parent.mkdir(parents=True, exist_ok=True)
TARGET.write_text(ENTRY)
if shutil.which("update-desktop-database"):
    subprocess.run(["update-desktop-database", str(TARGET.parent)], check=False)
print("Instalado:", TARGET)
