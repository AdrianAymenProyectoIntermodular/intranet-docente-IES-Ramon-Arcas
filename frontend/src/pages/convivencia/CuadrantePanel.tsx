import { CalendarX, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { EmptyState, ErrorState, Notice, Skeleton } from '../../components/ui/Feedback'
import { Panel } from '../../components/ui/Panel'
import { useApi } from '../../hooks/useApi'
import { formatFechaLarga, isoLocal, parseApiDate } from '../../lib/format'
import { getCuadranteConvivencia } from '../../services/convivencia'
import type { AlumnoAula, FranjaConvivencia } from '../../services/types'
import { etiquetaFranja } from './utils'

function Asistencia({ valor }: { valor: AlumnoAula['asistio'] }) {
  if (valor === true) return <Badge tone="ok">Asistió</Badge>
  if (valor === false) return <Badge tone="error">No asistió</Badge>
  return <Badge>Sin marcar</Badge>
}

function Responsable({ f }: { f: FranjaConvivencia }) {
  if (!f.responsable_id) {
    return (
      <Notice tone="aviso" icon={TriangleAlert}>
        <strong>Sin docente</strong>
        {f.titular_ausente ? ': el titular está ausente y no hay sustituto.' : ': no hay titular ni sustituto.'}
      </Notice>
    )
  }
  return (
    <p className="row">
      <strong>{f.responsable_nombre ?? 'Docente'}</strong>
      <Badge tone={f.via === 'sustituto' ? 'info' : 'neutro'}>{f.via === 'sustituto' ? 'Sustituto' : 'Titular'}</Badge>
      {f.titular_ausente && <Badge tone="aviso">Titular ausente</Badge>}
    </p>
  )
}

/** Cuadrante de un día: por franja lectiva, quién atiende el aula y los alumnos derivados. */
export function CuadrantePanel() {
  const [fecha, setFecha] = useState(() => isoLocal())
  const cuadrante = useApi(() => getCuadranteConvivencia(fecha), [fecha])
  const fechaDate = parseApiDate(fecha)

  return (
    <Panel
      title={fechaDate ? formatFechaLarga(fechaDate) : 'Cuadrante'}
      actions={
        <>
          <Button size="sm" onClick={() => setFecha(isoLocal())}>
            Hoy
          </Button>
          <label className="guardias-fecha">
            <span className="sr-only">Elegir fecha</span>
            <input
              type="date"
              className="input"
              value={fecha}
              onChange={(e) => e.target.value && setFecha(e.target.value)}
            />
          </label>
        </>
      }
    >
      {cuadrante.loading ? (
        <Skeleton lines={5} />
      ) : cuadrante.error ? (
        <ErrorState message={cuadrante.error} onRetry={() => void cuadrante.reload()} />
      ) : (cuadrante.data ?? []).length === 0 ? (
        <EmptyState icon={CalendarX} title="No hay franjas lectivas para este día" compact>
          Comprueba la configuración de franjas o elige otro día.
        </EmptyState>
      ) : (
        <div className="conv-cuadrante">
          {(cuadrante.data ?? []).map((f) => (
            <section
              key={f.franja.id}
              className={['conv-franja', !f.responsable_id && 'is-sin-docente'].filter(Boolean).join(' ')}
            >
              <h3 className="conv-franja-titulo">{etiquetaFranja(f.franja)}</h3>
              <Responsable f={f} />
              {f.alumnos.length === 0 ? (
                <p className="subtle">No hay alumnos derivados en esta franja</p>
              ) : (
                <ul className="conv-alumnos">
                  {f.alumnos.map((a) => (
                    <li key={a.derivacion_id}>
                      <div className="row-between">
                        <span>
                          <strong>{a.alumno_nombre}</strong> <span className="subtle">{a.grupo}</span>
                        </span>
                        <Asistencia valor={a.asistio} />
                      </div>
                      <p className="muted conv-trabajo">{a.trabajo}</p>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ))}
        </div>
      )}
    </Panel>
  )
}
