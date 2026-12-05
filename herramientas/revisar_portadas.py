"""Lista de dónde sale la imagen de cada artista (carpeta, álbum, incrustada o nada).

Uso: python -m herramientas.revisar_portadas
"""
from collections import Counter

from core.database import conectar
from core.portadas import imagen_artista

con = conectar()
cuenta = Counter()
for a in con.execute("SELECT nombre, ruta FROM artists ORDER BY nombre"):
    r = imagen_artista(a["ruta"])
    origen = r[0] if r else "NADA"
    cuenta[origen] += 1
    print(f"{a['nombre']:45} {origen:11} {r[1].name if r else ''}")

print()
print(dict(cuenta))