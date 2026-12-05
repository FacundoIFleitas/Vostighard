"""Shows the file format and the format mpv sends to the sound card.
If the output sample rate differs from the file's, audio is being resampled.

Usage: python -m tools.audio_check "/path/to/track.flac"
"""
import locale
import sys
import time

import mpv

if len(sys.argv) != 2:
    print(__doc__)
    raise SystemExit(1)

locale.setlocale(locale.LC_NUMERIC, "C")
player = mpv.MPV(vid="no")
player.play(sys.argv[1])
time.sleep(3)
print("Archivo:", player.audio_params)
print("Salida: ", player.audio_out_params)
player.terminate()
