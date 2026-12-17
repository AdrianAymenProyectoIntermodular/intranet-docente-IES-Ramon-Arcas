import { useMemo, useState } from 'react'
import { ErrorState, Skeleton } from '../../components/ui/Feedback'
import { Field, Select } from '../../components/ui/Field'
import { Panel } from '../../components/ui/Panel'
import { useApi } from '../../hooks/useApi'
import { getDashboardConvivencia } from '../../services/modulos'

function cursoEscolarActual(fecha = new Date()): string {
  const inicio = fecha.getMonth() >= 8 ? fecha.getFullYear() : fecha.getFullYear() - 1
  return `${inicio}/${inicio + 1}`
}

function cursosDisponibles(actual: string): string[] {
  const inicio = Number(actual.split('/')[0])
  return [0, 1, 2].map((offset) => `${inicio - offset}/${inicio - offset + 1}`)
}

/**
 * KPI 8: uso del aula de convivencia por curso escolar (solo agregados, sin nombres ni ids).
 */
export function ConvivenciaPanel({ recarga }: { recarga: number }) {
  const cursoActual = useMemo(() => cursoEscolarActual(), [])
  const opcionesCurso = useMemo(() => cursosDisponibles(cursoActual), [cursoActual])
  const [curso, setCurso] = useState(cursoActual)

  const convivencia = useApi(() => getDashboardConvivencia(curso), [curso, recarga])
  const d = convivencia.data

  const maxGrupo = Math.max(1, ...(d?.por_grupo.map((g) => g.franjas_previstas) ?? []))
  const maxMes = Math.max(1, ...(d?.por_mes.map((m) => m.franjas_previstas) ?? []))
  const totalAsistencias = Math.max(
    1,
    d ? d.asistencias.asistio + d.asistencias.no_asistio + d.asistencias.sin_marcar : 1,
  )

  return (
    <Panel
      title="Uso del aula de convivencia"
      description={
        d
          ? `Curso ${d.curso_escolar}: ${d.derivaciones} derivaciones y ${d.franjas_previstas} franjas previstas (solo cifras agregadas).`
          : 'Derivaciones, asistencia y cobertura docente del aula de convivencia'
      }
      actions={
        <Field label="Curso escolar">
          <Select value={curso} onChange={(e) => setCurso(e.target.value)} aria-label="Curso escolar">
            {opcionesCurso.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
        </Field>
      }
    >
      <div className="stack">
        {convivencia.loading ? (
          <Skeleton lines={5} />
        ) : convivencia.error ? (
          <ErrorState message={convivencia.error} onRetry={() => void convivencia.reload()} />
        ) : !d || (d.derivaciones === 0 && d.franjas_previstas === 0) ? (
          <p className="subtle">No hay derivaciones al aula de convivencia en este curso escolar.</p>
        ) : (
          <>
            <dl className="cifras">
              <div>
                <dt>Derivaciones</dt>
                <dd className="num">{d.derivaciones}</dd>
                <p className="subtle">Activas iniciadas en el curso</p>
              </div>
              <div>
                <dt>Alumnos distintos</dt>
                <dd className="num">{d.alumnos_distintos}</dd>
                <p className="subtle">Sin identificar alumnado</p>
              </div>
              <div>
                <dt>Franjas previstas</dt>
                <dd className="num">{d.franjas_previstas}</dd>
                <p className="subtle">Días lectivos L–V</p>
              </div>
              <div>
                <dt>Franjas sin docente</dt>
                <dd className={`num${d.franjas_sin_docente > 0 ? ' text-error' : ''}`}>{d.franjas_sin_docente}</dd>
                <p className="subtle">Ya terminadas sin responsable</p>
              </div>
            </dl>

            <div className="stack-sm">
              <h3 className="barras-titulo">Asistencia en franjas previstas</h3>
              <ul className="barras" aria-label="Asistencia en el aula de convivencia">
                {[
                  { label: 'Asistió', valor: d.asistencias.asistio },
                  { label: 'No asistió', valor: d.asistencias.no_asistio },
                  { label: 'Sin marcar (ya terminadas)', valor: d.asistencias.sin_marcar },
                ].map((fila) => (
                  <li key={fila.label} className="barra-fila">
                    <span className="barra-label">{fila.label}</span>
                    <span className="barra-pista" title={`${fila.label}: ${fila.valor}`}>
                      <span className="barra" style={{ width: `${(fila.valor / totalAsistencias) * 100}%` }} />
                    </span>
                    <span className="barra-valor num">{fila.valor}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="grid-2">
              <div className="stack-sm">
                <h3 className="barras-titulo">Por grupo</h3>
                <ul className="barras" aria-label="Franjas previstas por grupo">
                  {d.por_grupo.map((g) => (
                    <li key={g.grupo} className="barra-fila">
                      <span className="barra-label">{g.grupo}</span>
                      <span
                        className="barra-pista"
                        title={`${g.grupo}: ${g.franjas_previstas} franjas, ${g.derivaciones} derivaciones`}
                      >
                        <span className="barra" style={{ width: `${(g.franjas_previstas / maxGrupo) * 100}%` }} />
                      </span>
                      <span className="barra-valor num">
                        {g.franjas_previstas}
                        <span className="subtle"> ({g.derivaciones} deriv.)</span>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="stack-sm">
                <h3 className="barras-titulo">Por mes</h3>
                <ul className="barras" aria-label="Franjas previstas por mes">
                  {d.por_mes.map((m) => (
                    <li key={m.mes} className="barra-fila">
                      <span className="barra-label num">{m.mes}</span>
                      <span
                        className="barra-pista"
                        title={`${m.mes}: ${m.franjas_previstas} franjas, ${m.derivaciones} derivaciones`}
                      >
                        <span className="barra" style={{ width: `${(m.franjas_previstas / maxMes) * 100}%` }} />
                      </span>
                      <span className="barra-valor num">
                        {m.franjas_previstas}
                        <span className="subtle"> ({m.derivaciones} deriv.)</span>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </>
        )}
      </div>
    </Panel>
  )
}
