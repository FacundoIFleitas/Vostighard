from core.database import conectar
from core import colecciones as col

con = conectar()
cid = col.crear(con, "Prueba")

for nombre in ("Sui Generis", "Rammstein"):
    for a in col.buscar_artistas(con, nombre):
        col.agregar(con, cid, "artist", a["id"])
        print("Agregado:", a["nombre"])

print("Temas en la colección:", len(col.temas(con, cid)))
for c in col.listar(con):
    print(dict(c))