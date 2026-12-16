"""Selección de docentes para guardias: función pura, sin BD (memoria §5.4.2, §5.13)."""

import random
from collections.abc import Mapping, Sequence


def elegir_docentes(
    candidatos: Sequence[str],
    contadores: Mapping[str, int],
    n: int,
    rng: random.Random,
) -> list[str]:
    """
    Devuelve hasta `n` docentes distintos con menor contador (sin contador = 0).

    Se baraja primero y se ordena después de forma estable: el orden por contador manda y,
    entre empatados, queda el orden aleatorio del barajado (sorteo). `candidatos` debe contener
    solo los disponibles del hueco concreto: nunca se compara contra todo el claustro.
    """
    if n <= 0:
        return []
    unicos = list(dict.fromkeys(candidatos))
    rng.shuffle(unicos)
    unicos.sort(key=lambda d: contadores.get(d, 0))
    return unicos[:n]
