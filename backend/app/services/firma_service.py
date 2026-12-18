"""Firma manuscrita de ausencias y comisiones (F3-05 §5.4).

`validar_firma` es pura: decodifica de forma acotada, comprueba el formato real con Pillow y devuelve
un PNG RGBA limpio (sin metadatos) para incrustarlo en el PDF. Nunca se guarda ni se ejecuta el
base64 tal cual, ni la imagen por separado: solo vive dentro del PDF firmado (minimización, §8).
El PDF firmado se guarda en GridFS (bucket `documentos`) con su SHA-256.
"""

import base64
import binascii
import hashlib
import re
import warnings
from io import BytesIO
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase, AsyncIOMotorGridFSBucket
from PIL import Image, UnidentifiedImageError

BUCKET_DOCUMENTOS = "documentos"
MAX_BYTES = 512 * 1024
ANCHO_MIN, ALTO_MIN = 100, 40
ANCHO_MAX, ALTO_MAX = 2000, 1000
MIN_TRAZO = 0.005  # 0,5 % de píxeles de trazo: rechaza el lienzo en blanco
# Pillow avisa por encima de este número de píxeles y falla al doble: muy por debajo de su defecto
# (≈ 89 Mpx) para que una «bomba» de descompresión no llegue a cargarse.
Image.MAX_IMAGE_PIXELS = ANCHO_MAX * ALTO_MAX

_PREFIJO = re.compile(r"^data:image/(png|jpeg);base64,", re.IGNORECASE)
_FORMATOS = {"PNG", "JPEG"}
_OPACO = 128
_CONTRASTE = 64  # cuánto más oscuro que el fondo tiene que ser un píxel para contar como trazo


def _422(detalle: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detalle)


def _hay_trazo(imagen: Image.Image) -> bool:
    """
    Trazo = píxel opaco y bastante más oscuro que el fondo. El fondo es transparente (lienzo de la PWA)
    o el tono más frecuente de los píxeles opacos (p. ej. el blanco de un JPEG).
    """
    rgba = imagen.convert("RGBA")
    opaco = rgba.getchannel("A").point(lambda a: 255 if a >= _OPACO else 0)
    # Histograma de grises solo de los píxeles opacos (sin recorrerlos uno a uno en Python).
    histograma = rgba.convert("L").histogram(mask=opaco)
    opacos = sum(histograma)
    total = rgba.width * rgba.height
    if not opacos:
        return False
    if opacos < total / 2:
        fondo = 255  # mayoría transparente: el trazo es lo que se ha pintado encima
    else:
        fondo = max(range(256), key=histograma.__getitem__)
    trazo = sum(histograma[: max(fondo - _CONTRASTE + 1, 0)])
    return trazo >= total * MIN_TRAZO


def validar_firma(firma_base64: str) -> bytes:
    """Imagen de la firma validada (todas las causas → 422) y normalizada a PNG RGBA sin metadatos."""
    texto = firma_base64.strip()
    if texto.lower().startswith("data:"):
        prefijo = _PREFIJO.match(texto)
        if prefijo is None:
            raise _422("La firma debe ser una imagen PNG o JPEG (data:image/png;base64,…)")
        texto = texto[prefijo.end() :]
    # Acotado antes de decodificar: 4 caracteres base64 = 3 bytes.
    if len(texto) > (MAX_BYTES * 4) // 3 + 4:
        raise _422("La imagen de la firma no puede superar 512 KB")
    try:
        datos = base64.b64decode(texto, validate=True)
    except (binascii.Error, ValueError):
        raise _422("La firma no está codificada en base64 válido") from None
    if not datos:
        raise _422("La firma está vacía")
    if len(datos) > MAX_BYTES:
        raise _422("La imagen de la firma no puede superar 512 KB")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(datos)) as imagen:
                formato = imagen.format
                imagen.verify()
            if formato not in _FORMATOS:
                raise _422("La firma debe ser una imagen PNG o JPEG")
            with Image.open(BytesIO(datos)) as imagen:
                ancho, alto = imagen.size
                if not (ANCHO_MIN <= ancho <= ANCHO_MAX and ALTO_MIN <= alto <= ALTO_MAX):
                    raise _422(
                        f"La firma debe medir entre {ANCHO_MIN}×{ALTO_MIN} y {ANCHO_MAX}×{ALTO_MAX} píxeles"
                    )
                imagen.load()
                rgba = imagen.convert("RGBA")
    except HTTPException:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, OSError, SyntaxError):
        raise _422("La firma no es una imagen válida") from None

    if not _hay_trazo(rgba):
        raise _422("La firma está vacía: traza tu firma antes de enviarla")
    # Imagen nueva a partir de los píxeles: no arrastra metadatos (EXIF, textos, perfiles).
    limpia = Image.frombytes("RGBA", rgba.size, rgba.tobytes())
    salida = BytesIO()
    limpia.save(salida, format="PNG")
    return salida.getvalue()


# --- Documentos firmados (GridFS) ---------------------------------------------------------


def _bucket(db: AsyncIOMotorDatabase) -> AsyncIOMotorGridFSBucket:
    return AsyncIOMotorGridFSBucket(db, bucket_name=BUCKET_DOCUMENTOS)


def sha256(contenido: bytes) -> str:
    return hashlib.sha256(contenido).hexdigest()


async def guardar_documento(db: AsyncIOMotorDatabase, pdf: bytes, *, nombre: str, metadata: dict[str, Any]) -> str:
    """Guarda el PDF firmado y devuelve su id. La metadata lleva `tipo_expediente`, `expediente_id`, `docente_id`."""
    archivo_id = await _bucket(db).upload_from_stream(nombre, pdf, metadata={**metadata, "sha256": sha256(pdf)})
    return str(archivo_id)


async def leer_documento(db: AsyncIOMotorDatabase, documento_id: str) -> bytes:
    stream = await _bucket(db).open_download_stream(ObjectId(documento_id))
    return await stream.read()


async def borrar_documento(db: AsyncIOMotorDatabase, documento_id: str) -> None:
    await _bucket(db).delete(ObjectId(documento_id))
