import { CircleAlert, Plus, Save, Trash2, Undo2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button, IconButton } from '../../components/ui/Button'
import { Notice } from '../../components/ui/Feedback'
import { Input, Select } from '../../components/ui/Field'
import { Panel } from '../../components/ui/Panel'
import { useToast } from '../../components/ui/toast-context'
import { franjasOrdenadas, siguienteIdFranja } from '../../lib/horarioEditor'
import { errorMessage } from '../../services/api'
import { putFranjas } from '../../services/modulos'
import type { Franja, FranjaTipo } from '../../services/types'

type Fila = { clave: string; id: string; inicio: string; fin: string; tipo: FranjaTipo; nueva: boolean }

let contador = 0
const aFilas = (franjas: Franja[]): Fila[] =>
  franjasOrdenadas(franjas).map((f) => ({
    clave: `f-${f.id}`,
    id: f.id,
    inicio: f.inicio,
    fin: f.fin,
    tipo: f.tipo ?? 'lectiva',
    nueva: false,
  }))

const mismas = (a: Fila[], b: Fila[]) =>
  a.length === b.length &&
  a.every((f, i) => f.id === b[i].id && f.inicio === b[i].inicio && f.fin === b[i].fin && f.tipo === b[i].tipo)

type Props = {
  franjas: Franja[]
  onGuardadas: (franjas: Franja[]) => void
  onDirty: (sucio: boolean) => void
}

/** Franjas del centro (solo admin): tabla editable con un único «Guardar» (PUT /franjas). */
export function FranjasPanel({ franjas, onGuardadas, onDirty }: Props) {
  const toast = useToast()
  const [filas, setFilas] = useState<Fila[]>(() => aFilas(franjas))
  const [origen, setOrigen] = useState(franjas)
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Si el servidor entrega otras franjas (tras guardar), la tabla vuelve a reflejarlas.
  if (origen !== franjas) {
    setOrigen(franjas)
    setFilas(aFilas(franjas))
  }

  const sucio = !mismas(filas, aFilas(franjas))
  useEffect(() => {
    onDirty(sucio)
  }, [sucio, onDirty])
  useEffect(() => () => onDirty(false), [onDirty])

  const cambiar = (clave: string, parche: Partial<Fila>) =>
    setFilas((fs) => fs.map((f) => (f.clave === clave ? { ...f, ...parche } : f)))

  const anadir = (tipo: FranjaTipo) => {
    const ultima = filas[filas.length - 1]
    setFilas((fs) => [
      ...fs,
      {
        clave: `n-${++contador}`,
        id: siguienteIdFranja(fs, tipo),
        inicio: ultima?.fin ?? '',
        fin: '',
        tipo,
        nueva: true,
      },
    ])
  }

  const guardar = async () => {
    setGuardando(true)
    setError(null)
    try {
      const res = await putFranjas(
        filas.map((f) => ({ id: f.id.trim(), inicio: f.inicio, fin: f.fin, tipo: f.tipo })),
      )
      onGuardadas(res)
      toast.ok('Franjas guardadas')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setGuardando(false)
    }
  }

  return (
    <Panel
      title="Franjas del centro"
      description="Cambiar las horas de una franja actualiza todos los horarios que la usan. No se puede eliminar una franja en uso."
      actions={
        <>
          <Button size="sm" icon={Plus} onClick={() => anadir('lectiva')} disabled={guardando}>
            Franja
          </Button>
          <Button size="sm" icon={Plus} onClick={() => anadir('recreo')} disabled={guardando}>
            Recreo
          </Button>
        </>
      }
    >
      <div className="stack">
        {error && (
          <Notice tone="aviso" icon={CircleAlert}>
            {error}
          </Notice>
        )}
        <div className="table-scroll">
          <table className="franjas-tabla">
            <caption className="sr-only">Franjas horarias del centro</caption>
            <thead>
              <tr>
                <th scope="col">Id</th>
                <th scope="col">Inicio</th>
                <th scope="col">Fin</th>
                <th scope="col">Tipo</th>
                <th scope="col">
                  <span className="sr-only">Acciones</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {filas.map((f) => (
                <tr key={f.clave} className={f.tipo === 'recreo' ? 'is-recreo' : undefined}>
                  <td>
                    <Input
                      aria-label="Id de la franja"
                      value={f.id}
                      maxLength={10}
                      readOnly={!f.nueva}
                      onChange={(e) => cambiar(f.clave, { id: e.target.value })}
                    />
                  </td>
                  <td>
                    <Input
                      aria-label={`Inicio de la franja ${f.id}`}
                      type="time"
                      value={f.inicio}
                      onChange={(e) => cambiar(f.clave, { inicio: e.target.value })}
                    />
                  </td>
                  <td>
                    <Input
                      aria-label={`Fin de la franja ${f.id}`}
                      type="time"
                      value={f.fin}
                      onChange={(e) => cambiar(f.clave, { fin: e.target.value })}
                    />
                  </td>
                  <td>
                    <Select
                      aria-label={`Tipo de la franja ${f.id}`}
                      value={f.tipo}
                      onChange={(e) => cambiar(f.clave, { tipo: e.target.value as FranjaTipo })}
                    >
                      <option value="lectiva">Lectiva</option>
                      <option value="recreo">Recreo</option>
                    </Select>
                  </td>
                  <td>
                    <IconButton
                      icon={Trash2}
                      label={`Quitar la franja ${f.id}`}
                      onClick={() => setFilas((fs) => fs.filter((x) => x.clave !== f.clave))}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="row row-end">
          <Button
            variant="ghost"
            icon={Undo2}
            disabled={!sucio || guardando}
            onClick={() => {
              setFilas(aFilas(franjas))
              setError(null)
            }}
          >
            Descartar
          </Button>
          <Button variant="primary" icon={Save} loading={guardando} disabled={!sucio} onClick={() => void guardar()}>
            Guardar franjas
          </Button>
        </div>
      </div>
    </Panel>
  )
}
