import time
import mpv

player = mpv.MPV()
player.play("/mnt/general/Musica/Serú Girán/[1978] Serú Girán/07- Voy a Mil.flac")

time.sleep(3)  # esperamos a que arranque
print("Formato del archivo:", player.audio_params)
print("Formato de salida:  ", player.audio_out_params)

player.wait_for_playback()