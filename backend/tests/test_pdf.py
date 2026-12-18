"""F3-05 I3-05: servicio de PDF (funciones puras, sin BD). El texto se lee con pypdf (CA-6)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO

from PIL import Image, ImageDraw
from pypdf import PdfReader

from app.models.franja import Franja
from app.services import pdf_service

FRANJAS = [
    Franja(id="1", inicio="08:15", fin="09:10"),
    Franja(id="2", inicio="09:10", fin="10:05"),
    Franja(id="3", inicio="10:30", fin="11:25"),
]
AHORA = datetime(2027, 1, 11, 11, 30, tzinfo=UTC)  # 12:30 en Madrid


@dataclass
class Docente:
    name: str = "Íñigo Muñoz Pérez"
    email: str = "inigo.munoz@example.com"
    dni: str | None = "12345678Z"
    telefono: str | None = "600111222"
    departamento: str = "Informática"


def ausencia(**extra: object) -> dict:
    return {
        "_id": "64f1a2b3c4d5e6f7a8b9c0d5",
        "tipo": "generica",
        "estado": "pendiente_firma",
        "fecha_inicio": "2027-01-11",
        "fecha_fin": "2027-01-11",
        "franjas": ["2", "1"],
        "motivo": "Revisión médica en el Hospital Rafael Méndez",
        **extra,
    }


def texto(pdf: bytes) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages)


def firma_png() -> bytes:
    imagen = Image.new("RGBA", (400, 120), (255, 255, 255, 0))
    ImageDraw.Draw(imagen).line([(20, 90), (120, 20), (220, 100), (380, 30)], fill=(0, 0, 0, 255), width=6)
    salida = BytesIO()
    imagen.save(salida, format="PNG")
    return salida.getvalue()


def test_es_un_pdf_con_los_datos_autocompletados() -> None:
    pdf = pdf_service.generar_pdf(ausencia(), Docente(), FRANJAS, ahora=AHORA)
    assert pdf.startswith(b"%PDF-")
    contenido = texto(pdf)
    for esperado in (
        "IES Ramón Arcas Meca (Lorca)",
        "Comunicación de ausencia del profesorado",
        "Íñigo Muñoz Pérez",  # tildes y eñe
        "inigo.munoz@example.com",
        "12345678Z",
        "600111222",
        "Informática",
        "Genérica",
        "11/01/2027",
        "08:15–09:10, 09:10–10:05",  # franjas ordenadas por hora, con su raya
        "Revisión médica en el Hospital Rafael Méndez",
        "Pendiente de firma",
        "Expediente: 64f1a2b3c4d5e6f7a8b9c0d5",
        "Generado el 11/01/2027 a las 12:30",  # hora de Madrid
    ):
        assert esperado in contenido, esperado


def test_mismas_entradas_mismos_bytes() -> None:
    uno = pdf_service.generar_pdf(ausencia(), Docente(), FRANJAS, ahora=AHORA)
    dos = pdf_service.generar_pdf(ausencia(), Docente(), FRANJAS, ahora=AHORA)
    assert uno == dos
    otra_hora = pdf_service.generar_pdf(ausencia(), Docente(), FRANJAS, ahora=AHORA.replace(minute=31))
    assert otra_hora != uno


def test_dia_completo_rango_y_datos_que_faltan() -> None:
    pdf = pdf_service.generar_pdf(
        ausencia(franjas=[], fecha_fin="2027-01-13", motivo=None),
        Docente(dni=None, telefono=None),
        FRANJAS,
        ahora=AHORA,
    )
    contenido = texto(pdf)
    assert "Día completo" in contenido and "Del 11/01/2027 al 13/01/2027" in contenido
    assert contenido.count("—") >= 3  # DNI, teléfono y motivo


def test_extraescolar_con_actividad_y_participantes() -> None:
    pdf = pdf_service.generar_pdf(
        ausencia(tipo="extraescolar", actividad="Visita al Castillo de Lorca", franjas=[]),
        Docente(),
        FRANJAS,
        ahora=AHORA,
        participantes=4,
    )
    contenido = texto(pdf)
    assert "Actividad extraescolar" in contenido and "Visita al Castillo de Lorca" in contenido
    assert "Participantes" in contenido and "4" in contenido


def test_justificante_aportado() -> None:
    justificante = {"nombre": "parte médico.pdf", "subido_en": datetime(2027, 1, 11, 9, 40, tzinfo=UTC)}
    contenido = texto(pdf_service.generar_pdf(ausencia(justificante=justificante), Docente(), FRANJAS, ahora=AHORA))
    assert "Justificante aportado" in contenido and "parte médico.pdf (11/01/2027 a las 10:40)" in contenido


def test_comision_de_servicio() -> None:
    comision = {
        "_id": "64f1a2b3c4d5e6f7a8b9c0d6",
        "estado": "pendiente_firma",
        "fecha_inicio": "2027-02-03",
        "fecha_fin": "2027-02-03",
        "franjas": [],
        "motivo": "Jornada de coordinación de FP Dual",
        "organismo": "Consejería de Educación y Formación Profesional",
        "lugar": "Murcia",
        "observaciones": "Salida a las 8:00 desde el centro",
    }
    contenido = texto(pdf_service.generar_pdf(comision, Docente(), FRANJAS, ahora=AHORA))
    assert "Solicitud de comisión de servicio" in contenido and "Datos de la comisión" in contenido
    for esperado in ("Consejería de Educación y Formación Profesional", "Murcia", "Salida a las 8:00 desde el centro"):
        assert esperado in contenido
    assert "Tipo" not in contenido


def test_con_firma_incrusta_la_imagen() -> None:
    sin_firma = pdf_service.generar_pdf(ausencia(), Docente(), FRANJAS, ahora=AHORA)
    firmado = pdf_service.generar_pdf(ausencia(), Docente(), FRANJAS, ahora=AHORA, firma=firma_png())
    contenido = texto(firmado)
    assert "Firmado en pantalla el 11/01/2027 a las 12:30" in contenido and "Pendiente de firma" not in contenido
    assert len(PdfReader(BytesIO(firmado)).pages[0].images) == 1
    assert len(PdfReader(BytesIO(sin_firma)).pages[0].images) == 0
    assert firmado == pdf_service.generar_pdf(ausencia(), Docente(), FRANJAS, ahora=AHORA, firma=firma_png())


def test_motivo_largo_se_reparte_en_lineas() -> None:
    motivo = "Acompañamiento a familiar en tratamiento médico programado. " * 8
    contenido = texto(pdf_service.generar_pdf(ausencia(motivo=motivo.strip()), Docente(), FRANJAS, ahora=AHORA))
    assert "Acompañamiento a familiar" in contenido and "programado." in contenido
    assert len(PdfReader(BytesIO(pdf_service.generar_pdf(ausencia(motivo=motivo), Docente(), FRANJAS, ahora=AHORA))).pages) == 1
