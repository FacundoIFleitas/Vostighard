"""Starts the Vostighard server with the session (a systemd user service) and publishes it
with Tailscale: by default to the internet (`tailscale funnel`, any phone with its key connects),
or with --private only to the devices of your own tailnet (`tailscale serve`).

Usage: python -m tools.install_server            install and start
       python -m tools.install_server --private  same, only for your Tailscale devices
       python -m tools.install_server --remove   stop and remove
"""
import subprocess
import sys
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


def run(*command):
    print("$", " ".join(command))
    return subprocess.run(command).returncode == 0


def install(mode):
    UNIT.parent.mkdir(parents=True, exist_ok=True)
    UNIT.write_text(SERVICE)
    print(f"Servicio escrito en {UNIT}")
    ok = run("systemctl", "--user", "daemon-reload") and run(
        "systemctl", "--user", "enable", "--now", "vostighard-server")
    if ok and mode == publish.EASY:
        print("\nSi Tailscale muestra un enlace, abrilo y aceptá Funnel (se pide una sola vez).")
    for command in publish.commands(mode, publish.status()):
        ok = ok and run(*command)
    if ok:
        print("\nListo. Para vincular un celular: Configuración → Celulares en Vostighard,"
              " o python -m server pair \"Celular\"")
    else:
        print("\nAlgo falló (arriba está el detalle). Si es Tailscale: sudo tailscale set --operator=$USER")


def remove():
    run("tailscale", "funnel", "--https=443", "off")
    run("systemctl", "--user", "disable", "--now", "vostighard-server")
    UNIT.unlink(missing_ok=True)
    run("systemctl", "--user", "daemon-reload")
    print("Servidor quitado.")


if __name__ == "__main__":
    if "--remove" in sys.argv:
        remove()
    else:
        install(publish.PRIVATE if "--private" in sys.argv else publish.EASY)
