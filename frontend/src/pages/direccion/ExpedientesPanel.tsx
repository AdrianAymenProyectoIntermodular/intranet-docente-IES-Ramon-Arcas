import { useMemo, useState } from 'react'
import { ErrorState, Skeleton } from '../../components/ui/Feedback'
import { Field, Select } from '../../components/ui/Field'
import { Panel } from '../../components/ui/Panel'
import { useApi } from '../../hooks/useApi'
import { getDashboardAusencias, getDashboardComisiones } from '../../services/modulos'
import type { TotalPorClave, TotalPorMes } from '../../services/types'
import { cursoEscolarActual, cursosDisponibles } from './cursoEscolar'

const TIPOS: Record<string, string> = {
  generica: 'Genérica',
  administrativa: 'Administrativa',
  extraescolar: 'Extraescolar',
}

const ESTADOS: Record<string, string> = {
  registrada: 'Registrada',
  pendiente_firma: 'Pendiente de firma',
  firmada: 'Firmada',
}

function useCurso() {
  const actual = useMemo(() => cursoEscolarActual(), [])
  const opciones = useMemo(() => cursosDisponibles(actual), [actual])
  const [curso, setCurso] = useState(actual)
  const selector = (
    <Field label="Curso escolar">
      <Select value={curso} onChange={(e) => setCurso(e.target.value)} aria-label="Curso escolar">
        {opciones.map((c) => (
          <option key={c} value={c}>
            {c}
          </option>
        ))}
      </Select>
    </Field>
  )
  return { curso, selector }
}

function Barras({ titulo, filas }: { titulo: string; filas: { label: string; valor: number }[] }) {
  const max = Math.max(1, ...filas.map((f) => f.valor))
  return (
    <div className="stack-sm">
      <h3 className="barras-titulo">{titulo}</h3>
      {filas.length === 0 ? (
        <p className="subtle">Sin datos.</p>
      ) : (
        <ul className="barras" aria-label={titulo}>
          {filas.map((f) => (
            <li key={f.label} className="barra-fila">
              <span className="barra-label">{f.label}</span>
              <span className="barra-pista" title={`${f.label}: ${f.valor}`}>
                <span className="barra" style={{ width: `${(f.valor / max) * 100}%` }} />
              </span>
              <span className="barra-valor num">{f.valor}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

const porClave = (filas: TotalPorClave[], nombres: Record<string, string>) =>
  filas.map((f) => ({ label: nombres[f.clave] ?? f.clave, valor: f.total }))
const porMes = (filas: TotalPorMes[]) => filas.map((f) => ({ label: f.mes, valor: f.total }))

function Cifra({ label, valor, nota }: { label: string; valor: number | string; nota: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd className="num">{valor}</dd>
      <p className="subtle">{nota}</p>
    </div>
  )
}

/** KPI 4: ausencias del profesorado por curso escolar (solo agregados, F3-06 RF-8). */
export function AusenciasPanel({ recarga }: { recarga: number }) {
  const { curso, selector } = useCurso()
  const datos = useApi(() => getDashboardAusencias(curso), [curso, recarga])
  const d = datos.data
  return (
    <Panel
      title="Ausencias del profesorado"
      description={d ? `Curso ${d.curso_escolar} (solo cifras agregadas).` : 'Ausencias registradas y guardias que generan'}
      actions={selector}
    >
      {datos.loading ? (
        <Skeleton lines={4} />
      ) : datos.error ? (
        <ErrorState message={datos.error} onRetry={() => void datos.reload()} />
      ) : !d || (d.total === 0 && d.anuladas === 0 && d.guardias.generadas === 0) ? (
        <p className="subtle">Sin ausencias registradas en este curso.</p>
      ) : (
        <div className="stack">
          <dl className="cifras">
            <Cifra label="Ausencias" valor={d.total} nota={`${d.anuladas} anuladas aparte`} />
            <Cifra label="Docentes distintos" valor={d.docentes_distintos} nota="Con alguna ausencia" />
            <Cifra label="Guardias generadas" valor={d.guardias.generadas} nota="En el curso" />
            <Cifra
              label="Guardias cubiertas"
              valor={`${d.guardias.porcentaje_cubiertas} %`}
              nota={`${d.guardias.cubiertas} de ${d.guardias.generadas}`}
            />
          </dl>
          <div className="grid-2">
            <Barras titulo="Por tipo" filas={porClave(d.por_tipo, TIPOS)} />
            <Barras titulo="Por mes" filas={porMes(d.por_mes)} />
          </div>
        </div>
      )}
    </Panel>
  )
}

/** KPI 9: comisiones de servicio gestionadas por curso escolar (solo agregados, F3-06 RF-8). */
export function ComisionesPanel({ recarga }: { recarga: number }) {
  const { curso, selector } = useCurso()
  const datos = useApi(() => getDashboardComisiones(curso), [curso, recarga])
  const d = datos.data
  return (
    <Panel
      title="Comisiones de servicio"
      description={d ? `Curso ${d.curso_escolar} (solo cifras agregadas).` : 'Comisiones gestionadas y su estado'}
      actions={selector}
    >
      {datos.loading ? (
        <Skeleton lines={4} />
      ) : datos.error ? (
        <ErrorState message={datos.error} onRetry={() => void datos.reload()} />
      ) : !d || (d.total === 0 && d.anuladas === 0) ? (
        <p className="subtle">Sin comisiones en este curso.</p>
      ) : (
        <div className="stack">
          <dl className="cifras">
            <Cifra label="Comisiones" valor={d.total} nota={`${d.anuladas} anuladas aparte`} />
            <Cifra label="Docentes distintos" valor={d.docentes_distintos} nota="Con alguna comisión" />
          </dl>
          <div className="grid-2">
            <Barras titulo="Por estado" filas={porClave(d.por_estado, ESTADOS)} />
            <Barras titulo="Por mes" filas={porMes(d.por_mes)} />
          </div>
        </div>
      )}
    </Panel>
  )
}
