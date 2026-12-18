"""Máquina de estados única de ausencias y comisiones de servicio (F3-05 §4).

Funciones puras, sin base de datos ni reloj propio: el servicio les pasa `ahora` y las franjas del
centro. Las usan `ausencia_service` y `comision_service`; la tabla de transiciones solo vive aquí.

    alta ──► registrada ──(genérica, al pasar el fin)──► pendiente_justificante
                 │                                              │ subir justificante
                 └─(administrativa, extraescolar, comisión)──► pendiente_firma ──firmar──► firmada
    registrada / pendiente_justificante / pendiente_firma ──anular──► anulada

`firmada` y `anulada` son finales. Cualquier acción no prevista → 409 con un `detail` que dice el
estado actual y qué falta.
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status

ZONA_CENTRO = ZoneInfo("Europe/Madrid")

REGISTRADA = "registrada"
PENDIENTE_JUSTIFICANTE = "pendiente_justificante"
PENDIENTE_FIRMA = "pendiente_firma"
FIRMADA = "firmada"
ANULADA = "anulada"
FINALES = frozenset({FIRMADA, ANULADA})

# Acciones del usuario (las automáticas, alta y paso del fin, no pasan por la tabla).
JUSTIFICANTE = "justificante"
FIRMA = "firma"
ANULACION = "anulacion"

# Tipo de ausencia que lleva justificante; el resto (y las comisiones) van directos a firma (D-2).
GENERICA = "generica"

TRANSICIONES: Mapping[tuple[str, str], str] = {
    (PENDIENTE_JUSTIFICANTE, JUSTIFICANTE): PENDIENTE_FIRMA,
    (PENDIENTE_FIRMA, FIRMA): FIRMADA,
    (REGISTRADA, ANULACION): ANULADA,
    (PENDIENTE_JUSTIFICANTE, ANULACION): ANULADA,
    (PENDIENTE_FIRMA, ANULACION): ANULADA,
}

# Qué le falta al expediente según su estado, para el `detail` del 409.
_QUE_FALTA: Mapping[str, str] = {
    REGISTRADA: "aún no ha terminado; cuando termine podrás subir el justificante y después firmarla",
    PENDIENTE_JUSTIFICANTE: "sube el justificante antes de firmar",
    PENDIENTE_FIRMA: "solo falta firmarla",
    FIRMADA: "ya está firmada y no admite más cambios",
    ANULADA: "está anulada y no admite más cambios",
}


class FranjaHoraria(Protocol):
    """Lo que se necesita de una franja del centro (`app.models.franja.Franja` lo cumple)."""

    id: str
    inicio: str
    fin: str


def exigir_transicion(doc: Mapping[str, Any], accion: str, *, sujeto: str = "La ausencia") -> str:
    """Estado al que pasa el expediente con `accion`, o 409 si no está permitida en su estado."""
    estado = doc["estado"]
    destino = TRANSICIONES.get((estado, accion))
    if destino is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{sujeto} está en {estado}: {_QUE_FALTA.get(estado, 'la acción no está permitida')}",
        )
    return destino


def _hora(fecha: date, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime.combine(fecha, time(h, m), tzinfo=ZONA_CENTRO)


def inicio_y_fin(doc: Mapping[str, Any], franjas_centro: Sequence[FranjaHoraria]) -> tuple[datetime, datetime]:
    """
    Inicio = `fecha_inicio` a la hora de la primera franja afectada; fin = `fecha_fin` a la hora de la
    última (día completo: primera y última franja del centro). En Europe/Madrid.

    Si una franja del expediente ya no existe en el centro se ignora; si no queda ninguna (o el centro
    no tiene franjas configuradas) se toma el día natural entero.
    """
    fecha_inicio = date.fromisoformat(doc["fecha_inicio"])
    fecha_fin = date.fromisoformat(doc["fecha_fin"])
    ids = set(doc.get("franjas") or [])
    afectadas = [f for f in franjas_centro if f.id in ids] if ids else list(franjas_centro)
    if not afectadas:
        return (
            datetime.combine(fecha_inicio, time.min, tzinfo=ZONA_CENTRO),
            datetime.combine(fecha_fin, time(23, 59, 59), tzinfo=ZONA_CENTRO),
        )
    return (
        _hora(fecha_inicio, min(f.inicio for f in afectadas)),
        _hora(fecha_fin, max(f.fin for f in afectadas)),
    )


def estado_inicial(tipo: str | None, fin: datetime, ahora: datetime) -> str:
    """
    Estado con el que se guarda un alta (`tipo` None = comisión). Las que no llevan justificante pasan
    a `pendiente_firma` en el mismo alta (D-2); una genérica cuyo fin ya pasó nace en
    `pendiente_justificante` (registro a posteriori).
    """
    if tipo != GENERICA:
        return PENDIENTE_FIRMA
    return PENDIENTE_JUSTIFICANTE if ahora >= fin else REGISTRADA


def avanzar(doc: Mapping[str, Any], ahora: datetime, franjas_centro: Sequence[FranjaHoraria]) -> str | None:
    """
    Promoción perezosa (D-1): nuevo estado si una genérica `registrada` ya ha llegado a su fin, o None
    si no cambia. El servicio lo guarda con una actualización condicional sobre `estado: registrada`.
    """
    if doc.get("tipo") != GENERICA or doc.get("estado") != REGISTRADA:
        return None
    _, fin = inicio_y_fin(doc, franjas_centro)
    return PENDIENTE_JUSTIFICANTE if ahora >= fin else None


def solapa(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Dos expedientes coinciden en algún día y franja (lista vacía = día completo, coincide con todo)."""
    if a["fecha_inicio"] > b["fecha_fin"] or b["fecha_inicio"] > a["fecha_fin"]:
        return False
    franjas_a = set(a.get("franjas") or [])
    franjas_b = set(b.get("franjas") or [])
    return not franjas_a or not franjas_b or bool(franjas_a & franjas_b)
