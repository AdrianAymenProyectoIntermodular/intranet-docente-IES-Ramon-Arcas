import { useMemo } from 'react'
import { Notice } from '../../components/ui/Feedback'
import { Checkbox, Field, Input } from '../../components/ui/Field'
import type { ValorFechas } from '../../lib/expedientes'
import type { Franja } from '../../services/types'

/** Rango de días completos o unas franjas de un solo día (ausencias y comisiones, F3-05 RF-1/RF-10). */
export function CamposFechas({
  valor,
  onChange,
  franjas,
  cargando,
  errores,
}: {
  valor: ValorFechas
  onChange: (v: ValorFechas) => void
  franjas: Franja[] | null
  cargando: boolean
  errores: { fechas?: string; franjas?: string }
}) {
  const lectivas = useMemo(() => (franjas ?? []).filter((f) => f.tipo !== 'recreo'), [franjas])
  const set = (cambios: Partial<ValorFechas>) => onChange({ ...valor, ...cambios })
  const alternar = (id: string) =>
    set({ franjas: valor.franjas.includes(id) ? valor.franjas.filter((x) => x !== id) : [...valor.franjas, id] })

  return (
    <>
      <fieldset className="field">
        <legend className="field-label">Duración</legend>
        <div className="segmented" role="radiogroup" aria-label="Duración">
          <label className="segmented-option">
            <input type="radio" name="duracion" checked={!valor.porHoras} onChange={() => set({ porHoras: false })} />
            <span>Uno o varios días completos</span>
          </label>
          <label className="segmented-option">
            <input type="radio" name="duracion" checked={valor.porHoras} onChange={() => set({ porHoras: true })} />
            <span>Unas horas de un día</span>
          </label>
        </div>
      </fieldset>

      <div className="form-row">
        <Field label={valor.porHoras ? 'Día' : 'Desde'} required error={errores.fechas}>
          <Input type="date" value={valor.desde} onChange={(e) => set({ desde: e.target.value })} />
        </Field>
        {!valor.porHoras && (
          <Field label="Hasta" required hint="Como máximo 31 días.">
            <Input type="date" value={valor.hasta} min={valor.desde} onChange={(e) => set({ hasta: e.target.value })} />
          </Field>
        )}
      </div>

      {valor.porHoras && (
        <fieldset className="field">
          <legend className="field-label">
            Franjas<span className="field-required" aria-hidden> *</span>
          </legend>
          {cargando ? (
            <p className="subtle">Cargando franjas…</p>
          ) : lectivas.length === 0 ? (
            <Notice tone="aviso">El centro aún no tiene franjas configuradas: registra el día completo.</Notice>
          ) : (
            <div className="franjas-check">
              {lectivas.map((f) => (
                <Checkbox
                  key={f.id}
                  label={`${f.inicio}–${f.fin}`}
                  checked={valor.franjas.includes(f.id)}
                  onChange={() => alternar(f.id)}
                />
              ))}
            </div>
          )}
          {errores.franjas && (
            <p className="field-error" role="alert">
              {errores.franjas}
            </p>
          )}
        </fieldset>
      )}
    </>
  )
}
