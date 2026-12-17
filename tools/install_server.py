"""Starts the Vostighard server with the session (a systemd user service on Linux, the user's
Run key on Windows) and publishes it
with Tailscale: by default to the internet (`tailscale funnel`, any phone with its key connects),
or with --private only to the devices of your own tailnet (`tailscale serve`).

Usage: python -m tools.install_server            install and start
       python -m tools.install_server --private  same, only for your Tailscale devices
       python -m tools.install_server --remove   stop and remove
"""
import subprocess
import sys

WINDOWS = sys.platform == "win32"
from pathlib import Path

from server import PORT, publish

PROJECT = Path(__file__).resolve().parent.parent
UNIT = Path.home() / ".config" / "systemd" / "user" / "vostighard-server.service"
SERVICE = f"""[Unit]
Description=Servidor de Vostighard para el celular
After=network-online.target

[Service]
WorkingDirectory={PROJECT}
ExecStart={sys.executable} -m server --port {PORT}
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"""


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Vostighard Servidor"


def windows_command(port=PORT):
    """The server with no console window, from any working folder."""
    if getattr(sys, "frozen", False):   # the installed program
        return [sys.executable, "server", "--port", str(port)]
    windowed = Path(sys.executable).with_name("pythonw.exe")
    python = windowed if windowed.exists() else Path(sys.executable)
    code = (f"import runpy, sys; sys.path.insert(0, {str(PROJECT)!r}); "
            "runpy.run_module('server', run_name='__main__', alter_sys=True)")
    return [str(python), "-c", code, "--port", str(port)]


def run(*command):
    print("$", " ".join(command))
    return subprocess.run(command).returncode == 0


def publish_with_tailscale(mode, ok=True):
    if ok and mode == publish.EASY:
        print("\nSi Tailscale muestra un enlace, abrilo y aceptá Funnel (se pide una sola vez).")
    for command in publish.commands(mode, publish.status()):
        ok = ok and run(*command)
    return ok


def start_windows_server():
    """The server starts with each Windows session, and now. Used by Configuración → Celulares too."""
    import winreg
    command = windows_command()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(command))
    subprocess.Popen(command, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def install_windows(mode):
    start_windows_server()
    print("El servidor va a arrancar solo al iniciar sesión en Windows.")
    if publish_with_tailscale(mode):
        print("\nListo. Para vincular un celular: Configuración → Celulares en Vostighard.")
    else:
        print("\nAlgo falló con Tailscale (arriba está el detalle): ¿está instalado y conectado?")


def remove_windows():
    import winreg
    run(publish.tailscale(), "funnel", "--https=443", "off")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, RUN_NAME)
    except FileNotFoundError:
        pass
    print("Servidor quitado: ya no arranca con la sesión (el que está corriendo termina al cerrarla).")


def install(mode):
    UNIT.parent.mkdir(parents=True, exist_ok=True)
    UNIT.write_text(SERVICE)
    print(f"Servicio escrito en {UNIT}")
    ok = run("systemctl", "--user", "daemon-reload") and run(
        "systemctl", "--user", "enable", "--now", "vostighard-server")
    ok = publish_with_tailscale(mode, ok)
    if ok:
        print("\nListo. Para vincular un celular: Configuración → Celulares en Vostighard,"
              " o python -m server pair \"Celular\"")
    else:
        print("\nAlgo falló (arriba está el detalle). Si es Tailscale: sudo tailscale set --operator=$USER")


def remove():
    run(publish.tailscale(), "funnel", "--https=443", "off")
    run("systemctl", "--user", "disable", "--now", "vostighard-server")
    UNIT.unlink(missing_ok=True)
    run("systemctl", "--user", "daemon-reload")
    print("Servidor quitado.")


if __name__ == "__main__":
    mode = publish.PRIVATE if "--private" in sys.argv else publish.EASY
    if "--remove" in sys.argv:
        remove_windows() if WINDOWS else remove()
    else:
        install_windows(mode) if WINDOWS else install(mode)
