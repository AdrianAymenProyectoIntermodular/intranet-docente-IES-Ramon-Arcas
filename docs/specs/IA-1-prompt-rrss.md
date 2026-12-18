# IA-1 — Prompt para la IA en las publicaciones RRSS

**Estado:** Aprobada (18-12-2026, por delegación de Adrián) · **Responsable:** Adrián · **Memoria:** §5.2.3 y §5.7

## 1. Problema

El borrador de los tickets `rrss` lo genera `plantilla`, que ordena el texto del docente y se presenta como «IA pendiente de conectar». El funcionamiento acordado con el profesorado es otro: el centro no conecta ningún proveedor de IA y el ticket lleva **un prompt** que el administrador de RRSS copia y pega en una IA para obtener la publicación.

## 2. Requisitos

- **RF-1** Nuevo proveedor `prompt` (`app/services/ia/prompt.py`, cumple `GeneradorBorrador`) y **proveedor por defecto** (`IA_PROVEEDOR=prompt`; valor vacío = `prompt`). `plantilla` sigue disponible.
- **RF-2** El prompt contiene: el papel (redes sociales del IES Ramón Arcas Meca, Lorca), el título, el departamento, la descripción y los nombres de las imágenes adjuntas, y estas reglas: español y tono cercano; 60–120 palabras; no inventar fechas, lugares, cifras ni nombres; no incluir nombres ni datos de alumnos; terminar con `#IESRamonArcas #Lorca` y el hashtag del departamento; devolver solo el texto.
- **RF-3** El contrato no cambia: `borrador.texto` es el prompt y `borrador.proveedor` vale `prompt`.
- **RF-4** PWA (detalle del ticket): con `proveedor == "prompt"`, el bloque se titula «Prompt para la IA», lleva la etiqueta «Cópialo en tu IA», explica qué hacer y el botón dice «Copiar prompt». Con `plantilla`, «Plantilla sin IA».
- **RNF** Sin claves, sin coste y sin dependencias nuevas. Nada se publica automáticamente.

## 3. Criterios de aceptación y pruebas

1. `GeneradorPrompt` incluye todos los datos de la entrada, las reglas de RF-2 y los hashtags (`test_prompt_lleva_los_datos_y_las_reglas`).
2. Sin `IA_PROVEEDOR`, un ticket `rrss` nuevo queda con `proveedor: prompt` y el prompt con su título (`test_prompt_es_el_proveedor_por_defecto`).
3. Los tests de `plantilla`, regeneración y errores siguen en verde.
4. Lint y build del frontend sin errores.

## 4. Diseño técnico

`app/services/ia/prompt.py` (nuevo), `app/services/ia/__init__.py` (registro y defecto), `app/core/config.py`, `backend/.env.example`, `frontend/src/pages/solicitudes/TicketDetalle.tsx`, `frontend/src/services/types.ts`, `tests/test_borrador_rrss.py`, `docs/api-contract.md`, `docs/architecture.md`, `docs/memoria-proyecto.md`.
