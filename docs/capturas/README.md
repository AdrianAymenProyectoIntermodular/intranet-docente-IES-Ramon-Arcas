# Capturas de pantalla

Generadas con los datos ficticios del seed de demostración sobre el stack local (PWA en `http://localhost:5173`, API en `http://localhost:8000`), en escritorio (1280×800) y móvil (390×844), con la cuenta ficticia `demo.admin@iesramonarcas.example` (admin, docente y tutora FEM). Todas se enlazan desde el README raíz.

| Fichero | Ruta | Pantalla |
|---|---|---|
| `inicio.png`, `inicio-movil.png` | `/` | Inicio: «Tu día», tablón y solicitudes abiertas |
| `anuncios.png` | `/anuncios` | Tablón de anuncios |
| `solicitudes.png`, `solicitudes-movil.png` | `/solicitudes` | Solicitudes RMI, compras y RRSS |
| `horario.png`, `horario-movil.png` | `/horario` | Horario semanal |
| `retrasos.png` | `/retrasos` | Registro de retrasos |
| `fem-mapa.png` | `/fem` (pestaña Mapa) | Formación en Empresas: mapa de empresas |
| `direccion.png` | `/direccion` | Indicadores de dirección |
| `usuarios.png` | `/admin/usuarios` | Usuarios y roles |
| `franjas.png` | `/admin/horarios` (pestaña Franjas del centro) | Franjas del centro |
| `perfil.png` | `/perfil` | Mi perfil |

Guardias y aula de convivencia no tienen captura todavía: el seed no genera ausencias ni derivaciones, así que saldrían vacías. Auditoría no se captura a propósito: guarda los inicios de sesión reales de quien haya usado la intranet en local.

## Regenerarlas

Con el stack levantado y la PWA en marcha:

```powershell
docker compose up -d
docker compose exec backend python -m scripts.seed_demo --admin-email demo.admin@iesramonarcas.example
cd frontend; npm run dev        # en otra terminal
node docs/capturas/capturar.mjs
```

El script usa Edge o Chrome en modo headless mediante el protocolo DevTools, sin dependencias (Node ≥ 22). Como el login real es OAuth con Google y no se puede automatizar, pide al backend una sesión local con `scripts/sesion_capturas.py` (solo `ENVIRONMENT=development`), la pone como cookie de refresco y la PWA arranca sola. Al terminar cierra el navegador y revoca todas las sesiones de esa cuenta ficticia. Opciones: `--base http://localhost:5173`, `--api http://localhost:8000`, `--email <cuenta del seed>` y `--browser "ruta\al\navegador.exe"`.

Usa siempre una cuenta ficticia del seed: `revocar` cierra todas las sesiones de la cuenta indicada.
