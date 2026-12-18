"""Generador por defecto: prepara un prompt para que el responsable de RRSS lo pegue en una IA.

El centro no conecta ningún proveedor de IA (sin claves ni coste): el ticket lleva un prompt
completo y el administrador de RRSS lo copia en la IA que use (ChatGPT, Gemini, Claude…) para
obtener el texto de la publicación (IA-1). Todo el contenido sale de la solicitud.
"""

from app.services.ia.base import Borrador, EntradaBorrador
from app.services.ia.plantilla import CENTRO, HASHTAGS_CENTRO, hashtag

NOMBRE = "prompt"
LOCALIDAD = "Lorca (Región de Murcia)"


class GeneradorPrompt:
    nombre = NOMBRE

    async def generar(self, entrada: EntradaBorrador) -> Borrador:
        etiquetas = [*HASHTAGS_CENTRO]
        if (h := hashtag(entrada.departamento)) and h not in etiquetas:
            etiquetas.append(h)
        datos = [f"- Título de la actividad: {entrada.titulo.strip()}"]
        if entrada.departamento:
            datos.append(f"- Departamento responsable: {entrada.departamento}")
        datos.append(f"- Descripción: {entrada.descripcion.strip() or '(sin descripción)'}")
        if entrada.imagenes:
            datos.append(f"- Imágenes adjuntas ({len(entrada.imagenes)}): {', '.join(entrada.imagenes)}")
        texto = "\n".join(
            [
                f"Actúa como responsable de redes sociales del {CENTRO}, un instituto público de {LOCALIDAD}.",
                "Redacta una publicación para las redes sociales del centro (Instagram y Facebook) sobre esta actividad:",
                "",
                *datos,
                "",
                "Requisitos:",
                "- Escribe en español, con un tono cercano y positivo, dirigido a familias, alumnado y comunidad educativa.",
                "- Entre 60 y 120 palabras, en uno o dos párrafos.",
                "- Usa solo los datos anteriores: no inventes fechas, lugares, cifras ni nombres.",
                "- No incluyas nombres ni datos de alumnos, aunque aparezcan en la descripción.",
                f"- Termina con estas etiquetas: {' '.join(etiquetas)}",
                "- Devuelve solo el texto de la publicación, sin comentarios.",
            ]
        )
        return Borrador(texto=texto, proveedor=NOMBRE)
