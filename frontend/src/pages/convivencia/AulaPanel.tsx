import { CalendarX, DoorOpen } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { EmptyState, ErrorState, Notice, Skeleton } from '../../components/ui/Feedback'
import { Panel } from '../../components/ui/Panel'
import { useToast } from '../../components/ui/toast-context'
import {
  getAulaConvivencia,
  listMisFranjasConvivencia,
  putAsistenciaConvivencia,
} from '../../services/convivencia'
import { ApiError, errorMessage } from '../../services/api'
import type { AlumnoAula, AulaActual, MiFranjaConvivencia } from '../../services/types'

type Estado =
  | { tipo: 'cargando' }
  | { tipo: 'aula'; aula: AulaActual }
  | { tipo: 'sin-acceso'; franjas: MiFranjaConvivencia[] | null; aviso?: string }
  | { tipo: 'error'; mensaje: string }

function Asistencia({ valor }: { valor: AlumnoAula['asistio'] }) {
  if (valor === true) return <Badge tone="ok">Asistió</Badge>
  if (valor === false) return <Badge tone="error">No asistió</Badge>
  return <Badge>Sin marcar</Badge>
}

/** Vista del docente responsable del aula de convivencia ahora mismo (el servidor decide el acceso). */
export function AulaPanel() {
  const toast = useToast()
  const [estado, setEstado] = useState<Estado>({ tipo: 'cargando' })
  const [guardando, setGuardando] = useState<ReadonlySet<string>>(new Set())
  const peticion = useRef(0)

  const leerSinAcceso = useCallback(async (): Promise<MiFranjaConvivencia[] | null> => {
    try {
      return await listMisFranjasConvivencia()
    } catch {
      return null
    }
  }, [])

  const cargar = useCallback(async (mostrarCarga = true) => {
    const id = ++peticion.current
    if (mostrarCarga) setEstado({ tipo: 'cargando' })
    try {
      const aula = await getAulaConvivencia()
      if (id === peticion.current) setEstado({ tipo: 'aula', aula })
    } catch (err) {
      if (id !== peticion.current) return
      if (err instanceof ApiError && err.status === 403) {
        const franjas = await leerSinAcceso()
        if (id === peticion.current) setEstado({ tipo: 'sin-acceso', franjas })
      } else {
        setEstado({ tipo: 'error', mensaje: errorMessage(err) })
      }
    }
  }, [leerSinAcceso])

  useEffect(() => {
    const id = ++peticion.current
    void getAulaConvivencia()
      .then((aula) => {
        if (id === peticion.current) setEstado({ tipo: 'aula', aula })
      })
      .catch(async (err: unknown) => {
        if (id !== peticion.current) return
        if (err instanceof ApiError && err.status === 403) {
          const franjas = await leerSinAcceso()
          if (id === peticion.current) setEstado({ tipo: 'sin-acceso', franjas })
        } else {
          setEstado({ tipo: 'error', mensaje: errorMessage(err) })
        }
      })
  }, [leerSinAcceso])

  async function marcar(derivacionId: string, asistio: boolean) {
    setGuardando((prev) => new Set(prev).add(derivacionId))
    try {
      const actualizado = await putAsistenciaConvivencia(derivacionId, asistio)
      setEstado((prev) =>
        prev.tipo === 'aula'
          ? {
              tipo: 'aula',
              aula: {
                ...prev.aula,
                alumnos: prev.aula.alumnos.map((a) =>
                  a.derivacion_id === derivacionId ? actualizado : a,
                ),
              },
            }
          : prev,
      )
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        const id = ++peticion.current
        const franjas = await leerSinAcceso()
        if (id === peticion.current) setEstado({ tipo: 'sin-acceso', franjas, aviso: 'Tu franja ha terminado' })
      } else if (err instanceof ApiError && err.status === 404) {
        toast.error(err.message)
        await cargar()
      } else {
        toast.error(errorMessage(err))
      }
    } finally {
      setGuardando((prev) => {
        const siguiente = new Set(prev)
        siguiente.delete(derivacionId)
        return siguiente
      })
    }
  }

  if (estado.tipo === 'cargando') {
    return (
      <Panel title="Aula de convivencia">
        <Skeleton lines={4} />
      </Panel>
    )
  }

  if (estado.tipo === 'error') {
    return (
      <Panel title="Aula de convivencia">
        <ErrorState message={estado.mensaje} onRetry={() => void cargar()} />
      </Panel>
    )
  }

  if (estado.tipo === 'sin-acceso') {
    const { franjas, aviso } = estado
    return (
      <Panel title="Aula de convivencia">
        <div className="stack">
          {aviso && (
            <Notice tone="aviso">
              <strong>{aviso}</strong>
            </Notice>
          )}
          <EmptyState icon={DoorOpen} title="No tienes guardia en el aula de convivencia en este momento">
            {franjas === null ? null : franjas.length === 0 ? (
              <p>No tienes más franjas de convivencia hoy</p>
            ) : (
              <p>
                Tus próximas franjas hoy:{' '}
                {franjas.map((f) => `${f.franja.inicio}–${f.franja.fin}`).join(', ')}
              </p>
            )}
          </EmptyState>
          <div>
            <Button size="sm" onClick={() => void cargar()}>
              Comprobar de nuevo
            </Button>
          </div>
        </div>
      </Panel>
    )
  }

  const { aula } = estado
  return (
    <Panel
      title={`Aula de convivencia · ${aula.franja.inicio}–${aula.franja.fin}`}
      actions={<Badge tone={aula.via === 'sustituto' ? 'info' : 'neutro'}>{aula.via === 'sustituto' ? 'Sustituto' : 'Titular'}</Badge>}
    >
      <div className="stack">
        <p className="muted">Termina a las {aula.franja.fin}</p>
        {aula.alumnos.length === 0 ? (
          <EmptyState icon={CalendarX} title="No hay alumnos derivados en esta franja" compact />
        ) : (
          <ul className="conv-alumnos">
            {aula.alumnos.map((a) => {
              const ocupado = guardando.has(a.derivacion_id)
              return (
                <li key={a.derivacion_id}>
                  <div className="row-between">
                    <span>
                      <strong>{a.alumno_nombre}</strong> <span className="subtle">{a.grupo}</span>
                    </span>
                    <Asistencia valor={a.asistio} />
                  </div>
                  <p className="muted conv-trabajo">{a.trabajo}</p>
                  <div className="row">
                    <Button
                      size="sm"
                      variant={a.asistio === true ? 'primary' : 'secondary'}
                      disabled={ocupado}
                      aria-pressed={a.asistio === true}
                      onClick={() => void marcar(a.derivacion_id, true)}
                    >
                      Asistió
                    </Button>
                    <Button
                      size="sm"
                      variant={a.asistio === false ? 'danger' : 'secondary'}
                      disabled={ocupado}
                      aria-pressed={a.asistio === false}
                      onClick={() => void marcar(a.derivacion_id, false)}
                    >
                      No asistió
                    </Button>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </Panel>
  )
}
