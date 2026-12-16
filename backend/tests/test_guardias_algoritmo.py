"""Tests unitarios del algoritmo de selección de guardias (sin BD)."""

import random

from app.services.guardia_algoritmo import elegir_docentes


def test_elige_menor_contador() -> None:
    contadores = {"A": 3, "B": 5, "C": 4}
    assert elegir_docentes(["A", "B", "C"], contadores, 1, random.Random(1)) == ["A"]
    assert elegir_docentes(["A", "B", "C"], contadores, 2, random.Random(1)) == ["A", "C"]


def test_sin_contador_cuenta_cero() -> None:
    # B no tiene contador: cuenta 0 y gana a A (que tiene 2).
    assert elegir_docentes(["A", "B"], {"A": 2}, 1, random.Random(7)) == ["B"]


def test_empate_depende_de_la_semilla() -> None:
    contadores = {"A": 6, "B": 6}
    resultados: dict[str, int] = {}
    for semilla in range(50):
        elegido = elegir_docentes(["A", "B"], contadores, 1, random.Random(semilla))
        assert len(elegido) == 1
        resultados.setdefault(elegido[0], semilla)
        if len(resultados) == 2:
            break
    # Existen semillas que dan cada resultado, y cada una es reproducible.
    assert set(resultados) == {"A", "B"}
    for docente, semilla in resultados.items():
        assert elegir_docentes(["A", "B"], contadores, 1, random.Random(semilla)) == [docente]


def test_no_repite_docente() -> None:
    elegidos = elegir_docentes(["A", "B", "C"], {}, 3, random.Random(3))
    assert sorted(elegidos) == ["A", "B", "C"]


def test_devuelve_menos_si_faltan_candidatos() -> None:
    assert sorted(elegir_docentes(["A", "B"], {}, 5, random.Random(0))) == ["A", "B"]
    assert elegir_docentes([], {}, 2, random.Random(0)) == []


def test_n_cero_devuelve_vacio() -> None:
    assert elegir_docentes(["A", "B"], {}, 0, random.Random(0)) == []
    assert elegir_docentes(["A", "B"], {}, -1, random.Random(0)) == []


def test_candidatos_duplicados_se_cuentan_una_vez() -> None:
    elegidos = elegir_docentes(["A", "A", "B"], {}, 3, random.Random(0))
    assert sorted(elegidos) == ["A", "B"]
