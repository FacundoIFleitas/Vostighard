from core.scanner import escanear

albumes = escanear("/mnt/general/Musica")

for a in albumes:
    genero = "/".join(a["generos"]) or "-"
    print(f'{genero} | {a["artista"]} | {a["album"]} ({a["temas"]} temas)')

print()
print("Álbumes:", len(albumes))
print("Artistas:", len({a["artista"] for a in albumes}))
print("Sin artista:", sum(a["artista"] == "(sin artista)" for a in albumes))