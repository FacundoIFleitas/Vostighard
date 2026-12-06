"""Starts the Vostighard server with the session (a systemd user service) and publishes
it to your own devices with `tailscale serve` (HTTPS, never public).

Usage: python -m tools.install_server           install and start
       python -m tools.install_server --remove  stop and remove
"""
import subprocess
import sys
from pathlib import Path

from server import PORT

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


def install():
    UNIT.parent.mkdir(parents=True, exist_ok=True)
    UNIT.write_text(SERVICE)
    print(f"Servicio escrito en {UNIT}")
    ok = run("systemctl", "--user", "daemon-reload") and run(
        "systemctl", "--user", "enable", "--now", "vostighard-server")
    ok = ok and run("tailscale", "serve", "--bg", str(PORT))
    if ok:
        print("\nListo. Para vincular el celular: python -m server pair \"Celular\"")
    else:
        print("\nAlgo falló (arriba está el detalle). Si es Tailscale: sudo tailscale set --operator=$USER")


def remove():
    run("tailscale", "serve", "--https=443", "off")
    run("systemctl", "--user", "disable", "--now", "vostighard-server")
    UNIT.unlink(missing_ok=True)
    run("systemctl", "--user", "daemon-reload")
    print("Servidor quitado.")


if __name__ == "__main__":
    remove() if "--remove" in sys.argv else install()
