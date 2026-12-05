import random

import pytest

from core.modos import DECAY, PISO, RECOVERY, AleatorioDecaimiento, Secuencial


def temas(n):
    return [{"id": i, "titulo": f"Tema {i}"} for i in range(1, n + 1)]


def test_secuencial_recorre_en_orden_y_vuelve_al_principio():
    modo = Secuencial(temas(3))
    assert [modo.siguiente()["id"] for _ in range(4)] == [1, 2, 3, 1]


def test_secuencial_sigue_desde_el_tema_fijado():
    modo = Secuencial(temas(5))
    modo.fijar({"id": 3})
    assert modo.siguiente()["id"] == 4


def test_decaimiento_baja_a_la_mitad_y_los_demas_no_pasan_de_1():
    modo = AleatorioDecaimiento(temas(10))
    modo.registrar({"id": 1})
    assert modo.pesos[1] == pytest.approx(DECAY)
    assert all(modo.pesos[i] == 1.0 for i in range(2, 11))  # 1.0 * RECOVERY se recorta a 1


def test_decaimiento_recupera_de_a_poco():
    modo = AleatorioDecaimiento(temas(10))
    modo.registrar({"id": 1})
    modo.registrar({"id": 2})
    assert modo.pesos[1] == pytest.approx(DECAY * RECOVERY)


def test_decaimiento_respeta_el_piso():
    n = 10
    modo = AleatorioDecaimiento(temas(n))
    for _ in range(50):
        modo.registrar({"id": 1})
    # con los demás en 1.0, la probabilidad del tema 1 queda en PISO / n
    assert modo.probabilidades()[1] == pytest.approx(PISO / n)


def test_decaimiento_usa_pesos_guardados_e_ignora_temas_que_ya_no_estan():
    modo = AleatorioDecaimiento(temas(3), pesos={2: 0.25, 99: 0.1})
    assert modo.pesos == {1: 1.0, 2: 0.25, 3: 1.0}


def test_decaimiento_reparte_parejo_a_la_larga():
    random.seed(1)
    modo = AleatorioDecaimiento(temas(10))
    conteo = {i: 0 for i in range(1, 11)}
    for _ in range(10000):
        t = modo.siguiente()
        modo.registrar(t)
        conteo[t["id"]] += 1
    assert min(conteo.values()) > 800 and max(conteo.values()) < 1200
