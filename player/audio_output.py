import re
from pathlib import Path

from mutagen import File as MutagenFile

_RATE = re.compile(r"^rate:\s*(\d+)", re.MULTILINE)
_FORMAT = re.compile(r"^format:\s*(\S+)", re.MULTILINE)


def device_formats():
    """[(rate, format)] of the ALSA playback devices that are open right now."""
    found = []
    for params in Path("/proc/asound").glob("card*/pcm*p/sub*/hw_params"):
        try:
            text = params.read_text()
        except OSError:
            continue
        rate, fmt = _RATE.search(text), _FORMAT.search(text)
        if rate:
            found.append((int(rate.group(1)), fmt.group(1) if fmt else ""))
    return found


def describe(codec, file_rate, file_bits, devices):
    """('FLAC · 44,1 kHz · 16 bits', warning or None)."""
    parts = [codec.upper()] if codec else []
    if file_rate:
        parts.append(_khz(file_rate))
    if file_bits:
        parts.append(f"{file_bits} bits")
    text = " · ".join(parts)
    rates = {rate for rate, _fmt in devices}
    if file_rate and rates and file_rate not in rates:
        return text, f"remuestreado a {_khz(min(rates))}"
    return text, None


def stream_format(codec, params):
    """Like file_format, for something mpv is playing from the network (its audio-params)."""
    bits = {"s16": 16, "s32": 24}.get((params or {}).get("format", "").removesuffix("p"))
    lossless = codec in ("flac", "wav", "ape", "wv")
    return codec, (params or {}).get("samplerate"), bits if lossless else None


def _khz(rate):
    value = f"{rate / 1000:.1f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{value} kHz"


def file_format(path):
    """(codec, sample rate, bits per sample) read from the file header."""
    codec = Path(path).suffix.lstrip(".").lower()
    try:
        info = MutagenFile(path).info
    except Exception:
        return codec, None, None
    return codec, getattr(info, "sample_rate", None), getattr(info, "bits_per_sample", None) or None
