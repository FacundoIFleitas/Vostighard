"""Sync vostighard.db with the music folder.

Usage: python import_library.py [folder]
"""
import sys

from core.database import connect
from core.importer import import_library

MUSIC_ROOT = "/mnt/general/Musica"

root = sys.argv[1] if len(sys.argv) > 1 else MUSIC_ROOT
con = connect()
r = import_library(con, root)

print(f"Álbumes: {r['albums']}  |  temas nuevos: {r['new']}, "
      f"actualizados: {r['updated']}, borrados: {r['deleted']}")
for table in ("artists", "albums", "tracks"):
    print(table, "->", con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
