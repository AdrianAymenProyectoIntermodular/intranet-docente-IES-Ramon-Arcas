"""F3-05 I3-06: validación de la firma manuscrita (funciones puras, sin BD). CA-7, parte 422."""

import base64
from io import BytesIO

import pytest
from fastapi import HTTPException
from PIL import Image, ImageDraw, PngImagePlugin

from app.services import firma_service


def imagen(
    ancho: int = 400,
    alto: int = 120,
    *,
    formato: str = "PNG",
    fondo: tuple[int, ...] = (255, 255, 255, 0),
    trazo: bool = True,
    grosor: int = 6,
    info: PngImagePlugin.PngInfo | None = None,
) -> bytes:
    modo = "RGBA" if formato == "PNG" else "RGB"
    lienzo = Image.new(modo, (ancho, alto), fondo[: len(modo)])
    if trazo:
        puntos = [(ancho * 0.05, alto * 0.75), (ancho * 0.3, alto * 0.2), (ancho * 0.55, alto * 0.8), (ancho * 0.95, alto * 0.25)]
        ImageDraw.Draw(lienzo).line(puntos, fill=(0, 0, 0, 255)[: len(modo)], width=grosor)
    salida = BytesIO()
    lienzo.save(salida, format=formato, **({"pnginfo": info} if info else {}))
    return salida.getvalue()


def b64(datos: bytes, prefijo: str = "") -> str:
    return prefijo + base64.b64encode(datos).decode()


def rechaza(valor: str, fragmento: str) -> None:
    with pytest.raises(HTTPException) as exc:
        firma_service.validar_firma(valor)
    assert exc.value.status_code == 422
    assert fragmento in exc.value.detail, exc.value.detail


@pytest.mark.parametrize("prefijo", ["", "data:image/png;base64,", "DATA:IMAGE/PNG;BASE64,"])
def test_png_valido_con_o_sin_prefijo(prefijo: str) -> None:
    png = firma_service.validar_firma(b64(imagen(), prefijo))
    with Image.open(BytesIO(png)) as resultado:
        assert resultado.format == "PNG" and resultado.mode == "RGBA" and resultado.size == (400, 120)


def test_jpeg_valido_sobre_fondo_blanco() -> None:
    jpeg = imagen(formato="JPEG", fondo=(255, 255, 255))
    png = firma_service.validar_firma(b64(jpeg, "data:image/jpeg;base64,"))
    assert png.startswith(b"\x89PNG")


def test_no_se_confia_en_el_prefijo() -> None:
    # Prefijo PNG con un JPEG dentro: vale (se mira el formato real) y sale como PNG.
    assert firma_service.validar_firma(b64(imagen(formato="JPEG", fondo=(255, 255, 255)), "data:image/png;base64,"))


def test_quita_los_metadatos() -> None:
    info = PngImagePlugin.PngInfo()
    info.add_text("Author", "dato personal")
    png = firma_service.validar_firma(b64(imagen(info=info)))
    assert b"dato personal" not in png
    with Image.open(BytesIO(png)) as resultado:
        assert "Author" not in resultado.info


def test_mismo_trazo_mismo_png() -> None:
    assert firma_service.validar_firma(b64(imagen())) == firma_service.validar_firma(b64(imagen()))


def gif() -> bytes:
    salida = BytesIO()
    Image.new("P", (200, 80)).save(salida, format="GIF")
    return salida.getvalue()


@pytest.mark.parametrize(
    ("valor", "fragmento"),
    [
        ("esto no es base64 ***", "base64"),
        ("", "vacía"),
        (b64(b"texto plano, no una imagen"), "no es una imagen"),
        (b64(gif()), "PNG o JPEG"),
        (b64(imagen(), "data:image/gif;base64,"), "PNG o JPEG"),
        (b64(imagen(90, 120)), "entre 100×40"),
        (b64(imagen(400, 39)), "entre 100×40"),
        (b64(imagen(2001, 200)), "2000×1000"),
        (b64(imagen(400, 1001)), "2000×1000"),
        (b64(imagen(trazo=False)), "vacía"),  # lienzo transparente
        (b64(imagen(formato="JPEG", fondo=(255, 255, 255), trazo=False)), "vacía"),  # lienzo blanco
        (b64(imagen(1000, 400, grosor=1)), "vacía"),  # un hilo: menos del 0,5 % de píxeles
        (b64(imagen(formato="JPEG", fondo=(0, 0, 0), trazo=False)), "vacía"),  # todo negro: no hay trazo sobre fondo
    ],
)
def test_rechazos_422(valor: str, fragmento: str) -> None:
    rechaza(valor, fragmento)


def test_mayor_de_512_kb() -> None:
    rechaza(b64(b"\x89PNG\r\n\x1a\n" + b"\x00" * firma_service.MAX_BYTES), "512 KB")
    rechaza("A" * (firma_service.MAX_BYTES * 2), "512 KB")  # se corta antes de decodificar


def test_bomba_de_descompresion() -> None:
    # PNG diminuto que declara 20000×20000 px: no llega a cargarse.
    salida = BytesIO()
    Image.new("1", (20000, 20000)).save(salida, format="PNG")
    assert len(salida.getvalue()) < firma_service.MAX_BYTES
    rechaza(b64(salida.getvalue()), "no es una imagen válida")
