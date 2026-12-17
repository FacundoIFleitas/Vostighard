"""Builds the Windows program with PyInstaller: dist/Vostighard/Vostighard.exe and its folder.

Needs libmpv-2.dll in the project's mpv folder (see README) and `pip install pyinstaller`.
GitHub Actions runs it on every push to master (.github/workflows/windows.yml).
"""
import os
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
DIST = PROJECT / "dist"
BUILD = PROJECT / "build"
DLL = PROJECT / "mpv" / "libmpv-2.dll"


def make_icon(target):
    """The app's SVG icon as .ico, drawn by Qt. None if Qt cannot write ICO here."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    app = QGuiApplication.instance() or QGuiApplication(["build"])  # noqa: F841
    image = QImage(256, 256, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(PROJECT / "assets" / "vostighard.svg")).render(painter)
    painter.end()
    target.parent.mkdir(parents=True, exist_ok=True)
    return target if image.save(str(target), "ICO") else None


def main():
    if not DLL.exists():
        sys.exit(f"Falta {DLL}: bajá libmpv-2.dll (ver README).")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    icon = make_icon(BUILD / "vostighard.ico")
    args = [
        "--noconfirm", "--clean", "--windowed", "--name", "Vostighard",
        "--distpath", str(DIST), "--workpath", str(BUILD / "work"), "--specpath", str(BUILD),
        "--add-data", f"{PROJECT / 'assets'}{os.pathsep}assets",
        "--add-binary", f"{DLL}{os.pathsep}mpv",
        "--collect-submodules", "uvicorn",
        "--collect-submodules", "winrt",
        "--hidden-import", "tools.install_server",
        "--exclude-module", "pytest",
    ]
    if icon is not None:
        args += ["--icon", str(icon)]
    import PyInstaller.__main__
    PyInstaller.__main__.run(args + [str(PROJECT / "vostighard_windows.py")])
    print(f"Listo: {DIST / 'Vostighard' / 'Vostighard.exe'}")


if __name__ == "__main__":
    main()
