import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { ErrorState, Skeleton } from '../../components/ui/Feedback'
import { Modal } from '../../components/ui/Modal'
import { useApi } from '../../hooks/useApi'
import { plural } from '../../lib/format'
import { ApiError } from '../../services/api'
import { listDisponiblesGuardia, patchGuardia } from '../../services/modulos'
import type { DocenteDisponible, Guardia } from '../../services/types'

/**
 * Selector del docente que cubre una guardia (jefatura). Carga los disponibles con su
 * contador de guardias realizadas en ese hueco y, al confirmar, cambia quién la cubre.
 * Los errores de la petición los trata el llamador (`onError`); si el servidor responde
 * 422 (el docente ya no está disponible) la lista de disponibles se recarga aquí, y con
 * 409 (guardia ya cubierta) el modal se cierra.
 */
export function CubrirGuardiaModal({
  guardia,
  onClose,
  onCambiada,
  onError,
}: {
  guardia: Guardia | null
  onClose: () => void
  onCambiada: (g: Guardia) => void
  onError?: (err: unknown) => void
}) {
  const id = guardia?.id ?? null
  const disponibles = useApi<DocenteDisponible[]>(
    () => (id ? listDisponiblesGuardia(id) : Promise.resolve([])),
    [id],
  )
  // La selección pertenece a una guardia concreta: al cambiar de guardia se descarta.
  const [seleccion, setSeleccion] = useState<{ guardiaId: string; docenteId: string } | null>(null)
  const [busy, setBusy] = useState(false)

  const lista = disponibles.data ?? []
  const elegido =
    seleccion && seleccion.guardiaId === id && lista.some((d) => d.id === seleccion.docenteId)
      ? seleccion.docenteId
      : null

  const confirmar = async () => {
    if (!guardia || !elegido || busy) return
    setBusy(true)
    try {
      const actualizada = await patchGuardia(guardia.id, { cubre_id: elegido })
      onCambiada(actualizada)
    } catch (err) {
      onError?.(err)
      if (err instanceof ApiError && err.status === 409) onClose()
      else if (err instanceof ApiError && err.status === 422) void disponibles.reload()
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open={guardia !== null}
      onClose={onClose}
      title="Cambiar quién cubre la guardia"
      size="md"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={busy}>
            Cancelar
          </Button>
          <Button variant="primary" onClick={() => void confirmar()} loading={busy} disabled={!elegido || elegido === guardia?.cubre_id}>
            Asignar a este docente
          </Button>
        </>
      }
    >
      {disponibles.loading ? (
        <Skeleton lines={4} />
      ) : disponibles.error ? (
        <ErrorState message={disponibles.error} onRetry={() => void disponibles.reload()} />
      ) : lista.length === 0 ? (
        <p className="muted">No hay más docentes disponibles en esta franja</p>
      ) : (
        <fieldset className="guardia-opciones" disabled={busy}>
          <legend className="sr-only">Docentes disponibles</legend>
          {lista.map((d) => (
            <label key={d.id} className="guardia-opcion">
              <input
                type="radio"
                name="docente-disponible"
                value={d.id}
                checked={elegido === d.id}
                onChange={() => guardia && setSeleccion({ guardiaId: guardia.id, docenteId: d.id })}
              />
              <span>
                {d.name}
                {d.id === guardia?.cubre_id ? ' (la cubre ahora)' : ''} · {plural(d.realizadas, 'guardia')} en este
                hueco
              </span>
            </label>
          ))}
        </fieldset>
      )}
    </Modal>
  )
}
