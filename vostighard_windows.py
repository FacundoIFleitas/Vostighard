"""Entry point of the Windows program (PyInstaller): the app; with a first argument `server`,
the phone server; `install-server [--private|--remove]`, its start with the session;
`check FILE`, proof that the build works (writes "ok ..." or the error to FILE)."""
import sys


def check(target):
    import os
    import traceback
    from pathlib import Path
    try:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import locale

        import player  # noqa: F401  (puts the bundled libmpv on PATH)
        import mpv
        from PySide6.QtNetwork import QLocalServer  # noqa: F401
        from PySide6.QtWidgets import QApplication

        import server.app  # noqa: F401
        import uvicorn  # noqa: F401
        import ui.window  # noqa: F401
        if sys.platform == "win32":   # the media controls' modules are in the build
            import winrt.windows.foundation  # noqa: F401
            import winrt.windows.media  # noqa: F401
            import winrt.windows.media.playback  # noqa: F401
            import winrt.windows.storage.streams  # noqa: F401
        app = QApplication([sys.argv[0]])
        locale.setlocale(locale.LC_NUMERIC, "C")
        engine = mpv.MPV(vid="no", ao="null")
        version = engine.mpv_version
        engine.terminate()
        app.quit()
        Path(target).write_text(f"ok {version}", encoding="utf-8")
    except BaseException:
        Path(target).write_text(traceback.format_exc(), encoding="utf-8")
        sys.exit(1)


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else None
    if command == "server":
        del sys.argv[1]
        from server.__main__ import main
        main()
    elif command == "install-server":
        del sys.argv[1]
        import runpy
        runpy.run_module("tools.install_server", run_name="__main__")
    elif command == "check":
        check(sys.argv[2])
    else:
        from ui.window import main
        main()
