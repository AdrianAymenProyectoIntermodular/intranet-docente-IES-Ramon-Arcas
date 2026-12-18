"""Carga datos de demostración FICTICIOS en MongoDB (solo ENVIRONMENT=development).

Uso (contenedor):
    docker compose exec backend python -m scripts.seed_demo --admin-email tu@correo

Uso (venv local, Mongo expuesto en localhost):
    MONGODB_URI=mongodb://localhost:27017 python -m scripts.seed_demo --admin-email tu@correo

Idempotente: borra y reinserta solo los documentos marcados con ``seed: true``.
Todos los nombres de personas y empresas son inventados.
"""

from __future__ import annotations

import argparse
import asyncio
import random
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.core.config import get_settings
from app.services.ia import EntradaBorrador
from app.services.ia.plantilla import GeneradorPlantilla
from app.services.retraso_service import curso_escolar_de

SEED = {"seed": True}
rng = random.Random(20261126)

DEPARTAMENTOS = [
    "Informática",
    "Matemáticas",
    "Lengua Castellana",
    "Inglés",
    "Geografía e Historia",
    "Física y Química",
]

# (nombre, email, departamento, roles)
DOCENTES: list[tuple[str, str, str, list[str]]] = [
    ("Elena Robles Marín", "elena.robles@demo.intranet", "Matemáticas", ["docente", "directiva"]),
    ("Javier Soler Ibáñez", "javier.soler@demo.intranet", "Geografía e Historia", ["docente", "jefatura"]),
    ("Marta Cánovas Ruiz", "marta.canovas@demo.intranet", "Informática", ["docente", "tutor"]),
    ("Andrés Peñalver Gil", "andres.penalver@demo.intranet", "Informática", ["docente", "responsable_ticket"]),
    ("Lucía Navarro Sáez", "lucia.navarro@demo.intranet", "Lengua Castellana", ["docente"]),
    ("Pablo Mena Cortés", "pablo.mena@demo.intranet", "Inglés", ["docente", "tutor"]),
    ("Irene Ferrer Lozano", "irene.ferrer@demo.intranet", "Física y Química", ["docente"]),
    ("Sergio Alcaraz Vidal", "sergio.alcaraz@demo.intranet", "Matemáticas", ["docente", "responsable_ticket"]),
]
# Competencias de los responsables de solicitudes (memoria: responsable RMI, secretaría, admin RRSS).
COMPETENCIAS = {
    "andres.penalver@demo.intranet": ["rmi"],
    "sergio.alcaraz@demo.intranet": ["compras", "rrss"],
}

PENDIENTES = [
    ("Nuria Belmonte Ros", "nuria.belmonte@demo.intranet"),
    ("Hugo Carrasco Pina", "hugo.carrasco@demo.intranet"),
]

GRUPOS = {
    "1ESO-A": ("1º ESO", ["Matemáticas", "Lengua Castellana", "Inglés", "Geografía e Historia"]),
    "2ESO-B": ("2º ESO", ["Matemáticas", "Física y Química", "Inglés", "Lengua Castellana"]),
    "1DAW": ("1º DAW", ["Programación", "Bases de Datos", "Lenguajes de Marcas", "Sistemas Informáticos"]),
    "2DAW": ("2º DAW", ["DWES", "DWEC", "DIW", "Despliegue"]),
}
NOMBRES = [
    "Aitana", "Bruno", "Carla", "Daniel", "Eva", "Fernando", "Gala", "Héctor", "Inés", "Jorge",
    "Laia", "Marcos", "Noa", "Óscar", "Paula", "Rubén", "Sara", "Tomás", "Valeria", "Yago",
]
APELLIDOS = [
    "Albarracín", "Bermejo", "Cervantes", "Díez", "Escobar", "Fuentes", "Galindo", "Hidalgo",
    "Iniesta", "Jover", "Llamas", "Molina", "Nicolás", "Olmedo", "Prieto", "Quiles", "Rosique",
]
# Empresas ficticias en municipios reales de la comarca. Coordenadas aproximadas
# precalculadas (el seed no depende de la red ni de Nominatim).
# (nombre, dirección, municipio, lat, lon, ciclos, activa)
EMPRESAS: list[tuple[str, str, str, float, float, list[str], bool]] = [
    ("Soluciones Digitales Guadalentín", "Polígono Saprelorca, nave 12", "Lorca", 37.6551, -1.7212, ["DAW", "SMR"], True),
    ("Nexo Software Lorca", "Avenida Juan Carlos I, 40", "Lorca", 37.6735, -1.6978, ["DAW", "DAM"], True),
    ("Estudio Web Alameda", "Alameda de Cervantes, 8", "Lorca", 37.6779, -1.6955, ["DAW"], True),
    ("Gestoría Puerta Nueva", "Calle Corredera, 21", "Lorca", 37.6787, -1.7010, ["Gestión Administrativa"], True),
    ("Redes y Sistemas del Sureste", "Carretera de Granada, km 3", "Puerto Lumbreras", 37.5642, -1.8101, ["SMR", "ASIR"], True),
    ("Cooperativa TecnoSur", "Calle Mayor, 15", "Puerto Lumbreras", 37.5629, -1.8077, ["SMR"], False),
    ("Agencia Creativa Mar de Águilas", "Paseo de Parra, 4", "Águilas", 37.4061, -1.5821, ["DAW", "DAM"], True),
    ("Informática Costa Cálida", "Calle Rey Carlos III, 30", "Águilas", 37.4090, -1.5795, ["SMR"], False),
    ("Asesoría Sierra Espuña", "Avenida de Lorca, 12", "Totana", 37.7682, -1.5021, ["Gestión Administrativa"], True),
    ("Totana Cloud Services", "Polígono El Saladar, parcela 7", "Totana", 37.7604, -1.4917, ["ASIR", "DAW"], True),
    ("Murcia Apps Lab", "Avenida Juan de Borbón, 50", "Murcia", 38.0018, -1.1205, ["DAM", "DAW"], True),
    ("Datos Alhama", "Calle Larga, 3", "Alhama de Murcia", 37.8510, -1.4248, ["ASIR"], False),
]

# (id, inicio, fin, tipo). Recreos reales del centro: 10:05-10:30 y 12:20-12:40.
FRANJAS: list[tuple[str, str, str, str]] = [
    ("1", "08:15", "09:10", "lectiva"),
    ("2", "09:10", "10:05", "lectiva"),
    ("R1", "10:05", "10:30", "recreo"),
    ("3", "10:30", "11:25", "lectiva"),
    ("4", "11:25", "12:20", "lectiva"),
    ("R2", "12:20", "12:40", "recreo"),
    ("5", "12:40", "13:35", "lectiva"),
    ("6", "13:35", "14:30", "lectiva"),
]
LECTIVAS = [f for f in FRANJAS if f[3] == "lectiva"]
RECREOS = [f for f in FRANJAS if f[3] == "recreo"]
ZONAS_RECREO = ["Planta baja", "Primera planta"]
DIAS = ["lunes", "martes", "miercoles", "jueves", "viernes"]
AULAS = ["A1", "A2", "B1", "B2", "Lab. Informática", "Aula Plumier"]


def now() -> datetime:
    return datetime.now(UTC)


def horario_para(departamento: str) -> dict[str, list[dict[str, Any]]]:
    """Semana realista: ~18 clases, 2-3 guardias y alguna reducción."""
    grupos = list(GRUPOS)
    asignaturas = {
        "Informática": ["Programación", "DWES", "DWEC", "Bases de Datos"],
    }.get(departamento, [departamento])
    dias: dict[str, list[dict[str, Any]]] = {}
    guardias = 0
    reducciones = 0
    for dia in DIAS:
        bloques: list[dict[str, Any]] = []
        for franja, inicio, fin, _tipo in LECTIVAS:
            r = rng.random()
            if r < 0.62:
                bloques.append(
                    {
                        "inicio": inicio,
                        "fin": fin,
                        "franja": franja,
                        "tipo": "clase",
                        "asignatura": rng.choice(asignaturas),
                        "grupo": rng.choice(grupos),
                        "aula": rng.choice(AULAS),
                    }
                )
            elif r < 0.74 and guardias < 3:
                guardias += 1
                bloques.append(
                    {"inicio": inicio, "fin": fin, "franja": franja, "tipo": "guardia", "destino": "ordinaria"}
                )
            elif r < 0.80 and reducciones < 2:
                reducciones += 1
                bloques.append(
                    {"inicio": inicio, "fin": fin, "franja": franja, "tipo": "reduccion", "asignatura": "Coordinación"}
                )
        dias[dia] = bloques
    return dias


def asignar_guardias_especiales(horarios: list[dict[str, list[dict[str, Any]]]]) -> None:
    """
    Reparte sobre los horarios sembrados (modifica in situ):
    - guardias de recreo (aula = zona del patio) rotando entre docentes;
    - exactamente una guardia de convivencia por (día, franja lectiva), preferentemente en un
      hueco que el docente ya tenía como guardia o libre; si no hay ninguno, sustituye una clase.
    """
    if not horarios:
        return
    for i, horario in enumerate(horarios):
        for d, dia in enumerate(DIAS):
            for r, (franja, inicio, fin, _tipo) in enumerate(RECREOS):
                if (i + d + r) % 4 == 0:
                    horario[dia].append(
                        {
                            "inicio": inicio,
                            "fin": fin,
                            "franja": franja,
                            "tipo": "guardia",
                            "destino": "ordinaria",
                            "aula": ZONAS_RECREO[(i + d) % len(ZONAS_RECREO)],
                        }
                    )
    k = 0
    for dia in DIAS:
        for franja, inicio, fin, _tipo in LECTIVAS:
            n = len(horarios)
            orden = [(k + j) % n for j in range(n)]
            k += 1

            def bloque_de(idx: int, dia: str = dia, franja: str = franja) -> dict[str, Any] | None:
                return next((b for b in horarios[idx][dia] if b["franja"] == franja), None)

            elegido = next(
                (idx for idx in orden if (b := bloque_de(idx)) is None or b["tipo"] == "guardia"),
                orden[0],
            )
            horarios[elegido][dia] = [b for b in horarios[elegido][dia] if b["franja"] != franja]
            horarios[elegido][dia].append(
                {"inicio": inicio, "fin": fin, "franja": franja, "tipo": "guardia", "destino": "convivencia"}
            )
    for horario in horarios:
        for dia in DIAS:
            horario[dia].sort(key=lambda b: b["inicio"])


async def limpiar(db: AsyncIOMotorDatabase) -> None:
    for col in (
        "usuarios",
        "anuncios",
        "tickets",
        "ticket_comentarios",
        "fem_alumnos",
        "alumnos",
        "retrasos",
        "emplazamientos",
        "fem_empresas",
        # Fase 3 (Aymen): ausencias y comisiones de servicio.
        "ausencias",
        "comisiones",
    ):
        await db[col].delete_many(SEED)


async def sembrar_franjas(db: AsyncIOMotorDatabase) -> None:
    """Franjas del centro (configuración): los horarios sembrados las referencian por id."""
    await db["configuracion"].update_one(
        {"_id": "franjas"},
        {
            "$set": {
                "franjas": [
                    {"id": fid, "inicio": inicio, "fin": fin, "tipo": tipo}
                    for fid, inicio, fin, tipo in FRANJAS
                ],
                "actualizado_en": now(),
                "actualizado_por_id": None,
            }
        },
        upsert=True,
    )


async def sembrar_usuarios(db: AsyncIOMotorDatabase) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    horarios = [horario_para(dep) for _nombre, _email, dep, _roles in DOCENTES]
    asignar_guardias_especiales(horarios)
    for (nombre, email, dep, roles), horario in zip(DOCENTES, horarios, strict=True):
        docs.append(
            {
                **SEED,
                "name": nombre,
                "email": email,
                "departamento": dep,
                "roles": roles,
                "competencias": COMPETENCIAS.get(email, []),
                "estado": "activo",
                "origen_alta": "manual",
                "google_sub": None,
                "horario": horario,
                "horario_version": 0,
                "created_at": now(),
                "updated_at": now(),
            }
        )
    for nombre, email in PENDIENTES:
        docs.append(
            {
                **SEED,
                "name": nombre,
                "email": email,
                "departamento": "",
                "roles": ["docente"],
                "estado": "pendiente",
                "origen_alta": "oauth",
                "google_sub": None,
                "horario": {},
                "created_at": now(),
                "updated_at": now(),
            }
        )
    result = await db["usuarios"].insert_many(docs)
    for doc, oid in zip(docs, result.inserted_ids, strict=True):
        doc["_id"] = oid
    return docs


async def preparar_admin(db: AsyncIOMotorDatabase, email: str) -> dict[str, Any]:
    """Activa (o crea) la cuenta real del usuario como admin. No se marca como seed."""
    email = email.strip().lower()
    base = {
        "estado": "activo",
        "roles": ["admin", "docente", "tutor"],
        "updated_at": now(),
    }
    existente = await db["usuarios"].find_one({"email": email})
    if existente:
        updates: dict[str, Any] = dict(base)
        if not existente.get("departamento"):
            updates["departamento"] = "Informática"
        horario = existente.get("horario") or {}
        if sum(len(v) for v in horario.values()) < 6:
            updates["horario"] = horario_para("Informática")
        await db["usuarios"].update_one({"_id": existente["_id"]}, {"$set": updates})
        return await db["usuarios"].find_one({"_id": existente["_id"]}) or existente
    doc = {
        **base,
        "name": email.split("@")[0].replace(".", " ").title(),
        "email": email,
        "departamento": "Informática",
        "origen_alta": "manual",
        "google_sub": None,
        "horario": horario_para("Informática"),
        "created_at": now(),
    }
    result = await db["usuarios"].insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


async def sembrar_anuncios(db: AsyncIOMotorDatabase, autores: list[dict[str, Any]]) -> int:
    directiva = next(u for u in autores if "directiva" in u["roles"])
    anuncios = [
        ("Claustro ordinario del primer trimestre",
         "Se convoca claustro ordinario el próximo jueves a las 16:30 en el salón de actos. "
         "Orden del día: evaluación inicial, plan de convivencia y propuestas de mejora.",
         None, True, None, 1),
        ("Entrega de notas de la primera evaluación",
         "Las calificaciones deben estar introducidas en Plumier XXI antes del viernes 12. "
         "Recordad revisar las observaciones de cada grupo.",
         None, True, 20, 2),
        ("Simulacro de evacuación",
         "La próxima semana se realizará un simulacro de evacuación sin previo aviso. "
         "Revisad el plan de autoprotección en el tablón de cada aula.",
         None, False, 10, 3),
        ("Reunión de departamento de Informática",
         "Revisión de la programación de FEM y reparto de empresas colaboradoras para 2º DAW.",
         "Informática", False, 7, 1, "2º DAW"),
        ("Banco de recursos de Matemáticas",
         "Se ha actualizado la carpeta compartida con fichas de refuerzo para 1º y 2º de ESO.",
         "Matemáticas", False, None, 4, "1º ESO"),
        ("Semana de la Ciencia",
         "El departamento de Física y Química organiza talleres abiertos del 1 al 5 de diciembre. "
         "Podéis apuntar a vuestros grupos en jefatura.",
         None, False, 15, 5),
        ("Formación en competencia digital docente",
         "Abierto el plazo de inscripción en el curso de competencia digital (nivel B1) del CPR.",
         None, False, 30, 6),
        ("Excursión cancelada (caducado)",
         "Este anuncio caducó y ya no debe aparecer en el tablón.",
         None, False, -1, 9),
    ]
    docs = []
    for titulo, cuerpo, dep, fijado, dias_expira, hace_dias, *resto in anuncios:
        curso = resto[0] if resto else None
        docs.append(
            {
                **SEED,
                "titulo": titulo,
                "cuerpo": cuerpo,
                "departamento": dep,
                "curso": curso,
                "fijado": fijado,
                "expira_en": (now() + timedelta(days=dias_expira)) if dias_expira is not None else None,
                "autor_id": str(directiva["_id"]),
                "creado_en": now() - timedelta(days=hace_dias, hours=rng.randint(0, 6)),
            }
        )
    await db["anuncios"].insert_many(docs)
    return len(docs)


async def sembrar_tickets(db: AsyncIOMotorDatabase, usuarios: list[dict[str, Any]]) -> int:
    activos = [u for u in usuarios if u["estado"] == "activo"]
    def responsable_de(tipo: str) -> dict[str, Any] | None:
        return next((u for u in activos if tipo in u.get("competencias", [])), None)

    # (tipo, título, descripción, estado, datos)
    tickets = [
        ("rmi", "Proyector del aula B2 no enciende", "No da imagen desde el lunes.", "abierto",
         {"aula": "B2", "dispositivos": "Proyector, PC del profesor"}),
        ("rmi", "Ordenadores del Lab. Informática sin red", "Los puestos 7 a 12 no tienen conexión.", "en_proceso",
         {"aula": "Lab. Informática", "dispositivos": "Puestos 7 a 12"}),
        ("rmi", "Pizarra digital descalibrada", "No responde bien al lápiz.", "resuelto",
         {"aula": "A1", "dispositivos": "Pizarra digital"}),
        ("rmi", "Teclado roto en sala de profesores", "Varias teclas no funcionan.", "cerrado",
         {"aula": "Sala de profesores", "dispositivos": "Equipo 3"}),
        ("compras", "Kits de robótica para 1º DAW", "Para las prácticas del segundo trimestre.", "abierto",
         {"articulos": "4 kits Arduino Starter", "precio_total": 180.0, "requiere_presupuesto": True}),
        ("compras", "Material fungible de laboratorio", None, "en_proceso",
         {"articulos": "Probetas (20)\nGuantes de nitrilo (2 cajas)", "precio_total": 95.0, "requiere_presupuesto": False}),
        ("compras", "Licencias de software de diseño", "Licencia educativa gratuita.", "resuelto",
         {"articulos": "10 licencias educativas", "precio_total": 0.0, "requiere_presupuesto": False}),
        ("rrss", "Publicación: Semana de la Ciencia", "Talleres abiertos para 2º ESO durante toda la semana.", "abierto",
         {"departamento": "Física y Química"}),
        ("rrss", "Publicación: visita a empresa de 2º DAW", "Visita a una empresa de desarrollo web de Lorca.", "en_proceso",
         {"departamento": "Informática"}),
        ("rrss", "Publicación: concurso de relato corto", "Fallo del jurado y entrega de premios.", "cerrado",
         {"departamento": "Lengua Castellana"}),
    ]
    comentarios_por_estado = {
        "en_proceso": ["Recibido, lo revisamos esta semana.", "Gracias, quedo a la espera."],
        "resuelto": ["Solucionado. ¿Podéis confirmar que funciona?", "Confirmado, todo correcto."],
        "cerrado": ["Cerrado tras la verificación."],
    }
    n = 0
    for i, (tipo, titulo, descripcion, estado, datos) in enumerate(tickets):
        solicitante = activos[i % len(activos)]
        # Igual que en producción: cada solicitud va al responsable de su tipo.
        asignado = responsable_de(tipo)
        doc = {
            **SEED,
            "tipo": tipo,
            "titulo": titulo,
            "descripcion": descripcion,
            "datos": datos,
            "estado": estado,
            "solicitante_id": str(solicitante["_id"]),
            "asignado_id": str(asignado["_id"]) if asignado else None,
            "creado_en": now() - timedelta(days=len(tickets) - i, hours=rng.randint(0, 8)),
        }
        if tipo == "rrss":
            borrador = await GeneradorPlantilla().generar(
                EntradaBorrador(
                    titulo=titulo.removeprefix("Publicación:").strip(),
                    departamento=datos["departamento"],
                    descripcion=descripcion or "",
                )
            )
            doc["borrador"] = {
                "estado": "listo",
                "texto": borrador.texto,
                "proveedor": borrador.proveedor,
                "modelo": None,
                "generado_en": now(),
                "error": None,
            }
        result = await db["tickets"].insert_one(doc)
        n += 1
        for j, cuerpo in enumerate(comentarios_por_estado.get(estado, [])):
            autor = asignado if j % 2 == 0 and asignado else solicitante
            await db["ticket_comentarios"].insert_one(
                {
                    **SEED,
                    "ticket_id": str(result.inserted_id),
                    "autor_id": str(autor["_id"]),
                    "cuerpo": cuerpo,
                    "creado_en": doc["creado_en"] + timedelta(hours=4 + j * 6),
                }
            )
    return n


async def sembrar_empresas(db: AsyncIOMotorDatabase) -> list[dict[str, Any]]:
    docs = [
        {
            **SEED,
            "nombre": nombre,
            "direccion": direccion,
            "municipio": municipio,
            "lat": lat,
            "lon": lon,
            "ciclos": ciclos,
            "activa": activa,
            "creado_en": now(),
        }
        for nombre, direccion, municipio, lat, lon, ciclos, activa in EMPRESAS
    ]
    result = await db["fem_empresas"].insert_many(docs)
    for doc, oid in zip(docs, result.inserted_ids, strict=True):
        doc["_id"] = oid
    return docs


async def sembrar_fem(db: AsyncIOMotorDatabase, tutores: list[dict[str, Any]]) -> int:
    empresas = [e for e in await sembrar_empresas(db) if e["activa"]]
    docs = []
    for i in range(15):
        nombre = f"{rng.choice(NOMBRES)} {rng.choice(APELLIDOS)} {rng.choice(APELLIDOS)}"
        estado = rng.choices(["activo", "pendiente", "finalizado"], weights=[7, 2, 2])[0]
        horas = {"activo": rng.randint(40, 460), "pendiente": 0, "finalizado": 500}[estado]
        empresa = rng.choice(empresas) if estado != "pendiente" else None
        ciclo = rng.choice(empresa["ciclos"]) if empresa else rng.choice(["DAW", "SMR", "DAM"])
        docs.append(
            {
                **SEED,
                "nombre": nombre,
                "empresa": empresa["nombre"] if empresa else None,
                "empresa_id": str(empresa["_id"]) if empresa else None,
                "ciclo": ciclo,
                "estado": estado,
                "horas_cursadas": horas,
                "horas_totales": 500,
                "tutor_id": str(tutores[i % len(tutores)]["_id"]),
                "creado_en": now(),
            }
        )
    await db["fem_alumnos"].insert_many(docs)
    return len(docs)


async def sembrar_alumnos_y_retrasos(
    db: AsyncIOMotorDatabase, docentes: list[dict[str, Any]]
) -> tuple[int, int]:
    alumnos: list[dict[str, Any]] = []
    usados: set[str] = set()
    for grupo, (curso, _) in GRUPOS.items():
        for _ in range(10):
            while True:
                nombre = f"{rng.choice(NOMBRES)} {rng.choice(APELLIDOS)} {rng.choice(APELLIDOS)}"
                if nombre not in usados:
                    usados.add(nombre)
                    break
            alumnos.append({**SEED, "nombre": nombre, "grupo": grupo, "curso": curso})
    result = await db["alumnos"].insert_many(alumnos)
    for doc, oid in zip(alumnos, result.inserted_ids, strict=True):
        doc["_id"] = oid

    hoy = date.today()
    inicio_curso = date(hoy.year if hoy.month >= 9 else hoy.year - 1, 9, 15)
    dias_curso = max((hoy - inicio_curso).days, 1)
    retrasos: list[dict[str, Any]] = []
    vistos: set[tuple[str, str, str, str]] = set()
    # Unos pocos alumnos acumulan varios retrasos (útil para el umbral de dirección).
    for alumno in rng.sample(alumnos, 18):
        for _ in range(rng.choice([1, 1, 2, 3, 5])):
            fecha = inicio_curso + timedelta(days=rng.randint(0, dias_curso))
            if fecha.weekday() >= 5:
                fecha -= timedelta(days=fecha.weekday() - 4)
            hora = rng.choice(["08:20", "08:25", "08:30", "09:15", "11:35"])
            modulo = rng.choice(GRUPOS[alumno["grupo"]][1])
            clave = (str(alumno["_id"]), fecha.isoformat(), hora, modulo)
            if clave in vistos:
                continue
            vistos.add(clave)
            retrasos.append(
                {
                    **SEED,
                    "alumno_id": str(alumno["_id"]),
                    "fecha": fecha.isoformat(),
                    "hora": hora,
                    "modulo": modulo,
                    "grupo": alumno["grupo"],
                    "curso_escolar": curso_escolar_de(fecha),
                    "registrado_por_id": str(rng.choice(docentes)["_id"]),
                    "creado_en": datetime.combine(fecha, datetime.min.time(), UTC) + timedelta(hours=9),
                }
            )
    if retrasos:
        await db["retrasos"].insert_many(retrasos)
    return alumnos, len(retrasos)


def rejilla(distribucion: str, filas: int, columnas: int) -> list[tuple[int, int, str | None]]:
    """Posiciones de pupitres (fila, columna, equipo) según la plantilla; igual que en la PWA."""
    puestos: list[tuple[int, int, str | None]] = []
    for f in range(filas):
        for c in range(columnas):
            if distribucion == "parejas" and c % 3 == 2:
                continue  # pasillo cada dos pupitres
            if distribucion == "grupos" and (f % 3 == 2 or c % 3 == 2):
                continue
            equipo = None
            if distribucion == "grupos":
                equipo = f"Equipo {(f // 3) * ((columnas + 1) // 3) + c // 3 + 1}"
            puestos.append((f, c, equipo))
    return puestos


async def sembrar_emplazamientos(
    db: AsyncIOMotorDatabase, alumnos: list[dict[str, Any]], docentes: list[dict[str, Any]]
) -> int:
    disenos = [
        ("Parejas", "1ESO-A", "Matemáticas", "parejas", 4, 5),
        ("Grupos de proyecto", "2DAW", "DWES", "grupos", 5, 5),
    ]
    docs = []
    for nombre, grupo, modulo, distribucion, filas, columnas in disenos:
        del_grupo = [a for a in alumnos if a["grupo"] == grupo]
        posiciones = rejilla(distribucion, filas, columnas)
        puestos = []
        for i, (f, c, equipo) in enumerate(posiciones):
            alumno = del_grupo[i] if i < len(del_grupo) else None
            puestos.append(
                {"fila": f, "columna": c, "alumno_id": str(alumno["_id"]) if alumno else None, "equipo": equipo}
            )
        docs.append(
            {
                **SEED,
                "nombre": nombre,
                "grupo": grupo,
                "modulo": modulo,
                "distribucion": distribucion,
                "filas": filas,
                "columnas": columnas,
                "puestos": puestos,
                "autor_id": str(docentes[0]["_id"]),
                "creado_en": now(),
                "actualizado_en": now(),
            }
        )
    await db["emplazamientos"].insert_many(docs)
    return len(docs)


# --- Fase 3 (Aymen): ausencias y comisiones de servicio (F3-05 §6) ---------------------------


def _laborable(desde: date, pasos: int) -> date:
    """Día de lunes a viernes a `pasos` días lectivos de `desde` (negativo = hacia atrás)."""
    dia, paso = desde, 1 if pasos >= 0 else -1
    restantes = abs(pasos)
    while restantes or dia.weekday() > 4:
        dia += timedelta(days=paso)
        if dia.weekday() <= 4:
            restantes -= 1
    return dia


def _expediente(docente: dict[str, Any], dia: date, estado: str, **extra: Any) -> dict[str, Any]:
    """Documento con el esquema que leen las guardias (docente_id, fechas ISO, franjas; vacía = día completo)."""
    return {
        **SEED,
        "docente_id": str(docente["_id"]),
        "estado": estado,
        "fecha_inicio": dia.isoformat(),
        "fecha_fin": dia.isoformat(),
        "franjas": [],
        "motivo": None,
        "registrada_por_id": str(docente["_id"]),
        "firmada": False,
        "firma_proveedor": None,
        "firmada_en": None,
        "documento_id": None,
        "documento_sha256": None,
        "creado_en": now(),
        "actualizado_en": now(),
        **extra,
    }


async def sembrar_ausencias_y_comisiones(db: AsyncIOMotorDatabase, docentes: list[dict[str, Any]]) -> tuple[int, int]:
    """
    Un expediente de cada estado relevante, sin solapes, alrededor de hoy (Europe/Madrid). Sin firmadas:
    un PDF firmado necesita la firma real del docente. Datos ficticios.
    """
    if len(docentes) < 4:
        return 0, 0
    hoy = datetime.now(ZoneInfo("Europe/Madrid")).date()
    a, b, c, d = docentes[:4]
    actividad_id = str(ObjectId())
    ausencias = [
        _expediente(a, _laborable(hoy, -2), "pendiente_justificante", tipo="generica", franjas=["2", "3"],
                    motivo="Revisión médica programada"),
        _expediente(a, _laborable(hoy, 3), "pendiente_firma", tipo="administrativa",
                    motivo="Gestiones administrativas personales"),
        _expediente(b, _laborable(hoy, 2), "registrada", tipo="generica", franjas=["1"], motivo="Cita médica"),
        _expediente(c, _laborable(hoy, -1), "anulada", tipo="administrativa", motivo="Asuntos propios",
                    anulada_en=now(), anulada_por_id=str(c["_id"]), motivo_anulacion="Al final no fue necesario"),
        *[
            _expediente(p, _laborable(hoy, 5), "pendiente_firma", tipo="extraescolar",
                        actividad="Visita al Castillo de Lorca", actividad_id=actividad_id,
                        registrada_por_id=str(b["_id"]))
            for p in (b, c)
        ],
    ]
    for doc in ausencias:
        doc.setdefault("actividad", None)
        doc.setdefault("actividad_id", None)
        doc.setdefault("justificante", None)
    comisiones = [
        _expediente(d, _laborable(hoy, 4), "pendiente_firma", motivo="Jornada de coordinación de la FP Dual",
                    organismo="Consejería de Educación y Formación Profesional",
                    lugar="CPR Región de Murcia, Murcia", observaciones=None),
        _expediente(a, _laborable(hoy, 8), "pendiente_firma", franjas=["4", "5"],
                    motivo="Reunión de tutores de FEM", organismo="Consejería de Educación y Formación Profesional",
                    lugar="IES Ibáñez Martín, Lorca", observaciones="Salida tras el recreo"),
    ]
    await db["ausencias"].insert_many(ausencias)
    await db["comisiones"].insert_many(comisiones)
    return len(ausencias), len(comisiones)


async def main(admin_email: str | None) -> None:
    settings = get_settings()
    if settings.environment != "development":
        raise SystemExit("seed_demo solo puede ejecutarse con ENVIRONMENT=development")

    client: AsyncIOMotorClient = AsyncIOMotorClient(settings.mongodb_uri)
    db = client[settings.mongodb_db]
    try:
        await limpiar(db)
        await sembrar_franjas(db)
        usuarios = await sembrar_usuarios(db)
        activos = [u for u in usuarios if u["estado"] == "activo"]
        tutores = [u for u in activos if "tutor" in u["roles"]]
        docentes = [u for u in activos if "docente" in u["roles"]]

        if admin_email:
            admin = await preparar_admin(db, admin_email)
            tutores = [admin, *tutores]
            activos = [admin, *activos]
            print(f"Cuenta {admin['email']} activa como admin, docente y tutor (id {ObjectId(admin['_id'])}).")

        n_anuncios = await sembrar_anuncios(db, usuarios)
        n_tickets = await sembrar_tickets(db, activos)
        n_fem = await sembrar_fem(db, tutores)
        alumnos, n_retrasos = await sembrar_alumnos_y_retrasos(db, docentes)
        n_alumnos = len(alumnos)
        n_emplazamientos = await sembrar_emplazamientos(db, alumnos, docentes)
        # Fase 3 (Aymen): la cuenta del admin, si se indica, también tiene ausencias y comisiones.
        con_admin = [admin, *docentes] if admin_email else docentes
        n_ausencias, n_comisiones = await sembrar_ausencias_y_comisiones(db, con_admin)
        print(
            "Seed completado en "
            f"'{settings.mongodb_db}': {len(usuarios)} usuarios, {n_anuncios} anuncios, "
            f"{n_tickets} tickets, {n_fem} alumnos FEM, {n_alumnos} alumnos, {n_retrasos} retrasos, "
            f"{n_emplazamientos} emplazamientos, {n_ausencias} ausencias, {n_comisiones} comisiones."
        )
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Datos de demostración ficticios (solo desarrollo).")
    parser.add_argument(
        "--admin-email",
        help="Email de tu cuenta Google: se activa como admin + docente + tutor.",
    )
    args = parser.parse_args()
    asyncio.run(main(args.admin_email))
