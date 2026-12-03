from core.database import conectar
from core.importer import importar

con = conectar()
n = importar(con, "/mnt/general/Musica")

print("Álbumes procesados:", n)
for tabla in ("artists", "albums", "tracks"):
    total = con.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]
    print(tabla, "->", total)