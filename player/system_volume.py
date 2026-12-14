"""The system's output volume, which on a card with its own mixer (like a USB one) is the
hardware volume: changing it keeps the app's bit-perfect signal untouched. PipeWire's default
sink on Linux, the default playback device's endpoint volume on Windows."""
import re
import subprocess
import sys

SINK = "@DEFAULT_AUDIO_SINK@"
WINDOWS = sys.platform == "win32"


def get():
    """0-100, or None if it cannot be read (no wpctl / PipeWire, no audio device)."""
    if WINDOWS:
        endpoint = _endpoint()
        try:
            return round(endpoint.GetMasterVolumeLevelScalar() * 100) if endpoint is not None else None
        except OSError:
            return None
    try:
        out = subprocess.run(["wpctl", "get-volume", SINK], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"Volume:\s*([\d.]+)", out)
    return round(float(m.group(1)) * 100) if m else None


def set(value):
    """Returns whether it worked."""
    value = max(0, min(100, int(value)))
    if WINDOWS:
        endpoint = _endpoint()
        try:
            return endpoint is not None and endpoint.SetMasterVolumeLevelScalar(value / 100, None) is not False
        except OSError:
            return False
    try:
        return subprocess.run(["wpctl", "set-volume", SINK, f"{value / 100:.2f}"],
                              capture_output=True, timeout=3).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _endpoint():
    """IAudioEndpointVolume of the default playback device (pycaw), or None."""
    try:
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        speakers = AudioUtilities.GetSpeakers()
        volume = getattr(speakers, "EndpointVolume", None)   # pycaw 2024+
        if volume is None:
            from ctypes import POINTER, cast
            from comtypes import CLSCTX_ALL
            volume = cast(speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None),
                          POINTER(IAudioEndpointVolume))
        return volume
    except Exception:   # no pycaw, no device, COM refused
        return None
