"""Configuración cargada desde variables de entorno / .env."""

import base64
import binascii
import json
from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Valor solo permitido en development / tests locales.
_INSECURE_DEFAULT_SECRET = "dev-insecure-secret"


def _parsear_anillo(texto: str) -> dict[str, bytes]:
    """Decodifica GOOGLE_TOKEN_KEYS; lanza ValueError con un mensaje claro si no es válido."""
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise ValueError("GOOGLE_TOKEN_KEYS debe ser un JSON válido") from exc
    if not isinstance(datos, dict) or not datos:
        raise ValueError('GOOGLE_TOKEN_KEYS debe ser un objeto JSON {"<versión>": "<clave base64>"}')
    anillo: dict[str, bytes] = {}
    for version, valor in datos.items():
        try:
            clave = base64.b64decode(str(valor), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"La clave '{version}' de GOOGLE_TOKEN_KEYS no es base64 válido") from exc
        if len(clave) != 32:
            raise ValueError(
                f"La clave '{version}' de GOOGLE_TOKEN_KEYS debe tener exactamente 32 bytes (AES-256)"
            )
        anillo[str(version)] = clave
    return anillo


class Settings(BaseSettings):
    """Ajustes de la aplicación. No subir secretos reales a Git."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Intranet Docente"
    environment: str = "development"

    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "intranet_docente"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = _INSECURE_DEFAULT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 14

    # Client ID de Google OAuth (vacío en tests con mock).
    google_client_id: str = ""

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # En producción debe ser true (HTTPS). En local false para http://localhost.
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cookie_name: str = "refresh_token"
    cookie_path: str = "/api/v1/auth"

    # Borrador de publicaciones RRSS. "plantilla" = generador temporal sin IA.
    # Para conectar un modelo real se añade su proveedor en app/services/ia/.
    ia_proveedor: str = "prompt"
    ia_api_key: str = ""
    ia_modelo: str = ""

    # Nombre del centro en la cabecera de los PDF de ausencias y comisiones (F3-05 §5.3).
    centro_nombre: str = "IES Ramón Arcas Meca (Lorca)"

    # Geocodificación de empresas FEM (Nominatim / OpenStreetMap).
    geocodificacion_activa: bool = True
    nominatim_url: str = "https://nominatim.openstreetmap.org/search"

    # Rate limit (M-3): ventana fija en Redis.
    rate_limit_activo: bool = True
    rate_limit_login: int = 60
    rate_limit_login_ventana_s: int = 300
    rate_limit_adjuntos: int = 20
    rate_limit_adjuntos_ventana_s: int = 600

    # Google Calendar (F4-02): proyecto OAuth propio, distinto del de login.
    google_calendar_client_id: str = ""
    google_calendar_client_secret: str = ""
    # Anillo de claves de cifrado: JSON {"<versión>": "<32 bytes en base64>"}.
    google_token_keys: str = ""
    google_token_key_version: str = ""
    frontend_url: str = "http://localhost:5173"
    calendar_sync_activo: bool = True
    calendar_sync_intervalo_s: int = 30
    calendar_sync_max_intentos: int = 8
    rate_limit_gcal: int = 10
    rate_limit_gcal_ventana_s: int = 600

    @property
    def calendar_configurado(self) -> bool:
        """Calendar solo se ofrece si hay credenciales OAuth y un anillo con la versión activa."""
        if not (self.google_calendar_client_id and self.google_calendar_client_secret):
            return False
        if not (self.google_token_keys and self.google_token_key_version):
            return False
        return self.google_token_key_version in self.anillo_claves()

    def anillo_claves(self) -> dict[str, bytes]:
        """Anillo de claves ya decodificadas (versión -> 32 bytes). Vacío si no está configurado."""
        if not self.google_token_keys:
            return {}
        return _parsear_anillo(self.google_token_keys)

    @model_validator(mode="after")
    def anillo_de_claves_valido(self) -> "Settings":
        """Si hay anillo de claves, debe ser válido y contener la versión activa."""
        if not self.google_token_keys.strip():
            return self
        anillo = _parsear_anillo(self.google_token_keys)
        if self.google_token_key_version not in anillo:
            raise ValueError(
                "GOOGLE_TOKEN_KEY_VERSION debe ser una versión presente en GOOGLE_TOKEN_KEYS"
            )
        return self

    @model_validator(mode="after")
    def jwt_secret_must_be_strong_outside_dev(self) -> "Settings":
        """Fuera de development, exige un secreto JWT fuerte y no el default inseguro."""
        if self.environment == "development":
            return self
        secret = (self.jwt_secret or "").strip()
        if not secret or secret == _INSECURE_DEFAULT_SECRET or len(secret) < 32:
            raise ValueError(
                "JWT_SECRET debe definirse con al menos 32 caracteres "
                "cuando ENVIRONMENT no es 'development'"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Cachea Settings para no releer el entorno en cada request."""
    return Settings()


settings = get_settings()
