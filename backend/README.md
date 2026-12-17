# Backend (FastAPI)

API REST de la Intranet Docente.

## Módulos con runtime

Auth, usuarios (RGPD), anuncios, tickets, FEM, dashboard, auditoría, alumnado + retrasos, emplazamientos, franjas y horarios, guardias, aula de convivencia y health.  
Contrato sin implementar aún: ausencias, notificaciones.

## Datos de demostración (solo desarrollo)

Carga datos **ficticios** (docentes con distintos roles, horarios, anuncios, tickets, alumnado FEM,
alumnado y retrasos) y activa tu cuenta Google como `admin` + `docente` + `tutor`:

```bash
# Con Docker Compose levantado (raíz del repo)
docker compose exec backend python -m scripts.seed_demo --admin-email tu@correo.com
```

- Solo se ejecuta con `ENVIRONMENT=development`.
- Idempotente: borra y reinserta únicamente los documentos marcados `seed: true` (tu cuenta no se borra).
- Si tu cuenta aún no existe, se crea como alta manual; al entrar con Google se vincula por email.

## Arranque local (API en el host)

1. Levanta Mongo y Redis: `docker compose up mongo redis -d`
2. Entorno virtual e instalación:

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# Ajusta MONGODB_URI=mongodb://localhost:27017 y REDIS_URL=redis://localhost:6379/0
uvicorn app.main:app --reload --port 8000
```

## Arranque con Docker Compose (raíz del repo)

```bash
copy backend\.env.example backend\.env
docker compose up --build
```

Compose incluye healthchecks de Mongo, Redis y backend (`GET /health`). El API no arranca hasta que las dependencias respondan.

API en `http://localhost:8000` — documentación interactiva en `/docs`.  
Liveness: `/health` · Readiness: `/health/ready`.

## Seguridad de sesión (resumen)

- Access JWT: header Bearer; en el frontend solo en memoria (se recupera con cookie refresh).
- Refresh: cookie HttpOnly; Redis.
- Roles de autorización se leen de Mongo en cada request (no se confían los del JWT).
- JWT con `sub` inválido o usuario inexistente → **401** (no 404).
- Cuentas `pendiente` (alta OAuth): pueden `/auth/me` y logout; el negocio exige `activo`.
- Aprobar un alta: admin activo → `PATCH /api/v1/usuarios/{id}` con `{ "estado": "activo" }`.
- Fuera de development: `JWT_SECRET` obligatorio y ≥32 caracteres (falla al arrancar si no).
- `GOOGLE_CLIENT_ID` debe coincidir con el del frontend.

## Capas

```
app/
├── api/        # Routers (HTTP fino)
├── core/       # Config, seguridad JWT, Depends()
├── models/     # Esquemas Pydantic
├── services/   # Lógica de negocio
└── ...
tests/          # Pytest
```

## Tests

Con el stack de Docker Compose levantado (`docker compose up -d`):

```bash
docker compose exec backend pytest -q
```

O en local, con Mongo y Redis en marcha:

```bash
cd backend
pytest -q
```

Los tests vacían colecciones, así que `tests/conftest.py` fuerza siempre la base de datos
`intranet_docente_test` (configurable con `TEST_MONGODB_DB`, siempre con sufijo `_test`) y el
índice 1 de Redis, aunque el entorno apunte a los de desarrollo. La CI de GitHub Actions
(`.github/workflows/ci.yml`) ejecuta esta suite y el lint + build del frontend en cada push y PR.

Contrato: `../openapi/openapi.yaml` y `../docs/api-contract.md`.
