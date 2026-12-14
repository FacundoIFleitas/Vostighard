"""How Tailscale publishes the server: to the internet with `tailscale funnel` (easy: any phone
with its key connects) or only to the devices in your own tailnet with `tailscale serve`."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from server import PORT

EASY, PRIVATE = "easy", "private"
CONSENT_LINK = re.compile(r"https://login\.tailscale\.com/\S+")


def tailscale():
    """The tailscale command: on PATH, or where its Windows installer puts it."""
    if shutil.which("tailscale") or sys.platform != "win32":
        return "tailscale"
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        candidate = Path(base or "") / "Tailscale" / "tailscale.exe"
        if base and candidate.exists():
            return str(candidate)
    return "tailscale"


def status():
    """EASY, PRIVATE, or None when Tailscale is missing or does not publish the server."""
    try:
        out = subprocess.run([tailscale(), "funnel", "status", "--json"], capture_output=True, text=True, timeout=10)
        config = json.loads(out.stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if not config.get("Web"):
        return None
    return EASY if any(config.get("AllowFunnel", {}).values()) else PRIVATE


def commands(mode, current, port=PORT):
    """What to run to go from the current way (status()) to mode. Funnel may stop and print a
    link: the tailnet's owner has to allow it once, and then the command finishes by itself."""
    if mode == EASY:
        return [[tailscale(), "funnel", "--bg", "--yes", str(port)]]
    serve = [tailscale(), "serve", "--bg", "--yes", str(port)]
    return [[tailscale(), "funnel", "--https=443", "off"], serve] if current is not None else [serve]
