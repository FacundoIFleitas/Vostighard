from core.modos import AleatorioDecaimiento

temas = [{"id": i, "titulo": f"Tema {i}"} for i in range(1, 11)]
modo = AleatorioDecaimiento(temas)

print("Al inicio, cada tema tiene", f'{modo.probabilidades()[1]:.1%}')

tema = modo.siguiente()
modo.registrar(tema)
print("Suena:", tema["titulo"])
print("Su probabilidad ahora:", f'{modo.probabilidades()[tema["id"]]:.1%}')

# 10000 reproducciones simuladas: ¿se reparten parejo?
modo = AleatorioDecaimiento(temas)
conteo = {t["id"]: 0 for t in temas}
for _ in range(10000):
    t = modo.siguiente()
    modo.registrar(t)
    conteo[t["id"]] += 1
print("Reparto en 10000 reproducciones:", conteo)

modo = AleatorioDecaimiento(temas)
tema = temas[0]
for _ in range(30):
    modo.registrar(tema)
print("Tras 30 reproducciones forzadas, el Tema 1 tiene",
      f'{modo.probabilidades()[1]:.2%}')