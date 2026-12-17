"""Cifrado autenticado (AES-256-GCM) de los tokens de Google (F4-02, RF-12).

El anillo de claves (`GOOGLE_TOKEN_KEYS`) se lee de la configuración en cada llamada. `aad` (dato
asociado, el `usuario_id`) impide que un token cifrado se mueva a otro usuario.
"""

import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


class CredencialesNoDisponibles(Exception):
    """La clave de esa versión no está en el anillo o el texto cifrado no se puede autenticar."""


def cifrar(texto: str, aad: str) -> tuple[str, str, str]:
    """Cifra con la versión activa. Devuelve (cifrado_b64, nonce_b64, key_version)."""
    ajustes = get_settings()
    version = ajustes.google_token_key_version
    clave = ajustes.anillo_claves().get(version)
    if clave is None:
        raise CredencialesNoDisponibles("No hay clave activa para cifrar")
    nonce = os.urandom(12)
    cifrado = AESGCM(clave).encrypt(nonce, texto.encode("utf-8"), aad.encode("utf-8"))
    return base64.b64encode(cifrado).decode(), base64.b64encode(nonce).decode(), version


def descifrar(cifrado_b64: str, nonce_b64: str, key_version: str, aad: str) -> str:
    """Descifra; lanza `CredencialesNoDisponibles` si falta la versión o falla la autenticación."""
    clave = get_settings().anillo_claves().get(key_version)
    if clave is None:
        raise CredencialesNoDisponibles(f"La clave de cifrado versión '{key_version}' no está disponible")
    try:
        claro = AESGCM(clave).decrypt(
            base64.b64decode(nonce_b64), base64.b64decode(cifrado_b64), aad.encode("utf-8")
        )
    except (InvalidTag, ValueError) as exc:
        raise CredencialesNoDisponibles("No se pudo descifrar la credencial") from exc
    return claro.decode("utf-8")
