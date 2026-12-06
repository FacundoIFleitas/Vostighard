"""Vostighard server for the Android app.

  python -m server                 run it (on 127.0.0.1; `tailscale serve` publishes it)
  python -m server pair "Celular"  pair a device: shows a QR code for the app
  python -m server devices         list paired devices
  python -m server revoke N        unpair device number N
"""
import argparse
import json
import subprocess
import sys
from datetime import datetime

from core.database import connect, database_path
from server import PORT, devices


def tailscale_url():
    """https://<this PC>.<tailnet>.ts.net, or None if Tailscale is not available."""
    try:
        out = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=10)
        name = json.loads(out.stdout)["Self"]["DNSName"].rstrip(".")
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return None
    return f"https://{name}" if name else None


def show_qr(text):
    try:
        import qrcode
    except ImportError:
        print("(Para ver el código QR instalá python3-qrcode)")
        return
    qr = qrcode.QRCode(border=2)
    qr.add_data(text)
    qr.print_ascii(tty=sys.stdout.isatty(), invert=True)


def when(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%d/%m/%Y %H:%M") if timestamp else "nunca"


def main():
    parser = argparse.ArgumentParser(prog="python -m server", description="Servidor de Vostighard para el celular")
    parser.add_argument("--port", type=int, default=PORT)
    sub = parser.add_subparsers(dest="command")
    pair = sub.add_parser("pair", help="vincular un dispositivo")
    pair.add_argument("name", help="nombre del dispositivo, por ejemplo Celular")
    sub.add_parser("devices", help="dispositivos vinculados")
    revoke = sub.add_parser("revoke", help="desvincular un dispositivo")
    revoke.add_argument("id", type=int)
    args = parser.parse_args()

    if args.command is None:
        import uvicorn
        from server.app import create_app
        uvicorn.run(create_app(database_path()), host="127.0.0.1", port=args.port, log_level="warning")
        return

    con = connect(database_path())
    if args.command == "pair":
        url = tailscale_url()
        if url is None:
            sys.exit("No encuentro Tailscale en esta PC: instalalo y conectalo con 'sudo tailscale up'.")
        token = devices.pair(con, args.name)
        payload = json.dumps({"url": url, "token": token})
        print(f"Dispositivo «{args.name}» vinculado. Escaneá este código con la app de Vostighard:\n")
        show_qr(payload)
        print(f"\nServidor: {url}")
        print("La clave se muestra solo esta vez. Para desvincularlo: python -m server devices / revoke N")
    elif args.command == "devices":
        rows = devices.list_all(con)
        if not rows:
            print("No hay dispositivos vinculados.")
        for d in rows:
            print(f"{d['id']}. {d['name']}  (vinculado {when(d['created'])}, última conexión {when(d['last_seen'])})")
    elif args.command == "revoke":
        print("Desvinculado." if devices.revoke(con, args.id) else "No existe ese dispositivo.")


if __name__ == "__main__":
    main()
