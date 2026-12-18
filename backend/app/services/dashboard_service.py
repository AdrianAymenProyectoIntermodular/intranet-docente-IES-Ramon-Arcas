"""Servicio de KPIs del dashboard."""

from datetime import UTC, date, datetime, timedelta

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.models.dashboard import (
    DashboardAusencias,
    DashboardComisiones,
    GuardiasCurso,
    TotalPorClave,
    TotalPorMes,
    AlumnoSobreUmbral,
    AsistenciasConvivencia,
    ConfiguracionDashboard,
    ConvivenciaPorGrupo,
    ConvivenciaPorMes,
    DashboardConvivencia,
    DashboardFem,
    DashboardKpis,
    DashboardRetrasos,
    DashboardRrss,
    HorasFem,
    ProporcionActivas,
    PublicacionesDepartamento,
    RetrasosGrupo,
    RetrasosModulo,
)
from app.models.fem import FemEstado
from app.models.ticket import TicketEstado, TicketTipo
from app.models.usuario import UsuarioEstado, UsuarioPublic
from app.services import convivencia_acceso, franja_service
from app.services.ausencias_consulta import ANULADA, COLECCIONES, ausentes_en, filtro_vigentes
from app.services.guardia_service import DIAS, ZONA_CENTRO, dia_semana
from app.services.guardia_service import hoy as hoy_centro
from app.services.retraso_service import curso_escolar_de


async def get_kpis(db: AsyncIOMotorDatabase) -> DashboardKpis:
    """Agrega contadores desde las colecciones existentes."""
    # F3-06 RF-5 (G-8): docentes distintos fuera del centro hoy (día de Madrid), sin anuladas.
    hoy = hoy_centro().isoformat()
    fuera: set[str] = set()
    for coleccion in COLECCIONES:
        fuera.update(d for d in await db[coleccion].distinct("docente_id", filtro_vigentes(hoy)) if d)
    ausencias_hoy = len(fuera)
    guardias_pendientes = await db["guardias"].count_documents({"estado": "pendiente"})
    tickets_abiertos = await db["tickets"].count_documents(
        {"estado": {"$in": [TicketEstado.abierto.value, TicketEstado.en_proceso.value]}}
    )
    docentes_activos = await db["usuarios"].count_documents(
        {"estado": UsuarioEstado.activo.value}
    )
    alumnos_fem_activos = await db["fem_alumnos"].count_documents({"estado": FemEstado.activo.value})

    return DashboardKpis(
        ausencias_hoy=ausencias_hoy,
        guardias_pendientes=guardias_pendientes,
        tickets_abiertos=tickets_abiertos,
        docentes_activos=docentes_activos,
        alumnos_fem_activos=alumnos_fem_activos,
    )


def _porcentaje(parte: float, total: float) -> float:
    return round(parte * 100 / total, 1) if total else 0.0


def _proporciones(datos: dict[str, list[int]]) -> list[ProporcionActivas]:
    """{nombre: [total, activas]} → lista ordenada por tamaño."""
    return sorted(
        (
            ProporcionActivas(nombre=k, total=t, activas=a, porcentaje=_porcentaje(a, t))
            for k, (t, a) in datos.items()
        ),
        key=lambda p: (-p.total, p.nombre),
    )


CONFIGURACION = "configuracion"
CONFIG_ID = "dashboard"
# Valor inicial hasta que dirección lo cambie; el umbral vigente siempre se lee de Mongo.
UMBRAL_RETRASOS_INICIAL = 5


async def get_configuracion(db: AsyncIOMotorDatabase) -> ConfiguracionDashboard:
    doc = await db[CONFIGURACION].find_one({"_id": CONFIG_ID}) or {}
    return ConfiguracionDashboard(
        umbral_retrasos=int(doc.get("umbral_retrasos", UMBRAL_RETRASOS_INICIAL)),
        actualizado_en=doc.get("actualizado_en"),
        actualizado_por_nombre=doc.get("actualizado_por_nombre"),
    )


async def put_configuracion(
    db: AsyncIOMotorDatabase, *, umbral_retrasos: int, usuario: UsuarioPublic
) -> tuple[ConfiguracionDashboard, ConfiguracionDashboard]:
    """Guarda la configuración y devuelve (antes, después) para la auditoría."""
    antes = await get_configuracion(db)
    await db[CONFIGURACION].update_one(
        {"_id": CONFIG_ID},
        {
            "$set": {
                "umbral_retrasos": umbral_retrasos,
                "actualizado_en": datetime.now(UTC),
                "actualizado_por_id": usuario.id,
                "actualizado_por_nombre": usuario.name,
            }
        },
        upsert=True,
    )
    return antes, await get_configuracion(db)


async def get_retrasos(db: AsyncIOMotorDatabase, *, curso_escolar: str | None = None) -> DashboardRetrasos:
    """KPI 3: retrasos del curso escolar por grupo y módulo y alumnado que alcanza el umbral."""
    curso = curso_escolar or curso_escolar_de(date.today())
    umbral = (await get_configuracion(db)).umbral_retrasos
    filtro = {"curso_escolar": curso}

    por_alumno = await db["retrasos"].aggregate(
        [
            {"$match": filtro},
            {"$group": {"_id": "$alumno_id", "retrasos": {"$sum": 1}, "grupo": {"$first": "$grupo"}}},
        ]
    ).to_list(None)
    por_modulo = await db["retrasos"].aggregate(
        [
            {"$match": filtro},
            {"$group": {"_id": "$modulo", "retrasos": {"$sum": 1}}},
            {"$sort": {"retrasos": -1, "_id": 1}},
        ]
    ).to_list(None)

    grupos: dict[str, RetrasosGrupo] = {}
    sobre_umbral = [a for a in por_alumno if a["retrasos"] >= umbral]
    for a in por_alumno:
        nombre_grupo = a.get("grupo") or "Sin grupo"
        g = grupos.setdefault(
            nombre_grupo,
            RetrasosGrupo(grupo=nombre_grupo, retrasos=0, alumnos_con_retrasos=0, alumnos_sobre_umbral=0),
        )
        g.retrasos += a["retrasos"]
        g.alumnos_con_retrasos += 1
        g.alumnos_sobre_umbral += 1 if a["retrasos"] >= umbral else 0

    ids = [ObjectId(a["_id"]) for a in sobre_umbral if ObjectId.is_valid(a["_id"])]
    nombres = {str(d["_id"]): d.get("nombre", "") async for d in db["alumnos"].find({"_id": {"$in": ids}}, {"nombre": 1})}
    alumnado = sorted(
        (
            AlumnoSobreUmbral(
                alumno_id=a["_id"],
                nombre=nombres.get(a["_id"], "Alumno desconocido"),
                grupo=a.get("grupo") or "Sin grupo",
                retrasos=a["retrasos"],
            )
            for a in sobre_umbral
        ),
        key=lambda x: (-x.retrasos, x.nombre),
    )

    return DashboardRetrasos(
        curso_escolar=curso,
        umbral=umbral,
        total=sum(a["retrasos"] for a in por_alumno),
        por_grupo=sorted(grupos.values(), key=lambda g: (-g.retrasos, g.grupo)),
        por_modulo=[RetrasosModulo(modulo=m["_id"] or "Sin módulo", retrasos=m["retrasos"]) for m in por_modulo],
        alumnado_sobre_umbral=alumnado,
    )


# Una publicación RRSS cuenta como publicada cuando su solicitud está resuelta o cerrada.
ESTADOS_PUBLICADA = [TicketEstado.resuelto.value, TicketEstado.cerrado.value]


async def get_rrss(db: AsyncIOMotorDatabase) -> DashboardRrss:
    """KPI 7: solicitudes de publicación RRSS por departamento y porcentaje publicado."""
    filas = await db["tickets"].aggregate(
        [
            {"$match": {"tipo": TicketTipo.rrss.value}},
            {
                "$group": {
                    "_id": {"$ifNull": ["$datos.departamento", "Sin departamento"]},
                    "total": {"$sum": 1},
                    "publicadas": {"$sum": {"$cond": [{"$in": ["$estado", ESTADOS_PUBLICADA]}, 1, 0]}},
                }
            },
            {"$sort": {"total": -1, "_id": 1}},
        ]
    ).to_list(None)
    total = sum(f["total"] for f in filas)
    publicadas = sum(f["publicadas"] for f in filas)
    return DashboardRrss(
        total=total,
        publicadas=publicadas,
        porcentaje=_porcentaje(publicadas, total),
        por_departamento=[
            PublicacionesDepartamento(
                nombre=f["_id"] or "Sin departamento",
                total=f["total"],
                publicadas=f["publicadas"],
                porcentaje=_porcentaje(f["publicadas"], f["total"]),
            )
            for f in filas
        ],
    )


async def get_fem(db: AsyncIOMotorDatabase) -> DashboardFem:
    """KPI 5 (empresas activas por municipio y ciclo) y KPI 6 (horas cursadas sobre previstas)."""
    empresas = [e async for e in db["fem_empresas"].find({}, {"municipio": 1, "ciclos": 1, "activa": 1})]
    por_municipio: dict[str, list[int]] = {}
    por_ciclo: dict[str, list[int]] = {}
    for e in empresas:
        activa = 1 if e.get("activa", True) else 0
        m = por_municipio.setdefault(e.get("municipio") or "Sin municipio", [0, 0])
        m[0] += 1
        m[1] += activa
        for ciclo in e.get("ciclos") or []:
            c = por_ciclo.setdefault(ciclo, [0, 0])
            c[0] += 1
            c[1] += activa

    resumen = await db["fem_alumnos"].aggregate(
        [
            {
                "$group": {
                    "_id": None,
                    "alumnos": {"$sum": 1},
                    "cursadas": {"$sum": "$horas_cursadas"},
                    "previstas": {"$sum": {"$ifNull": ["$horas_totales", 500]}},
                }
            }
        ]
    ).to_list(1)
    h = resumen[0] if resumen else {"alumnos": 0, "cursadas": 0, "previstas": 0}
    activas = sum(1 for e in empresas if e.get("activa", True))
    return DashboardFem(
        empresas_total=len(empresas),
        empresas_activas=activas,
        porcentaje_activas=_porcentaje(activas, len(empresas)),
        por_municipio=_proporciones(por_municipio),
        por_ciclo=_proporciones(por_ciclo),
        horas=HorasFem(
            alumnos=h["alumnos"],
            cursadas=float(h["cursadas"]),
            previstas=float(h["previstas"]),
            porcentaje=_porcentaje(h["cursadas"], h["previstas"]),
        ),
    )


def _rango_curso(curso_escolar: str) -> tuple[date, date]:
    inicio = int(curso_escolar.split("/")[0])
    return date(inicio, 9, 1), date(inicio + 1, 8, 31)


async def _titulares_convivencia(db: AsyncIOMotorDatabase) -> dict[tuple[str, str], list[str]]:
    """Mapa `(dia_semana, franja_id) -> [usuario_id]` con guardia de convivencia activa."""
    filtro = {
        "estado": UsuarioEstado.activo.value,
        "$or": [
            {f"horario.{dia}": {"$elemMatch": {"tipo": "guardia", "destino": "convivencia"}}}
            for dia in DIAS
        ],
    }
    mapa: dict[tuple[str, str], list[str]] = {}
    async for u in db["usuarios"].find(filtro, {"horario": 1}):
        uid = str(u["_id"])
        horario = u.get("horario") or {}
        for dia in DIAS:
            for bloque in horario.get(dia, []):
                if bloque.get("tipo") == "guardia" and bloque.get("destino") == "convivencia" and bloque.get("franja"):
                    mapa.setdefault((dia, bloque["franja"]), []).append(uid)
    return mapa


async def _contar_franjas_sin_docente(
    db: AsyncIOMotorDatabase, terminadas: set[tuple[date, str]]
) -> int:
    if not terminadas:
        return 0
    titulares = await _titulares_convivencia(db)
    fechas_iso = sorted({d.isoformat() for d, _ in terminadas})
    sustitutos = {
        (s["fecha"], s["franja"]): s["usuario_id"]
        async for s in db["convivencia_sustituciones"].find({"fecha": {"$in": fechas_iso}})
    }
    oids = [ObjectId(uid) for uid in set(sustitutos.values()) if ObjectId.is_valid(uid)]
    activos = (
        {
            str(u["_id"])
            async for u in db["usuarios"].find(
                {"_id": {"$in": oids}, "estado": UsuarioEstado.activo.value}, {"_id": 1}
            )
        }
        if oids
        else set()
    )
    sin_docente = 0
    for fecha, franja_id in terminadas:
        sustituto = sustitutos.get((fecha.isoformat(), franja_id))
        ausentes = await ausentes_en(db, fecha, franja_id) if sustituto is None else set()
        if (
            convivencia_acceso.decidir_responsable(
                titulares.get((dia_semana(fecha), franja_id), []),
                sustituto,
                sustituto in activos,
                ausentes,
            )
            is None
        ):
            sin_docente += 1
    return sin_docente


async def get_convivencia(
    db: AsyncIOMotorDatabase,
    curso_escolar: str | None = None,
    momento: datetime | None = None,
) -> DashboardConvivencia:
    """KPI 8: uso del aula de convivencia en el curso escolar (solo agregados, sin nombres ni ids)."""
    momento = momento if momento is not None else convivencia_acceso.ahora()
    local = momento.astimezone(ZONA_CENTRO)
    hoy_local = local.date()
    hora_local = local.strftime("%H:%M")

    curso = curso_escolar or curso_escolar_de(hoy_local)
    inicio_curso, fin_curso = _rango_curso(curso)

    docs = [
        d
        async for d in db["convivencia_derivaciones"].find(
            {
                "estado": "activa",
                "fecha_inicio": {"$lte": fin_curso.isoformat()},
                "fecha_fin": {"$gte": inicio_curso.isoformat()},
            }
        )
    ]

    lectivas = await franja_service.lectivas(db)
    lectivas_por_id = {f.id: f for f in lectivas}
    ids_lectivas = [f.id for f in lectivas]

    oids = [ObjectId(aid) for aid in {d["alumno_id"] for d in docs} if ObjectId.is_valid(aid)]
    grupos_alumno = (
        {
            str(a["_id"]): (a.get("grupo") or "Sin grupo")
            async for a in db["alumnos"].find({"_id": {"$in": oids}}, {"grupo": 1})
        }
        if oids
        else {}
    )

    derivaciones_curso = 0
    alumnos_unicos: set[str] = set()
    por_grupo: dict[str, list[int]] = {}
    por_mes: dict[str, list[int]] = {}
    previstas_unicas: set[tuple[str, date, str]] = set()
    slots: list[tuple[str, date, str, bool]] = []
    terminadas_con_derivacion: set[tuple[date, str]] = set()

    for d in docs:
        f_ini = date.fromisoformat(d["fecha_inicio"])
        f_fin = date.fromisoformat(d["fecha_fin"])
        grupo = grupos_alumno.get(d["alumno_id"], "Sin grupo")
        if inicio_curso <= f_ini <= fin_curso:
            derivaciones_curso += 1
            alumnos_unicos.add(d["alumno_id"])
            por_grupo.setdefault(grupo, [0, 0])[0] += 1
            por_mes.setdefault(f_ini.strftime("%Y-%m"), [0, 0])[0] += 1

        franjas_deriv = [fid for fid in (d.get("franjas") or ids_lectivas) if fid in lectivas_por_id]
        dia = max(f_ini, inicio_curso)
        limite = min(f_fin, fin_curso)
        while dia <= limite:
            if dia.weekday() <= 4:
                mes = dia.strftime("%Y-%m")
                for fid in franjas_deriv:
                    clave = (d["alumno_id"], dia, fid)
                    if clave in previstas_unicas:
                        continue
                    previstas_unicas.add(clave)
                    por_grupo.setdefault(grupo, [0, 0])[1] += 1
                    por_mes.setdefault(mes, [0, 0])[1] += 1
                    terminada = dia < hoy_local or (dia == hoy_local and lectivas_por_id[fid].fin <= hora_local)
                    slots.append((str(d["_id"]), dia, fid, terminada))
                    if terminada:
                        terminadas_con_derivacion.add((dia, fid))
            dia += timedelta(days=1)

    asistio = 0
    no_asistio = 0
    sin_marcar = 0
    if slots:
        deriv_ids = [str(d["_id"]) for d in docs]
        marcas = {
            (m["derivacion_id"], m["fecha"], m["franja"]): bool(m["asistio"])
            async for m in db["convivencia_asistencias"].find(
                {
                    "derivacion_id": {"$in": deriv_ids},
                    "fecha": {"$gte": inicio_curso.isoformat(), "$lte": fin_curso.isoformat()},
                },
                {"derivacion_id": 1, "fecha": 1, "franja": 1, "asistio": 1},
            )
        }
        for did, dia, fid, terminada in slots:
            marca = marcas.get((did, dia.isoformat(), fid))
            if marca is True:
                asistio += 1
            elif marca is False:
                no_asistio += 1
            elif terminada:
                sin_marcar += 1

    franjas_sin_docente = await _contar_franjas_sin_docente(db, terminadas_con_derivacion)

    return DashboardConvivencia(
        curso_escolar=curso,
        derivaciones=derivaciones_curso,
        alumnos_distintos=len(alumnos_unicos),
        franjas_previstas=len(previstas_unicas),
        asistencias=AsistenciasConvivencia(asistio=asistio, no_asistio=no_asistio, sin_marcar=sin_marcar),
        por_grupo=[
            ConvivenciaPorGrupo(grupo=g, derivaciones=vals[0], franjas_previstas=vals[1])
            for g, vals in sorted(por_grupo.items(), key=lambda kv: (-kv[1][1], -kv[1][0], kv[0]))
        ],
        por_mes=[
            ConvivenciaPorMes(mes=m, derivaciones=vals[0], franjas_previstas=vals[1])
            for m, vals in sorted(por_mes.items(), key=lambda kv: kv[0])
        ],
        franjas_sin_docente=franjas_sin_docente,
    )


# --- KPIs 4 y 9 (F3-06 RF-6 y RF-7) ----------------------------------------------------------------

TIPOS_AUSENCIA = ("generica", "administrativa", "extraescolar")
ESTADOS_COMISION = ("registrada", "pendiente_firma", "firmada")


async def _expedientes_curso(
    db: AsyncIOMotorDatabase, coleccion: str, curso_escolar: str | None
) -> tuple[str, list[dict], int]:
    """(curso, expedientes no anulados con inicio en el curso, número de anulados)."""
    curso = curso_escolar or curso_escolar_de(hoy_centro())
    inicio, fin = _rango_curso(curso)
    filtro = {"fecha_inicio": {"$gte": inicio.isoformat(), "$lte": fin.isoformat()}}
    vigentes: list[dict] = []
    anulados = 0
    async for doc in db[coleccion].find(filtro, {"docente_id": 1, "estado": 1, "tipo": 1, "fecha_inicio": 1}):
        if doc.get("estado") == ANULADA:
            anulados += 1
        else:
            vigentes.append(doc)
    return curso, vigentes, anulados


def _por_clave(docs: list[dict], campo: str, claves: tuple[str, ...]) -> list[TotalPorClave]:
    cuenta = {c: 0 for c in claves}
    for d in docs:
        valor = d.get(campo)
        if valor in cuenta:
            cuenta[valor] += 1
    return [TotalPorClave(clave=c, total=n) for c, n in cuenta.items()]


def _por_mes(docs: list[dict]) -> list[TotalPorMes]:
    cuenta: dict[str, int] = {}
    for d in docs:
        mes = str(d.get("fecha_inicio", ""))[:7]
        if mes:
            cuenta[mes] = cuenta.get(mes, 0) + 1
    return [TotalPorMes(mes=m, total=n) for m, n in sorted(cuenta.items())]


async def get_ausencias(db: AsyncIOMotorDatabase, curso_escolar: str | None = None) -> DashboardAusencias:
    """KPI 4: ausencias del profesorado del curso, sin nombres ni ids."""
    curso, docs, anuladas = await _expedientes_curso(db, "ausencias", curso_escolar)
    inicio, fin = _rango_curso(curso)
    rango = {"fecha": {"$gte": inicio.isoformat(), "$lte": fin.isoformat()}}
    generadas = await db["guardias"].count_documents(rango)
    cubiertas = await db["guardias"].count_documents({**rango, "estado": "cubierta"})
    return DashboardAusencias(
        curso_escolar=curso,
        total=len(docs),
        anuladas=anuladas,
        docentes_distintos=len({d["docente_id"] for d in docs if d.get("docente_id")}),
        por_tipo=_por_clave(docs, "tipo", TIPOS_AUSENCIA),
        por_mes=_por_mes(docs),
        guardias=GuardiasCurso(
            generadas=generadas, cubiertas=cubiertas, porcentaje_cubiertas=_porcentaje(cubiertas, generadas)
        ),
    )


async def get_comisiones(db: AsyncIOMotorDatabase, curso_escolar: str | None = None) -> DashboardComisiones:
    """KPI 9: comisiones de servicio gestionadas en el curso, sin nombres ni ids."""
    curso, docs, anuladas = await _expedientes_curso(db, "comisiones", curso_escolar)
    return DashboardComisiones(
        curso_escolar=curso,
        total=len(docs),
        anuladas=anuladas,
        docentes_distintos=len({d["docente_id"] for d in docs if d.get("docente_id")}),
        por_estado=_por_clave(docs, "estado", ESTADOS_COMISION),
        por_mes=_por_mes(docs),
    )
