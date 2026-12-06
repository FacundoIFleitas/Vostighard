"""Paired devices. Only a hash of each token is stored."""
import hashlib
import secrets
import time


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def pair(con, name):
    """Register a device; returns its token (shown once, never stored)."""
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO devices (name, token_hash, created) VALUES (?, ?, ?)",
                (name, _hash(token), time.time()))
    con.commit()
    return token


def check(con, token):
    """The device row for a token, or None."""
    if not token:
        return None
    return con.execute("SELECT id, name, created, last_seen FROM devices WHERE token_hash = ?",
                       (_hash(token),)).fetchone()


def seen(con, device_id):
    con.execute("UPDATE devices SET last_seen = ? WHERE id = ?", (time.time(), device_id))
    con.commit()


def list_all(con):
    return con.execute("SELECT id, name, created, last_seen FROM devices ORDER BY id").fetchall()


def revoke(con, device_id):
    """Returns whether the device existed."""
    deleted = con.execute("DELETE FROM devices WHERE id = ?", (device_id,)).rowcount
    con.commit()
    return bool(deleted)
