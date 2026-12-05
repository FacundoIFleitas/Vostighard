"""Escanea la carpeta de música y carga (o actualiza) la base vostighard.db.

Uso: python importar_biblioteca.py [carpeta]
"""
import sys

from core.database import conectar
from core.importer import importar

RAIZ = "/mnt/general/Musica"

raiz = sys.argv[1] if len(sys.argv) > 1 else RAIZ
con = conectar()
r = importar(con, raiz)

print(f"Álbumes: {r['albumes']}  |  temas nuevos: {r['nuevos']}, "
      f"actualizados: {r['actualizados']}, borrados: {r['borrados']}")
for tabla in ("artists", "albums", "tracks"):
    total = con.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]
    print(tabla, "->", total)
