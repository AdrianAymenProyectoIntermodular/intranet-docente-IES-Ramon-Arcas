"""F3-05 CA-12: las rutas y los esquemas de ausencias y comisiones coinciden con `openapi/openapi.yaml`.

Sin BD. El contrato está fuera de `backend/`: en la CI (checkout completo) siempre se encuentra; dentro
del contenedor de desarrollo hay que montarlo, p. ej.
    docker compose run --rm -v ./openapi:/openapi:ro backend python -m pytest -q tests/test_contrato_expedientes.py
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import BaseModel

from app.main import app
from app.models.ausencia import (
    AnulacionRequest,
    Ausencia,
    AusenciaCreate,
    AusenciaEstado,
    AusenciaPaginated,
    AusenciaTipo,
    FirmaProveedor,
    FirmaRequest,
    JustificanteMeta,
)
from app.models.comision import Comision, ComisionCreate, ComisionPaginated

CONTRATO = Path(__file__).resolve().parents[2] / "openapi" / "openapi.yaml"
PREFIJOS = ("/api/v1/ausencias", "/api/v1/comisiones")
METODOS = {"get", "post", "put", "patch", "delete"}

if not CONTRATO.exists():
    pytest.skip(f"No se encuentra {CONTRATO} (móntalo en el contenedor: ver docstring)", allow_module_level=True)

SPEC: dict[str, Any] = yaml.safe_load(CONTRATO.read_text(encoding="utf-8"))
ESQUEMAS: dict[str, Any] = SPEC["components"]["schemas"]


def _propiedades(nombre: str) -> set[str]:
    """Propiedades de un esquema, resolviendo `allOf` y `$ref`."""
    esquema = ESQUEMAS[nombre]
    props = set(esquema.get("properties", {}))
    for parte in esquema.get("allOf", []):
        if "$ref" in parte:
            props |= _propiedades(parte["$ref"].rsplit("/", 1)[-1])
        props |= set(parte.get("properties", {}))
    return props


def test_rutas_implementadas_igual_que_el_contrato() -> None:
    # Esquema que genera la propia aplicación: refleja las rutas que sirve de verdad.
    implementadas = {
        (metodo, ruta)
        for ruta, operaciones in app.openapi()["paths"].items()
        if ruta.startswith(PREFIJOS)
        for metodo in operaciones
        if metodo in METODOS
    }
    contrato = {
        (metodo, ruta)
        for ruta, operaciones in SPEC["paths"].items()
        if ruta.startswith(PREFIJOS)
        for metodo in operaciones
        if metodo in METODOS
    }
    assert implementadas == contrato


@pytest.mark.parametrize(
    ("modelo", "esquema"),
    [
        (Ausencia, "Ausencia"),
        (AusenciaCreate, "AusenciaCreate"),
        (AusenciaPaginated, "AusenciaPaginated"),
        (Comision, "Comision"),
        (ComisionCreate, "ComisionCreate"),
        (ComisionPaginated, "ComisionPaginated"),
        (JustificanteMeta, "JustificanteMeta"),
        (AnulacionRequest, "AnulacionRequest"),
        (FirmaRequest, "FirmaRequest"),
    ],
)
def test_campos_de_los_modelos_igual_que_los_esquemas(modelo: type[BaseModel], esquema: str) -> None:
    assert set(modelo.model_fields) == _propiedades(esquema)


@pytest.mark.parametrize(
    ("enumerado", "esquema"),
    [(AusenciaTipo, "AusenciaTipo"), (AusenciaEstado, "AusenciaEstado"), (FirmaProveedor, "FirmaProveedor")],
)
def test_enumerados_igual_que_el_contrato(enumerado: type, esquema: str) -> None:
    assert [e.value for e in enumerado] == ESQUEMAS[esquema]["enum"]


def test_limites_de_texto_igual_que_el_contrato() -> None:
    for modelo, esquema in ((AusenciaCreate, "AusenciaCreate"), (ComisionCreate, "ComisionCreate")):
        for campo, definicion in ESQUEMAS[esquema]["properties"].items():
            limite = definicion.get("maxLength") or definicion.get("maxItems")
            if limite is None:
                continue
            maximos = [m.max_length for m in modelo.model_fields[campo].metadata if hasattr(m, "max_length")]
            assert maximos == [limite], (esquema, campo)


def test_directorio_igual_que_el_contrato() -> None:
    from app.models.usuario import UsuarioDirectorio

    assert "get" in SPEC["paths"]["/api/v1/usuarios/directorio"]
    assert "get" in app.openapi()["paths"]["/api/v1/usuarios/directorio"]
    assert set(UsuarioDirectorio.model_fields) == _propiedades("UsuarioDirectorio")
