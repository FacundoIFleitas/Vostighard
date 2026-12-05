"""Sync vostighard.db with the music folder.

Usage: python import_library.py [folder]
"""
import sys

from core.database import connect
from core.importer import guess_root, import_library

con = connect()
root = sys.argv[1] if len(sys.argv) > 1 else guess_root(con)
if root is None:
    sys.exit("Uso: python import_library.py CARPETA  (la base está vacía, falta la carpeta de música)")
r = import_library(con, root)

print(f"Álbumes: {r['albums']}  |  temas nuevos: {r['new']}, "
      f"actualizados: {r['updated']}, borrados: {r['deleted']}, movidos: {r['moved']}")
for table in ("artists", "albums", "tracks"):
    print(table, "->", con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
