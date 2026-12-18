"""Proveedores de generación de borradores RRSS.

Por defecto, `prompt` (IA-1): el ticket lleva un prompt que el responsable de RRSS copia en una IA.
`plantilla` ordena el texto del docente sin IA.

Para conectar un modelo real:
1. Crear `app/services/ia/<proveedor>.py` con una clase que cumpla `GeneradorBorrador`
   (usar `settings.ia_api_key` y `settings.ia_modelo`; lanzar `ErrorGeneracion` si falla).
2. Registrarla en `PROVEEDORES`.
3. Poner `IA_PROVEEDOR=<proveedor>` en `backend/.env`.
"""

from collections.abc import Callable

from app.core.config import get_settings
from app.services.ia.base import Borrador, EntradaBorrador, ErrorGeneracion, GeneradorBorrador
from app.services.ia.plantilla import GeneradorPlantilla
from app.services.ia.prompt import GeneradorPrompt

PROVEEDORES: dict[str, Callable[[], GeneradorBorrador]] = {
    "prompt": GeneradorPrompt,
    "plantilla": GeneradorPlantilla,
}


def obtener_generador() -> GeneradorBorrador:
    nombre = (get_settings().ia_proveedor or "prompt").strip().lower()
    fabrica = PROVEEDORES.get(nombre)
    if fabrica is None:
        raise ErrorGeneracion(f"Proveedor de IA desconocido: {nombre}")
    return fabrica()


__all__ = ["Borrador", "EntradaBorrador", "ErrorGeneracion", "GeneradorBorrador", "obtener_generador"]
