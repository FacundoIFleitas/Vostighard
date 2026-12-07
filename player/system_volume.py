"""The system's output volume (PipeWire's default sink), which on a USB card with its own
mixer is the hardware volume: changing it keeps the app's bit-perfect signal untouched."""
import re
import subprocess

SINK = "@DEFAULT_AUDIO_SINK@"


def get():
    """0-100, or None if it cannot be read (no wpctl / PipeWire)."""
    try:
        out = subprocess.run(["wpctl", "get-volume", SINK], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"Volume:\s*([\d.]+)", out)
    return round(float(m.group(1)) * 100) if m else None


def set(value):
    """Returns whether it worked."""
    value = max(0, min(100, int(value)))
    try:
        return subprocess.run(["wpctl", "set-volume", SINK, f"{value / 100:.2f}"],
                              capture_output=True, timeout=3).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
