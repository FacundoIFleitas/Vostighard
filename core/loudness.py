"""Measured loudness (EBU R128) per track, and the gain that brings it to a common level."""
import math

REFERENCE = -18.0   # LUFS, the ReplayGain 2 reference level
MAX_BOOST = 12.0
MAX_CUT = 24.0
MODES = ("off", "track", "album")


def pending(con):
    """(track_id, path, mtime) of tracks never measured or changed since."""
    return con.execute(
        "SELECT t.id, t.path, t.mtime FROM tracks t LEFT JOIN loudness l ON l.track_id = t.id "
        "WHERE l.track_id IS NULL OR l.mtime IS NOT t.mtime ORDER BY t.path").fetchall()


def save(con, track_id, lufs, peak, mtime):
    con.execute(
        "INSERT INTO loudness (track_id, lufs, peak, mtime) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(track_id) DO UPDATE SET lufs = excluded.lufs, peak = excluded.peak, mtime = excluded.mtime",
        (track_id, lufs, peak, mtime))
    con.commit()


def gain(lufs, peak):
    """dB to reach REFERENCE; a boost never goes past the peak (no clipping). None if unknown."""
    if lufs is None or not math.isfinite(lufs):
        return None
    g = max(-MAX_CUT, min(MAX_BOOST, REFERENCE - lufs))
    if g > 0 and peak:
        g = min(g, max(0.0, -20 * math.log10(peak)))
    return round(g, 2)


def track_gain(con, track_id):
    row = con.execute("SELECT lufs, peak FROM loudness WHERE track_id = ?", (track_id,)).fetchone()
    return gain(row["lufs"], row["peak"]) if row else None


def album_gain(con, album_id):
    """One gain for the whole album, from the energy of its measured tracks weighted by duration,
    so the differences between its tracks are kept."""
    rows = con.execute(
        "SELECT l.lufs, l.peak, t.duration FROM loudness l JOIN tracks t ON t.id = l.track_id "
        "WHERE t.album_id = ? AND l.lufs IS NOT NULL", (album_id,)).fetchall()
    energy = weight = 0.0
    peak = 0.0
    for row in rows:
        if not math.isfinite(row["lufs"]):
            continue
        d = row["duration"] or 1.0
        energy += d * 10 ** (row["lufs"] / 10)
        weight += d
        peak = max(peak, row["peak"] or 0.0)
    if not weight or not energy:
        return None
    return gain(10 * math.log10(energy / weight), peak)


def gain_for(con, track, mode):
    if mode == "track":
        return track_gain(con, track["id"])
    if mode == "album":
        return album_gain(con, track["album_id"])
    return None
