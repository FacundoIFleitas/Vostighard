"""How Tailscale publishes the server: to the internet with `tailscale funnel` (easy: any phone
with its key connects) or only to the devices in your own tailnet with `tailscale serve`."""
import json
import re
import subprocess

from server import PORT

EASY, PRIVATE = "easy", "private"
CONSENT_LINK = re.compile(r"https://login\.tailscale\.com/\S+")


def status():
    """EASY, PRIVATE, or None when Tailscale is missing or does not publish the server."""
    try:
        out = subprocess.run(["tailscale", "funnel", "status", "--json"], capture_output=True, text=True, timeout=10)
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
        return [["tailscale", "funnel", "--bg", "--yes", str(port)]]
    serve = ["tailscale", "serve", "--bg", "--yes", str(port)]
    return [["tailscale", "funnel", "--https=443", "off"], serve] if current is not None else [serve]
