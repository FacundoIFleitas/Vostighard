import argparse

from core.database import conectar
from core import colecciones as col

con = conectar()


def elegir(resultados, descripcion):
    """Si hay varios resultados, deja elegir uno por número."""
    if not resultados:
        print("No se encontró nada.")
        return None
    if len(resultados) == 1:
        return resultados[0]
    for i, r in enumerate(resultados, 1):
        print(f"  {i}. {descripcion(r)}")
    try:
        n = int(input("Número (Enter = cancelar): "))
        return resultados[n - 1]
    except (ValueError, IndexError):
        print("Cancelado.")
        return None


def coleccion_o_salir(nombre):
    cid = col.id_por_nombre(con, nombre)
    if cid is None:
        print("No existe esa colección. Usá: python gestor.py listar")
        raise SystemExit(1)
    return cid


def cmd_crear(a):
    col.crear(con, a.nombre)
    print("Colección lista:", a.nombre)


def cmd_listar(a):
    if a.nombre:
        cid = coleccion_o_salir(a.nombre)
        for tipo, nombre in col.contenido(con, cid):
            print(f"  [{tipo}] {nombre}")
        print("Temas totales:", len(col.temas(con, cid)))
    else:
        for c in col.listar(con):
            print(f"  {c['nombre']}  ({c['items']} ítems)")


def cmd_agregar(a):
    cid = coleccion_o_salir(a.coleccion)
    if a.album:
        r = elegir(col.buscar_albumes(con, a.texto),
                   lambda x: f"{x['artista']} - [{x['anio']}] {x['titulo']}")
        if r:
            col.agregar(con, cid, "album", r["id"])
            print("Agregado álbum:", r["titulo"])
    else:
        r = elegir(col.buscar_artistas(con, a.texto), lambda x: x["nombre"])
        if r:
            col.agregar(con, cid, "artist", r["id"])
            print("Agregado artista:", r["nombre"])


def cmd_quitar(a):
    cid = coleccion_o_salir(a.coleccion)
    if a.album:
        r = elegir(col.buscar_albumes(con, a.texto),
                   lambda x: f"{x['artista']} - [{x['anio']}] {x['titulo']}")
        if r:
            col.quitar(con, cid, "album", r["id"])
            print("Quitado álbum:", r["titulo"])
    else:
        r = elegir(col.buscar_artistas(con, a.texto), lambda x: x["nombre"])
        if r:
            col.quitar(con, cid, "artist", r["id"])
            print("Quitado artista:", r["nombre"])


def cmd_borrar(a):
    cid = coleccion_o_salir(a.nombre)
    if input(f"¿Borrar '{a.nombre}'? (s/N): ").strip().lower() == "s":
        col.borrar(con, cid)
        print("Borrada.")


def cmd_renombrar(a):
    cid = coleccion_o_salir(a.nombre)
    col.renombrar(con, cid, a.nuevo)
    print("Renombrada a:", a.nuevo)


p = argparse.ArgumentParser(description="Gestor de colecciones de Vostighard")
sub = p.add_subparsers(dest="cmd", required=True)

s = sub.add_parser("crear");  s.add_argument("nombre");  s.set_defaults(f=cmd_crear)
s = sub.add_parser("listar"); s.add_argument("nombre", nargs="?"); s.set_defaults(f=cmd_listar)

s = sub.add_parser("agregar")
s.add_argument("coleccion"); s.add_argument("texto")
s.add_argument("--album", action="store_true", help="buscar álbumes en vez de artistas")
s.set_defaults(f=cmd_agregar)

s = sub.add_parser("quitar")
s.add_argument("coleccion"); s.add_argument("texto")
s.add_argument("--album", action="store_true")
s.set_defaults(f=cmd_quitar)

s = sub.add_parser("borrar");    s.add_argument("nombre"); s.set_defaults(f=cmd_borrar)
s = sub.add_parser("renombrar"); s.add_argument("nombre"); s.add_argument("nuevo"); s.set_defaults(f=cmd_renombrar)

args = p.parse_args()
args.f(args)