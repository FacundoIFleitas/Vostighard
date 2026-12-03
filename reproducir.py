import argparse

import mpv

from core.database import conectar
from core import colecciones as col, pesos as pw
from core.modos import MODOS, AleatorioDecaimiento

MIN_SEGUNDOS = 30  # un tema cuenta como "escuchado" si sonó esto o la mitad de su duración

parser = argparse.ArgumentParser()
parser.add_argument("coleccion")
parser.add_argument("modo", nargs="?", default="decaimiento", choices=MODOS)
parser.add_argument("--reset", action="store_true", help="reinicia los pesos de la colección")
args = parser.parse_args()

con = conectar()
fila = con.execute("SELECT id FROM collections WHERE nombre = ?", (args.coleccion,)).fetchone()
if fila is None:
    print("No existe esa colección. Disponibles:", [c["nombre"] for c in col.listar(con)])
    raise SystemExit(1)
cid = fila["id"]

if args.reset:
    pw.reset(con, cid)

lista = col.temas(con, cid)
if not lista:
    print("La colección está vacía.")
    raise SystemExit(1)

if args.modo == "decaimiento":
    modo = AleatorioDecaimiento(lista, pesos=pw.cargar(con, cid))
else:
    modo = MODOS[args.modo](lista)

player = mpv.MPV(vid="no")  # sin ventana de video
print(f"{len(lista)} temas, modo {args.modo}. Ctrl+C = saltar tema.")

try:
    while True:
        tema = modo.siguiente()
        extra = ""
        if isinstance(modo, AleatorioDecaimiento):
            extra = f"  [prob. {modo.probabilidades()[tema['id']]:.2%}]"
        print("Suena:", tema["titulo"], extra)

        player.play(tema["ruta"])
        completo = True
        pos = 0
        try:
            player.wait_for_playback()
        except KeyboardInterrupt:
            completo = False
            pos = player.time_pos or 0
            player.stop()

        dur = tema["duracion"] or 0
        minimo = min(MIN_SEGUNDOS, dur * 0.5) if dur else MIN_SEGUNDOS
        if completo or pos >= minimo:
            modo.registrar(tema)
            if isinstance(modo, AleatorioDecaimiento):
                pw.guardar(con, cid, modo.pesos)
        else:
            print("  (saltado antes de tiempo: no cuenta como escuchado)")

        if not completo:
            if input("Enter = siguiente, q = salir: ").strip().lower() == "q":
                break
finally:
    player.terminate()