"""Esquemas del dashboard de KPIs."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DashboardKpis(BaseModel):
    ausencias_hoy: int = 0
    guardias_pendientes: int = 0
    tickets_abiertos: int = 0
    docentes_activos: int = 0
    alumnos_fem_activos: int = 0


class ProporcionActivas(BaseModel):
    """Empresas activas sobre las registradas en un municipio o ciclo."""

    nombre: str
    total: int
    activas: int
    porcentaje: float


class HorasFem(BaseModel):
    alumnos: int
    cursadas: float
    previstas: float
    porcentaje: float


class PublicacionesDepartamento(BaseModel):
    """Solicitudes de publicación RRSS de un departamento y cuántas se han publicado."""

    nombre: str
    total: int
    publicadas: int
    porcentaje: float


class DashboardRrss(BaseModel):
    """KPI 7: publicaciones RRSS por departamento y porcentaje efectivamente publicado.

    Se considera publicada una solicitud resuelta o cerrada (el administrador de RRSS la
    marca así tras publicarla a mano).
    """

    total: int
    publicadas: int
    porcentaje: float
    por_departamento: list[PublicacionesDepartamento]


class ConfiguracionDashboard(BaseModel):
    """Parámetros que fija el equipo directivo (no valores fijos en código)."""

    # Nº de retrasos en el curso escolar a partir del cual un alumno tiene "tasa alta" (KPI 3).
    umbral_retrasos: int
    actualizado_en: datetime | None = None
    actualizado_por_nombre: str | None = None


class ConfiguracionDashboardPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    umbral_retrasos: int = Field(ge=1, le=100)


class RetrasosGrupo(BaseModel):
    grupo: str
    retrasos: int
    alumnos_con_retrasos: int
    alumnos_sobre_umbral: int


class RetrasosModulo(BaseModel):
    modulo: str
    retrasos: int


class AlumnoSobreUmbral(BaseModel):
    alumno_id: str
    nombre: str
    grupo: str
    retrasos: int


class DashboardRetrasos(BaseModel):
    """KPI 3: retrasos por grupo y módulo, y alumnado que alcanza el umbral de tasa alta."""

    curso_escolar: str
    umbral: int
    total: int
    por_grupo: list[RetrasosGrupo]
    por_modulo: list[RetrasosModulo]
    alumnado_sobre_umbral: list[AlumnoSobreUmbral]


class DashboardFem(BaseModel):
    """KPI 5 (empresas activas por municipio y ciclo) y KPI 6 (horas sobre las previstas)."""

    empresas_total: int
    empresas_activas: int
    porcentaje_activas: float
    por_municipio: list[ProporcionActivas]
    por_ciclo: list[ProporcionActivas]
    horas: HorasFem


class AsistenciasConvivencia(BaseModel):
    asistio: int = 0
    no_asistio: int = 0
    sin_marcar: int = 0


class ConvivenciaPorGrupo(BaseModel):
    grupo: str
    derivaciones: int
    franjas_previstas: int


class ConvivenciaPorMes(BaseModel):
    mes: str
    derivaciones: int
    franjas_previstas: int


class TotalPorClave(BaseModel):
    clave: str
    total: int


class TotalPorMes(BaseModel):
    mes: str
    total: int


class GuardiasCurso(BaseModel):
    generadas: int = 0
    cubiertas: int = 0
    porcentaje_cubiertas: float = 0.0


class DashboardAusencias(BaseModel):
    """KPI 4: ausencias del profesorado del curso (solo agregados, F3-06 RF-6)."""

    curso_escolar: str
    total: int
    anuladas: int
    docentes_distintos: int
    por_tipo: list[TotalPorClave]
    por_mes: list[TotalPorMes]
    guardias: GuardiasCurso


class DashboardComisiones(BaseModel):
    """KPI 9: comisiones de servicio gestionadas en el curso (solo agregados, F3-06 RF-7)."""

    curso_escolar: str
    total: int
    anuladas: int
    docentes_distintos: int
    por_estado: list[TotalPorClave]
    por_mes: list[TotalPorMes]


class DashboardConvivencia(BaseModel):
    """KPI 8: uso del aula de convivencia sin nombres ni ids de alumnos (F3-04 RF-11)."""

    curso_escolar: str
    derivaciones: int
    alumnos_distintos: int
    franjas_previstas: int
    asistencias: AsistenciasConvivencia
    por_grupo: list[ConvivenciaPorGrupo]
    por_mes: list[ConvivenciaPorMes]
    franjas_sin_docente: int
