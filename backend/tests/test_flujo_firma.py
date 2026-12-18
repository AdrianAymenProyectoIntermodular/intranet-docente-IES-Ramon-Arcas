"""F3-05 CA-1: máquina de estados única (funciones puras, sin BD)."""

from datetime import datetime
from itertools import product

import pytest
from fastapi import HTTPException

from app.models.franja import Franja
from app.services import flujo_firma as ff

FRANJAS = [
    Franja(id="1", inicio="08:15", fin="09:10"),
    Franja(id="2", inicio="09:10", fin="10:05"),
    Franja(id="R1", inicio="10:05", fin="10:30", tipo="recreo"),
    Franja(id="3", inicio="10:30", fin="11:25"),
]
ESTADOS = [ff.REGISTRADA, ff.PENDIENTE_JUSTIFICANTE, ff.PENDIENTE_FIRMA, ff.FIRMADA, ff.ANULADA]
ACCIONES = [ff.JUSTIFICANTE, ff.FIRMA, ff.ANULACION]


def _madrid(texto: str) -> datetime:
    return datetime.fromisoformat(texto).replace(tzinfo=ff.ZONA_CENTRO)


def _doc(**extra: object) -> dict:
    return {"tipo": "generica", "estado": ff.REGISTRADA, "fecha_inicio": "2027-01-12", "fecha_fin": "2027-01-12", "franjas": [], **extra}


# --- Tabla de transiciones -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("estado", "accion", "destino"),
    [
        (ff.PENDIENTE_JUSTIFICANTE, ff.JUSTIFICANTE, ff.PENDIENTE_FIRMA),
        (ff.PENDIENTE_FIRMA, ff.FIRMA, ff.FIRMADA),
        (ff.REGISTRADA, ff.ANULACION, ff.ANULADA),
        (ff.PENDIENTE_JUSTIFICANTE, ff.ANULACION, ff.ANULADA),
        (ff.PENDIENTE_FIRMA, ff.ANULACION, ff.ANULADA),
    ],
)
def test_transiciones_validas(estado: str, accion: str, destino: str) -> None:
    assert ff.exigir_transicion({"estado": estado}, accion) == destino


@pytest.mark.parametrize(
    ("estado", "accion"),
    [par for par in product(ESTADOS, ACCIONES) if par not in ff.TRANSICIONES],
)
def test_cualquier_otra_combinacion_es_409(estado: str, accion: str) -> None:
    with pytest.raises(HTTPException) as exc:
        ff.exigir_transicion({"estado": estado}, accion)
    assert exc.value.status_code == 409
    assert estado in exc.value.detail


def test_estados_finales_no_admiten_nada() -> None:
    for estado, accion in product(ff.FINALES, ACCIONES):
        with pytest.raises(HTTPException):
            ff.exigir_transicion({"estado": estado}, accion)


def test_detail_dice_estado_y_que_falta() -> None:
    with pytest.raises(HTTPException) as exc:
        ff.exigir_transicion({"estado": ff.PENDIENTE_JUSTIFICANTE}, ff.FIRMA)
    assert exc.value.detail == "La ausencia está en pendiente_justificante: sube el justificante antes de firmar"
    with pytest.raises(HTTPException) as exc:
        ff.exigir_transicion({"estado": ff.FIRMADA}, ff.ANULACION, sujeto="La comisión")
    assert exc.value.detail.startswith("La comisión está en firmada:")


# --- Inicio y fin ----------------------------------------------------------------------------


def test_inicio_y_fin_dia_completo_usa_primera_y_ultima_franja_del_centro() -> None:
    inicio, fin = ff.inicio_y_fin(_doc(fecha_fin="2027-01-14"), FRANJAS)
    assert inicio == _madrid("2027-01-12T08:15")
    assert fin == _madrid("2027-01-14T11:25")


def test_inicio_y_fin_por_horas_usa_las_franjas_afectadas() -> None:
    inicio, fin = ff.inicio_y_fin(_doc(franjas=["3", "2"]), FRANJAS)
    assert inicio == _madrid("2027-01-12T09:10")
    assert fin == _madrid("2027-01-12T11:25")


def test_inicio_y_fin_con_desfase_de_madrid() -> None:
    inicio, _ = ff.inicio_y_fin(_doc(), FRANJAS)
    assert inicio.utcoffset().total_seconds() == 3600  # enero: UTC+1


def test_inicio_y_fin_sin_franjas_conocidas_es_el_dia_natural() -> None:
    inicio, fin = ff.inicio_y_fin(_doc(franjas=["borrada"]), FRANJAS)
    assert (inicio.hour, inicio.minute) == (0, 0)
    assert (fin.hour, fin.minute) == (23, 59)
    assert ff.inicio_y_fin(_doc(), []) == (inicio, fin)


# --- Estado inicial y promoción perezosa -----------------------------------------------------


def test_estado_inicial() -> None:
    fin = _madrid("2027-01-12T11:25")
    antes, despues = _madrid("2027-01-12T09:00"), _madrid("2027-01-12T11:25")
    assert ff.estado_inicial("generica", fin, antes) == ff.REGISTRADA
    assert ff.estado_inicial("generica", fin, despues) == ff.PENDIENTE_JUSTIFICANTE
    for tipo in ("administrativa", "extraescolar", None):  # None = comisión
        assert ff.estado_inicial(tipo, fin, antes) == ff.PENDIENTE_FIRMA


def test_avanzar_generica_al_pasar_el_fin() -> None:
    doc = _doc(franjas=["1"])
    assert ff.avanzar(doc, _madrid("2027-01-12T09:09"), FRANJAS) is None
    assert ff.avanzar(doc, _madrid("2027-01-12T09:10"), FRANJAS) == ff.PENDIENTE_JUSTIFICANTE


@pytest.mark.parametrize(
    "doc",
    [
        _doc(tipo="administrativa"),
        _doc(estado=ff.PENDIENTE_FIRMA),
        _doc(estado=ff.ANULADA),
        {k: v for k, v in _doc().items() if k != "tipo"},  # comisión
    ],
)
def test_avanzar_no_toca_el_resto(doc: dict) -> None:
    assert ff.avanzar(doc, _madrid("2027-02-01T12:00"), FRANJAS) is None


# --- Solape ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "esperado"),
    [
        (_doc(), _doc(), True),  # mismo día completo
        (_doc(franjas=["1"]), _doc(), True),  # horas dentro de un día completo
        (_doc(franjas=["1", "2"]), _doc(franjas=["2"]), True),
        (_doc(franjas=["1"]), _doc(franjas=["2"]), False),  # mismo día, otras horas
        (_doc(fecha_fin="2027-01-15"), _doc(fecha_inicio="2027-01-15", fecha_fin="2027-01-15", franjas=["3"]), True),
        (_doc(), _doc(fecha_inicio="2027-01-13", fecha_fin="2027-01-13"), False),  # días distintos
    ],
)
def test_solapa(a: dict, b: dict, esperado: bool) -> None:
    assert ff.solapa(a, b) is esperado
    assert ff.solapa(b, a) is esperado
