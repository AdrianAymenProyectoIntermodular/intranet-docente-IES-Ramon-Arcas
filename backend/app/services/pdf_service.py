"""PDF de ausencias y comisiones de servicio (F3-05 §5.3), reutilizable por los dos expedientes.

ReportLab sin dependencias del sistema (D-8). Las fuentes base (Helvetica) con codificación WinAnsi
cubren tildes, «ñ», «ü», comillas latinas y la raya de las horas. Determinista para los tests: el
canvas usa `invariant=1` y la única hora que se imprime es `ahora`, que se recibe como parámetro.
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from io import BytesIO
from typing import Any, Protocol

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen.canvas import Canvas

from app.core.config import get_settings
from app.services.flujo_firma import ZONA_CENTRO, FranjaHoraria

TITULOS = {
    "ausencia": "Comunicación de ausencia del profesorado",
    "comision": "Solicitud de comisión de servicio",
}
TIPOS_AUSENCIA = {
    "generica": "Genérica",
    "administrativa": "Administrativa",
    "extraescolar": "Actividad extraescolar",
}
SIN_DATO = "—"

ANCHO, ALTO = A4
MARGEN = 20 * mm
ANCHO_UTIL = ANCHO - 2 * MARGEN
COLOR_MARCA = HexColor("#F7A903")  # ámbar del centro (mismo que la PWA)
COLOR_TEXTO = HexColor("#1A1A1A")
COLOR_SUAVE = HexColor("#5F5A52")
ETIQUETA_ANCHO = 45 * mm
FIRMA_ALTO = 32 * mm


class Docente(Protocol):
    """Lo que el PDF necesita del docente (`UsuarioPublic` lo cumple)."""

    name: str
    email: str
    dni: str | None
    telefono: str | None
    departamento: str


def tipo_expediente(expediente: Mapping[str, Any]) -> str:
    """`ausencia` o `comision` (las comisiones no tienen `tipo`)."""
    return "ausencia" if expediente.get("tipo") else "comision"


def _fecha(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def _momento(instante: datetime) -> str:
    local = instante.astimezone(ZONA_CENTRO) if instante.tzinfo else instante
    return f"{local:%d/%m/%Y} a las {local:%H:%M}"


def _fechas(expediente: Mapping[str, Any]) -> str:
    inicio, fin = expediente["fecha_inicio"], expediente["fecha_fin"]
    return _fecha(inicio) if inicio == fin else f"Del {_fecha(inicio)} al {_fecha(fin)}"


def _horario(expediente: Mapping[str, Any], franjas: Sequence[FranjaHoraria]) -> str:
    ids = expediente.get("franjas") or []
    if not ids:
        return "Día completo"
    por_id = {f.id: f for f in franjas}
    partes = []
    for franja_id in sorted(ids, key=lambda i: por_id[i].inicio if i in por_id else i):
        f = por_id.get(franja_id)
        partes.append(f"{f.inicio}–{f.fin}" if f else franja_id)
    return ", ".join(partes)


def _filas_expediente(
    expediente: Mapping[str, Any], franjas: Sequence[FranjaHoraria], participantes: int | None
) -> list[tuple[str, str]]:
    filas: list[tuple[str, str]] = []
    if tipo_expediente(expediente) == "ausencia":
        filas.append(("Tipo", TIPOS_AUSENCIA.get(expediente["tipo"], expediente["tipo"])))
    filas += [("Fechas", _fechas(expediente)), ("Horario", _horario(expediente, franjas))]
    if expediente.get("tipo") == "extraescolar":
        filas.append(("Actividad", expediente.get("actividad") or SIN_DATO))
        if participantes is not None:
            filas.append(("Participantes", str(participantes)))
    if tipo_expediente(expediente) == "comision":
        filas += [
            ("Organismo", expediente.get("organismo") or SIN_DATO),
            ("Lugar", expediente.get("lugar") or SIN_DATO),
        ]
    filas.append(("Motivo", expediente.get("motivo") or SIN_DATO))
    if tipo_expediente(expediente) == "comision" and expediente.get("observaciones"):
        filas.append(("Observaciones", expediente["observaciones"]))
    justificante = expediente.get("justificante")
    if justificante:
        subido = justificante.get("subido_en")
        cuando = f" ({_momento(subido)})" if isinstance(subido, datetime) else ""
        filas.append(("Justificante aportado", f"{justificante['nombre']}{cuando}"))
    return filas


class _Pagina:
    """Escritura de arriba abajo con salto de página si no cabe (extraescolares largas)."""

    def __init__(self, canvas: Canvas) -> None:
        self.c = canvas
        self.y = ALTO - MARGEN

    def reservar(self, alto: float) -> None:
        if self.y - alto < MARGEN + FIRMA_ALTO + 25 * mm:
            self.c.showPage()
            self.y = ALTO - MARGEN

    def seccion(self, titulo: str) -> None:
        self.reservar(14 * mm)
        self.y -= 8 * mm
        self.c.setFillColor(COLOR_TEXTO)
        self.c.setFont("Helvetica-Bold", 11)
        self.c.drawString(MARGEN, self.y, titulo)
        self.y -= 2.5 * mm
        self.c.setStrokeColor(COLOR_MARCA)
        self.c.setLineWidth(1)
        self.c.line(MARGEN, self.y, MARGEN + ANCHO_UTIL, self.y)
        self.y -= 3 * mm

    def fila(self, etiqueta: str, valor: str) -> None:
        lineas = simpleSplit(valor, "Helvetica", 10, ANCHO_UTIL - ETIQUETA_ANCHO) or [SIN_DATO]
        self.reservar(len(lineas) * 5 * mm + 2 * mm)
        self.y -= 5 * mm
        self.c.setFillColor(COLOR_SUAVE)
        self.c.setFont("Helvetica", 9)
        self.c.drawString(MARGEN, self.y, etiqueta)
        self.c.setFillColor(COLOR_TEXTO)
        self.c.setFont("Helvetica", 10)
        for i, linea in enumerate(lineas):
            if i:
                self.y -= 5 * mm
            self.c.drawString(MARGEN + ETIQUETA_ANCHO, self.y, linea)


def _recuadro_firma(c: Canvas, *, firma: bytes | None, ahora: datetime) -> None:
    x, y, ancho, alto = MARGEN + ANCHO_UTIL - 80 * mm, MARGEN + 14 * mm, 80 * mm, FIRMA_ALTO
    c.setStrokeColor(COLOR_SUAVE)
    c.setLineWidth(0.6)
    c.rect(x, y, ancho, alto)
    c.setFillColor(COLOR_SUAVE)
    c.setFont("Helvetica", 8)
    c.drawString(x, y + alto + 2 * mm, "Firma del docente")
    if firma is None:
        c.setFont("Helvetica-Oblique", 10)
        c.drawCentredString(x + ancho / 2, y + alto / 2 - 1.5 * mm, "Pendiente de firma")
        return
    imagen = ImageReader(BytesIO(firma))
    iw, ih = imagen.getSize()
    escala = min((ancho - 6 * mm) / iw, (alto - 10 * mm) / ih)
    w, h = iw * escala, ih * escala
    c.drawImage(imagen, x + (ancho - w) / 2, y + 7 * mm + (alto - 10 * mm - h) / 2, w, h, mask="auto")
    c.setFont("Helvetica", 8)
    c.drawCentredString(x + ancho / 2, y + 2.5 * mm, f"Firmado en pantalla el {_momento(ahora)}")


def generar_pdf(
    expediente: Mapping[str, Any],
    docente: Docente,
    franjas: Sequence[FranjaHoraria],
    *,
    ahora: datetime,
    firma: bytes | None = None,
    participantes: int | None = None,
) -> bytes:
    """
    PDF A4 del expediente con los datos del docente autocompletados (memoria §5.5.3). `firma` es el
    PNG ya validado (`firma_service.validar_firma`); sin él, el recuadro dice «Pendiente de firma».
    `participantes`: número de participantes de una extraescolar. Mismas entradas → mismos bytes.
    """
    tipo = tipo_expediente(expediente)
    buffer = BytesIO()
    c = Canvas(buffer, pagesize=A4, invariant=1, pageCompression=1)
    c.setTitle(TITULOS[tipo])
    c.setAuthor(get_settings().centro_nombre)

    # Cabecera
    c.setFillColor(COLOR_MARCA)
    c.rect(0, ALTO - 9 * mm, ANCHO, 9 * mm, stroke=0, fill=1)
    pagina = _Pagina(c)
    pagina.y -= 6 * mm
    c.setFillColor(COLOR_SUAVE)
    c.setFont("Helvetica", 10)
    c.drawString(MARGEN, pagina.y, get_settings().centro_nombre)
    pagina.y -= 9 * mm
    c.setFillColor(COLOR_TEXTO)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(MARGEN, pagina.y, TITULOS[tipo])

    pagina.seccion("Datos del docente")
    for etiqueta, valor in (
        ("Nombre y apellidos", docente.name),
        ("Correo electrónico", str(docente.email)),
        ("DNI / NIE", docente.dni or SIN_DATO),
        ("Teléfono", docente.telefono or SIN_DATO),
        ("Departamento", docente.departamento or SIN_DATO),
    ):
        pagina.fila(etiqueta, valor)

    pagina.seccion("Datos de la ausencia" if tipo == "ausencia" else "Datos de la comisión")
    for etiqueta, valor in _filas_expediente(expediente, franjas, participantes):
        pagina.fila(etiqueta, valor)

    # Pie: identificador, fecha de generación y recuadro de firma.
    _recuadro_firma(c, firma=firma, ahora=ahora)
    c.setFillColor(COLOR_SUAVE)
    c.setFont("Helvetica", 8)
    c.drawString(MARGEN, MARGEN + 4 * mm, f"Expediente: {expediente['_id']}")
    c.drawString(MARGEN, MARGEN, f"Generado el {_momento(ahora)}")
    c.showPage()
    c.save()
    return buffer.getvalue()
