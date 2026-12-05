"""Recreates collections from a JSON export (for example after rebuilding the database).
Collections with the same name are merged.

Usage: python -m tools.import_collections file.json
"""
import json
import sys

from core.backup import import_collections
from core.database import connect

if len(sys.argv) != 2:
    print(__doc__)
    raise SystemExit(1)
missing = import_collections(connect(), json.loads(open(sys.argv[1], encoding="utf-8").read()))
print("Colecciones importadas.")
if missing:
    print(f"{len(missing)} elementos ya no existen en la biblioteca:")
    for path in missing:
        print("  ", path)
