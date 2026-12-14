"""Builds dist/vostighard_<version>_all.deb, which installs with apt and uses Ubuntu's own
packages for Python, Qt and mpv.

Usage: python -m tools.build_deb
Install: sudo apt install ./dist/vostighard_<version>_all.deb
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

from core import __version__

PROJECT = Path(__file__).resolve().parent.parent
DIST = PROJECT / "dist"
CODE = ["core", "player", "ui", "server", "tools", "assets", "main.py", "import_library.py", "LICENSE", "README.md"]
DEPENDS = [
    "python3 (>= 3.11)", "libmpv2", "python3-mpv", "python3-mutagen", "python3-dbus-next",
    "python3-pyside6.qtcore", "python3-pyside6.qtgui", "python3-pyside6.qtwidgets", "python3-pyside6.qtnetwork",
    "qt6-svg-plugins", "qt6-image-formats-plugins",
]
RECOMMENDS = ["python3-fastapi", "python3-uvicorn", "python3-qrcode"]   # only for the phone server

CONTROL = f"""Package: vostighard
Version: {__version__}
Section: sound
Priority: optional
Architecture: all
Depends: {", ".join(DEPENDS)}
Recommends: {", ".join(RECOMMENDS)}
Maintainer: Facundo Fleitas <noreply@users.noreply.github.com>
Homepage: https://github.com/FacundoIFleitas/Vostighard
Description: Gestor y reproductor de música con colecciones
 Reproductor para bibliotecas ordenadas en carpetas (artista / álbum), con
 colecciones, aleatorio con decaimiento, reproducción sin cortes, modo
 bit-perfect, ecualizador, normalización de volumen y teclas multimedia.
"""

LAUNCHER = """#!/bin/sh
exec /usr/bin/python3 /usr/share/vostighard/main.py "$@"
"""

DESKTOP = """[Desktop Entry]
Type=Application
Name=Vostighard
GenericName=Reproductor de música
Comment=Gestor y reproductor de música
Exec=vostighard
Icon=vostighard
Terminal=false
Categories=AudioVideo;Audio;Player;
StartupWMClass=vostighard
"""


def build():
    root = Path(tempfile.mkdtemp()) / "vostighard"
    app = root / "usr/share/vostighard"
    app.mkdir(parents=True)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "build_deb.py", "install_desktop.py")
    for name in CODE:
        source = PROJECT / name
        if source.is_dir():
            shutil.copytree(source, app / name, ignore=ignore)
        else:
            shutil.copy2(source, app / name)

    files = {
        "DEBIAN/control": (CONTROL, 0o644),
        "usr/bin/vostighard": (LAUNCHER, 0o755),
        "usr/share/applications/vostighard.desktop": (DESKTOP, 0o644),
    }
    for path, (text, mode) in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        target.chmod(mode)
    icons = root / "usr/share/icons/hicolor/scalable/apps"
    icons.mkdir(parents=True)
    shutil.copy2(PROJECT / "assets/vostighard.svg", icons / "vostighard.svg")
    docs = root / "usr/share/doc/vostighard"
    docs.mkdir(parents=True)
    shutil.copy2(PROJECT / "LICENSE", docs / "copyright")

    for path in root.rglob("*"):
        if path.is_dir():
            path.chmod(0o755)
        elif path.parent.name != "bin":
            path.chmod(0o644)

    DIST.mkdir(exist_ok=True)
    package = DIST / f"vostighard_{__version__}_all.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(root), str(package)], check=True,
                   stdout=subprocess.DEVNULL)
    shutil.rmtree(root.parent)
    return package


if __name__ == "__main__":
    print("Paquete:", build())
