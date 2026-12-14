"""Paired devices. Only a hash of each token is stored."""
import hashlib
import json
import secrets
import subprocess
import time

from server import publish


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def pair(con, name, guest=False):
    """Register a device; returns its token (shown once, never stored).
    A guest only listens: it cannot edit collections, control the PC or count plays."""
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO devices (name, token_hash, created, guest) VALUES (?, ?, ?, ?)",
                (name, _hash(token), time.time(), int(guest)))
    con.commit()
    return token


def check(con, token):
    """The device row for a token, or None."""
    if not token:
        return None
    return con.execute("SELECT id, name, created, last_seen, guest FROM devices WHERE token_hash = ?",
                       (_hash(token),)).fetchone()


def seen(con, device_id):
    con.execute("UPDATE devices SET last_seen = ? WHERE id = ?", (time.time(), device_id))
    con.commit()


def list_all(con):
    return con.execute("SELECT id, name, created, last_seen, guest FROM devices ORDER BY id").fetchall()


def set_guest(con, device_id, guest):
    con.execute("UPDATE devices SET guest = ? WHERE id = ?", (int(guest), device_id))
    con.commit()


def revoke(con, device_id):
    """Returns whether the device existed."""
    deleted = con.execute("DELETE FROM devices WHERE id = ?", (device_id,)).rowcount
    con.commit()
    return bool(deleted)


def tailscale_url():
    """https://<this PC>.<tailnet>.ts.net, or None if Tailscale is not available."""
    try:
        out = subprocess.run([publish.tailscale(), "status", "--json"], capture_output=True, text=True, timeout=10)
        name = json.loads(out.stdout)["Self"]["DNSName"].rstrip(".")
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return None
    return f"https://{name}" if name else None


def pairing_code(url, token):
    """What the app's QR scanner expects."""
    return json.dumps({"url": url, "token": token})
