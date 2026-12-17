import { UserRoundCheck } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Button } from '../../components/ui/Button'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { Field, Input, Select } from '../../components/ui/Field'
import { EmptyState, ErrorState, Notice, Skeleton } from '../../components/ui/Feedback'
import { Panel } from '../../components/ui/Panel'
import { useToast } from '../../components/ui/toast-context'
import { useApi } from '../../hooks/useApi'
import { isoLocal } from '../../lib/format'
import { ApiError, errorMessage } from '../../services/api'
import { deleteSustitucion, listSustituciones, putSustitucion } from '../../services/convivencia'
import { listFranjas } from '../../services/modulos'
import type { Franja, Sustitucion } from '../../services/types'
import { listUsuariosActivos } from '../../services/usuarios'
import { etiquetaFranja, soloLectivas } from './utils'

/** Sustituto del aula de convivencia por (fecha, franja). Nombrar de nuevo sobre una franja lo cambia. */
export function SustitucionesPanel() {
  const toast = useToast()
  const [fecha, setFecha] = useState(() => isoLocal())
  const [franja, setFranja] = useState('')
  const [usuarioId, setUsuarioId] = useState('')
  const [guardando, setGuardando] = useState(false)
  const [errorForm, setErrorForm] = useState<string | null>(null)
  const [quitar, setQuitar] = useState<Sustitucion | null>(null)

  const sustituciones = useApi(() => listSustituciones(fecha), [fecha])
  const franjas = useApi(listFranjas)
  const usuarios = useApi(listUsuariosActivos)

  const lectivas: Franja[] = soloLectivas(franjas.data ?? [])
  const franjaPorId = new Map(lectivas.map((f) => [f.id, f]))

  const nombrar = async (e: FormEvent) => {
    e.preventDefault()
    if (!franja || !usuarioId || guardando) return
    setGuardando(true)
    setErrorForm(null)
    try {
      await putSustitucion(fecha, franja, usuarioId)
      toast.ok('Sustituto nombrado')
      setFranja('')
      setUsuarioId('')
      await sustituciones.reload()
    } catch (err) {
      setErrorForm(errorMessage(err))
    } finally {
      setGuardando(false)
    }
  }

  const confirmarQuitar = async () => {
    if (!quitar) return
    try {
      await deleteSustitucion(quitar.fecha, quitar.franja)
      toast.ok('Sustitución quitada')
      await sustituciones.reload()
    } catch (err) {
      toast.error(errorMessage(err))
      if (err instanceof ApiError && err.status === 404) {
        // 404: ya no existía; se recarga y se cierra el diálogo.
        await sustituciones.reload()
        return
      }
      throw err
    }
  }

  const cargaFormulario = (franjas.loading && !franjas.data) || (usuarios.loading && !usuarios.data)
  const errorCarga = franjas.error ?? usuarios.error

  return (
    <div className="stack">
      <Panel
        title="Nombrar sustituto"
        description="Con sustituto, el titular de la guardia de convivencia pierde el acceso en esa franja."
      >
        {cargaFormulario ? (
          <Skeleton lines={2} />
        ) : errorCarga ? (
          <ErrorState
            message={errorCarga}
            onRetry={() => {
              void franjas.reload()
              void usuarios.reload()
            }}
          />
        ) : (
          <form className="stack" onSubmit={(e) => void nombrar(e)}>
            <div className="conv-form-grid">
              <Field label="Fecha" required>
                <Input type="date" value={fecha} min={isoLocal()} onChange={(e) => e.target.value && setFecha(e.target.value)} />
              </Field>
              <Field label="Franja" required>
                <Select value={franja} onChange={(e) => setFranja(e.target.value)}>
                  <option value="">Selecciona una franja</option>
                  {lectivas.map((f) => (
                    <option key={f.id} value={f.id}>
                      {etiquetaFranja(f)}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Docente" required>
                <Select value={usuarioId} onChange={(e) => setUsuarioId(e.target.value)}>
                  <option value="">Selecciona un docente</option>
                  {(usuarios.data ?? []).map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
            {errorForm && (
              <p className="field-error" role="alert">
                {errorForm}
              </p>
            )}
            <div>
              <Button type="submit" variant="primary" loading={guardando} disabled={!franja || !usuarioId}>
                Nombrar sustituto
              </Button>
            </div>
          </form>
        )}
      </Panel>

      <Panel title="Sustituciones del día">
        {sustituciones.loading ? (
          <Skeleton lines={3} />
        ) : sustituciones.error ? (
          <ErrorState message={sustituciones.error} onRetry={() => void sustituciones.reload()} />
        ) : (sustituciones.data ?? []).length === 0 ? (
          <EmptyState icon={UserRoundCheck} title="No hay sustituciones para este día" compact />
        ) : (
          <ul className="conv-lista">
            {(sustituciones.data ?? []).map((s) => {
              const f = franjaPorId.get(s.franja)
              return (
                <li key={`${s.fecha}-${s.franja}`} className="row-between">
                  <span>
                    <strong>{f ? etiquetaFranja(f) : `Franja ${s.franja}`}</strong>
                    {' · '}
                    {s.usuario_nombre ?? 'Docente'}
                  </span>
                  <Button size="sm" variant="danger" onClick={() => setQuitar(s)}>
                    Quitar
                  </Button>
                </li>
              )
            })}
          </ul>
        )}
        <Notice tone="info">Para nombrar sustituto en una franja ya ocupada, vuelve a nombrar a otro docente.</Notice>
      </Panel>

      <ConfirmDialog
        open={quitar !== null}
        onClose={() => setQuitar(null)}
        title="Quitar sustitución"
        confirmLabel="Quitar"
        tone="danger"
        onConfirm={confirmarQuitar}
      >
        {quitar && (
          <>
            Se quitará a {quitar.usuario_nombre ?? 'el sustituto'} de la franja {quitar.franja} del {quitar.fecha}. El
            titular recuperará el acceso si no está ausente.
          </>
        )}
      </ConfirmDialog>
    </div>
  )
}
