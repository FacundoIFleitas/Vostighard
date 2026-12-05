"""Lists the automatic backups, or restores one. Close Vostighard first.

Usage: python -m tools.restore_backup            (list)
       python -m tools.restore_backup <number>   (restore; the current database is backed up first)
"""
import shutil
import sys

from core.backup import BACKUP_DIR, backup_file
from core.database import database_path

DB_PATH = database_path()

backups = sorted(BACKUP_DIR.glob("vostighard-*.db"), reverse=True)
if len(sys.argv) == 1:
    if not backups:
        print("No hay copias en", BACKUP_DIR)
    for n, path in enumerate(backups, 1):
        print(f"{n:3}. {path.name}  ({path.stat().st_size // 1024} KB)")
    print("\nPara restaurar: python -m tools.restore_backup <número>")
    raise SystemExit(0)

chosen = backups[int(sys.argv[1]) - 1]
backup_file(DB_PATH)
shutil.copy2(chosen, DB_PATH)
print("Restaurada", chosen.name)
