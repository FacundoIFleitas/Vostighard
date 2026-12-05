"""Exports collections, exclusions and weights to a JSON file keyed by file paths.

Usage: python -m tools.export_collections [file.json]
"""
import sys

from core.backup import write_export
from core.database import connect

target = sys.argv[1] if len(sys.argv) > 1 else "colecciones.json"
write_export(connect(), target)
print("Colecciones exportadas a", target)
