import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Tabs } from '../../components/ui/Tabs'
import { claveCelda, celdaEfectiva, esRecreo, type BloqueEdit, type Cambios } from '../../lib/horarioEditor'
import { claveDia, DIAS_SEMANA } from '../../lib/labels'
import type { Franja } from '../../services/types'

type Props = {
  /** Franjas ya ordenadas por inicio. */
  franjas: Franja[]
  base: Map<string, BloqueEdit>
  cambios: Cambios
  movil: boolean
  onEditar: (dia: string, franja: Franja) => void
}

function Resumen({ e }: { e: BloqueEdit | null }) {
  if (!e) {
    return (
      <span className="rejilla-vacia" aria-label="Vacía">
        <Plus size={14} aria-hidden />
      </span>
    )
  }
  const detalle = [e.grupo, e.aula].filter(Boolean).join(', ')
  const titulo =
    e.tipo === 'guardia'
      ? e.destino === 'convivencia'
        ? 'Guardia · Aula de convivencia'
        : 'Guardia'
      : e.tipo === 'reduccion'
        ? `Reducción${e.asignatura ? `: ${e.asignatura}` : ''}`
        : e.asignatura || 'Clase'
  return (
    <>
      <span className="dia-title">{titulo}</span>
      {detalle && <span className="dia-meta">{detalle}</span>}
    </>
  )
}

/** Rejilla de edición: escritorio = días × franjas; móvil = pestañas por día con la lista de franjas. */
export function RejillaHorario({ franjas, base, cambios, movil, onEditar }: Props) {
  const [dia, setDia] = useState<string>(claveDia() ?? 'lunes')

  const celda = (d: string, f: Franja) => {
    const clave = claveCelda(d, f.id)
    const e = celdaEfectiva(base, cambios, clave)
    const modificada = clave in cambios
    return (
      <button
        type="button"
        className={[
          'rejilla-celda',
          e ? `dia-${e.tipo}` : 'is-vacia',
          modificada && 'is-modificada',
        ]
          .filter(Boolean)
          .join(' ')}
        onClick={() => onEditar(d, f)}
        aria-label={`${DIAS_SEMANA.find((x) => x.key === d)?.label}, franja ${f.id}, ${f.inicio} a ${f.fin}${modificada ? ' (sin guardar)' : ''}`}
      >
        <Resumen e={e} />
      </button>
    )
  }

  const etiquetaFranja = (f: Franja) => (
    <span className="rejilla-franja">
      <span className="num">
        {f.inicio}–{f.fin}
      </span>
      <span className="subtle">{esRecreo(f) ? `Recreo ${f.id}` : `Franja ${f.id}`}</span>
    </span>
  )

  if (movil) {
    return (
      <div className="stack">
        <Tabs
          label="Día de la semana"
          value={dia}
          onChange={setDia}
          className="tabs-fill"
          items={DIAS_SEMANA.map((d) => ({ value: d.key, label: d.corto }))}
        />
        <ul className="rejilla-lista">
          {franjas.map((f) => (
            <li key={f.id} className={esRecreo(f) ? 'is-recreo' : undefined}>
              {etiquetaFranja(f)}
              {celda(dia, f)}
            </li>
          ))}
        </ul>
      </div>
    )
  }

  return (
    <div className="panel panel-flush rejilla-wrap">
      <table className="rejilla">
        <caption className="sr-only">Horario semanal editable: pulsa una celda para modificarla</caption>
        <thead>
          <tr>
            <th scope="col">Franja</th>
            {DIAS_SEMANA.map((d) => (
              <th key={d.key} scope="col">
                {d.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {franjas.map((f) => (
            <tr key={f.id} className={esRecreo(f) ? 'is-recreo' : undefined}>
              <th scope="row">{etiquetaFranja(f)}</th>
              {DIAS_SEMANA.map((d) => (
                <td key={d.key}>{celda(d.key, f)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
