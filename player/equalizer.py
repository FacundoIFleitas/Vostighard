"""Ten-band graphic equalizer as an mpv audio filter (ffmpeg's 'equalizer', one octave per band)."""

BANDS = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
MAX_GAIN = 12.0
FLAT = (0.0,) * len(BANDS)

PRESETS = {
    "Plano": FLAT,
    "Más graves": (6, 5, 4, 2, 0, 0, 0, 0, 0, 0),
    "Más agudos": (0, 0, 0, 0, 0, 1, 2, 4, 5, 6),
    "Rock": (4, 3, 2, 0, -1, -1, 1, 3, 4, 4),
    "Voces": (-2, -2, -1, 1, 3, 4, 3, 1, 0, -1),
    "Noche (volumen bajo)": (5, 4, 2, 0, 0, 0, 0, 1, 3, 4),
}
CUSTOM = "Personalizado"
LABEL = "eq"


def band_name(freq):
    return f"{freq // 1000}k" if freq >= 1000 else str(freq)


def preamp(gains):
    """Lowered by the biggest boost, so a boosted band cannot clip."""
    return -max(0.0, *gains)


def filter_graph(gains):
    """mpv 'af' value for these gains (dB per band), or "" when flat."""
    gains = [max(-MAX_GAIN, min(MAX_GAIN, float(g))) for g in gains]
    if not any(gains):
        return ""
    parts = [f"volume={preamp(gains):.1f}dB"] if preamp(gains) else []
    parts += [f"equalizer=f={freq}:t=o:w=1:g={g:.1f}" for freq, g in zip(BANDS, gains) if g]
    return f"@{LABEL}:lavfi=[{','.join(parts)}]"


def preset_of(gains):
    for name, values in PRESETS.items():
        if all(abs(a - b) < 0.05 for a, b in zip(values, gains)):
            return name
    return CUSTOM


def encode(gains):
    return ",".join(f"{g:g}" for g in gains)


def decode(text):
    try:
        gains = tuple(float(x) for x in str(text).split(","))
    except ValueError:
        return FLAT
    return gains if len(gains) == len(BANDS) else FLAT
