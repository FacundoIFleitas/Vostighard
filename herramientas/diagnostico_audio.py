"""Muestra el formato de un archivo y el formato con que mpv lo manda a la placa.

Sirve para ver si hay remuestreo: si "salida" tiene otra frecuencia que
"archivo", el audio se está convirtiendo en el camino.

Uso: python -m herramientas.diagnostico_audio "/ruta/al/tema.flac"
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
time.sleep(3)  # esperamos a que arranque
print("Archivo:", player.audio_params)
print("Salida: ", player.audio_out_params)
player.terminate()
