import { CalendarClock, CalendarX } from 'lucide-react'
import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useUser } from '../../auth/auth-context'
import { PageHeader } from '../../components/layout/PageHeader'
import { Button } from '../../components/ui/Button'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { EmptyState, ErrorState, Skeleton } from '../../components/ui/Feedback'
import { Panel } from '../../components/ui/Panel'
import { useToast } from '../../components/ui/toast-context'
import { useApi } from '../../hooks/useApi'
import { formatFechaLarga, isoLocal, plural } from '../../lib/format'
import {
  agruparPorFranja,
  esMia,
  fechaLectiva,
  moverDiaLectivo,
  resumenAsignacion,
} from '../../lib/guardias'
import { puede } from '../../lib/permissions'
import { ApiError, errorMessage } from '../../services/api'
import { asignarGuardias, listFranjas, listGuardias, patchGuardia } from '../../services/modulos'
import type { Guardia } from '../../services/types'
import { CubrirGuardiaModal } from './CubrirGuardiaModal'
import { GuardiaItem } from './GuardiaItem'

const DIA = 'dia'

export function GuardiasPage() {
  const user = useUser()
  const toast = useToast()
  const [fecha, setFecha] = useState(() => fechaLectiva(new Date()))
  const iso = isoLocal(fecha)
  const gestiona = puede(user.roles, 'guardias.asignar')

  const guardias = useApi(() => listGuardias(iso), [iso])
  const franjas = useApi(listFranjas)

  // Mutación en vuelo: 'dia' (asignar el día) o el id de la guardia (marcar cubierta).
  const [enCurso, setEnCurso] = useState<string | null>(null)
  const [cubrir, setCubrir] = useState<Guardia | null>(null)
  const [marcar, setMarcar] = useState<Guardia | null>(null)

  // Día mostrado ahora: una respuesta que llega tras cambiar de día no debe pisar la lista.
  const isoActual = useRef(iso)
  useLayoutEffect(() => {
    isoActual.current = iso
  })

  // Los recreos no generan guardias de ausencia: no se muestran en el cuadrante.
  const lectivas = useMemo(() => (franjas.data ?? []).filter((f) => f.tipo !== 'recreo'), [franjas.data])
  const grupos = useMemo(() => agruparPorFranja(guardias.data ?? [], lectivas), [guardias.data, lectivas])

  const cambiarFecha = (valor: string) => {
    const [y, m, d] = valor.split('-').map(Number)
    if (!y || !m || !d) return
    setFecha(fechaLectiva(new Date(y, m - 1, d)))
  }
  const recargar = () => {
    void guardias.reload()
    void franjas.reload()
  }

  /** Error de una acción de jefatura: avisa, recarga si el servidor tiene otra versión y nunca da la acción por hecha. */
  const fallo = (err: unknown, { guardia }: { guardia: boolean }) => {
    if (guardia && err instanceof ApiError && err.status === 409) {
      toast.error('Esta guardia ya estaba cubierta')
      void guardias.reload()
    } else if (err instanceof ApiError && err.status === 422) {
      toast.error(errorMessage(err))
      void guardias.reload()
    } else {
      toast.error(errorMessage(err))
    }
  }

  const reemplazar = (g: Guardia) => {
    if (isoActual.current !== iso) return
    guardias.setData((prev) => (prev ?? []).map((x) => (x.id === g.id ? g : x)))
  }

  const asignarDia = async () => {
    if (enCurso) return
    setEnCurso(DIA)
    try {
      const resultado = await asignarGuardias(iso)
      if (isoActual.current === iso) guardias.setData(resultado)
      const { asignadas, sinCubrir } = resumenAsignacion(resultado)
      toast.ok(`${asignadas} asignadas, ${sinCubrir} sin cubrir`)
    } catch (err) {
      fallo(err, { guardia: false })
    } finally {
      setEnCurso(null)
    }
  }

  const marcarCubierta = async () => {
    if (!marcar || enCurso) return
    const objetivo = marcar
    setEnCurso(objetivo.id)
    try {
      const actualizada = await patchGuardia(objetivo.id, { estado: 'cubierta' })
      reemplazar(actualizada)
      toast.ok('Guardia marcada como cubierta')
    } catch (err) {
      fallo(err, { guardia: true })
      // Con 409/422 la guardia ya cambió en el servidor: se cierra el aviso (se recarga la lista).
      if (err instanceof ApiError && (err.status === 409 || err.status === 422)) setMarcar(null)
      throw err
    } finally {
      setEnCurso(null)
    }
  }

  const loading = guardias.loading || (franjas.loading && !franjas.data)
  const error = guardias.error ?? franjas.error
  const ocupado = enCurso !== null

  const acciones = (gu: Guardia) => {
    if (!gestiona || gu.estado === 'cubierta') return undefined
    return (
      <>
        <Button size="sm" onClick={() => setCubrir(gu)} disabled={ocupado}>
          Cambiar quién la cubre
        </Button>
        {gu.estado === 'asignada' && (
          <Button size="sm" onClick={() => setMarcar(gu)} disabled={ocupado} loading={enCurso === gu.id}>
            Marcar como cubierta
          </Button>
        )}
      </>
    )
  }

  return (
    <>
      <PageHeader
        title="Guardias"
        description={formatFechaLarga(fecha)}
        actions={
          <>
            <Button size="sm" onClick={() => setFecha((f) => moverDiaLectivo(f, -1))}>
              Día anterior
            </Button>
            <Button size="sm" onClick={() => setFecha(fechaLectiva(new Date()))}>
              Hoy
            </Button>
            <Button size="sm" onClick={() => setFecha((f) => moverDiaLectivo(f, 1))}>
              Día siguiente
            </Button>
            <label className="guardias-fecha">
              <span className="sr-only">Elegir fecha</span>
              <input type="date" className="input" value={iso} onChange={(e) => cambiarFecha(e.target.value)} />
            </label>
            {gestiona && !error && (
              <Button
                size="sm"
                variant="primary"
                onClick={() => void asignarDia()}
                loading={enCurso === DIA}
                disabled={ocupado || guardias.loading || franjas.loading}
              >
                Asignar guardias del día
              </Button>
            )}
          </>
        }
      />
      {!loading && !error && (
        <p className="sr-only" role="status">
          {plural((guardias.data ?? []).length, 'guardia')} el {formatFechaLarga(fecha)}
        </p>
      )}
      <div>
        {loading ? (
          <Panel>
            <Skeleton lines={5} />
          </Panel>
        ) : error ? (
          <ErrorState message={error} onRetry={recargar} />
        ) : grupos.length === 0 ? (
          lectivas.length === 0 ? (
            <EmptyState icon={CalendarX} title="El centro aún no tiene franjas configuradas">
              Cuando jefatura configure las franjas horarias, aquí aparecerá el cuadrante.
            </EmptyState>
          ) : (
            <EmptyState icon={CalendarClock} title="No hay guardias para este día">
              Prueba con otro día lectivo.
            </EmptyState>
          )
        ) : (
          <div className="guardias-grupos">
            {grupos.map((g) => (
              <Panel
                key={g.franjaId}
                title={
                  g.franja ? `Franja ${g.franjaId} · ${g.franja.inicio}–${g.franja.fin}` : `Franja ${g.franjaId}`
                }
              >
                <ul className="guardias-lista">
                  {g.guardias.map((gu) => (
                    <GuardiaItem key={gu.id} guardia={gu} esMia={esMia(gu, user.id)} acciones={acciones(gu)} />
                  ))}
                </ul>
              </Panel>
            ))}
          </div>
        )}
      </div>

      {gestiona && (
        <>
          <CubrirGuardiaModal
            guardia={cubrir}
            onClose={() => setCubrir(null)}
            onCambiada={(g) => {
              reemplazar(g)
              setCubrir(null)
              toast.ok('Guardia reasignada')
            }}
            onError={(err) => fallo(err, { guardia: true })}
          />
          <ConfirmDialog
            open={marcar !== null}
            onClose={() => setMarcar(null)}
            title="Marcar guardia como cubierta"
            confirmLabel="Marcar como cubierta"
            onConfirm={marcarCubierta}
          >
            Se sumará una guardia realizada {marcar?.cubre_nombre ? `a ${marcar.cubre_nombre}` : 'al docente que la cubre'}{' '}
            en este hueco. No se puede deshacer.
          </ConfirmDialog>
        </>
      )}
    </>
  )
}
