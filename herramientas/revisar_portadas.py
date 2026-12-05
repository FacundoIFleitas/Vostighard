"""Lista de dónde sale la imagen de cada artista (carpeta, álbum, incrustada o nada).

Uso: python -m herramientas.revisar_portadas
"""
from collections import Counter
from pathlib import Path

from core.database import conectar
from core.portadas import imagen_artista

con = conectar()
cuenta = Counter()
for a in con.execute("SELECT nombre, ruta FROM artists ORDER BY nombre"):
    r = imagen_artista(a["ruta"])
    if r is None:
        origen, detalle = "NADA", ""
    elif isinstance(r, bytes):
        origen, detalle = "incrustada", f"{len(r) // 1024} KB"
    elif Path(r).parent == Path(a["ruta"]):
        origen, detalle = "artista", r.name
    else:
        origen, detalle = "album", r.name
    cuenta[origen] += 1
    print(f"{a['nombre']:45} {origen:11} {detalle}")

print()
print(dict(cuenta))
