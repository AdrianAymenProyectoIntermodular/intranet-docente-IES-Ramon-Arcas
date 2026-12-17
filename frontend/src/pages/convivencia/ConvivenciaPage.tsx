import { useState } from 'react'
import { useUser } from '../../auth/auth-context'
import { PageHeader } from '../../components/layout/PageHeader'
import { Tabs, type TabItem } from '../../components/ui/Tabs'
import { puede } from '../../lib/permissions'
import { AulaPanel } from './AulaPanel'
import { CuadrantePanel } from './CuadrantePanel'
import { DerivacionesPanel } from './DerivacionesPanel'
import { SustitucionesPanel } from './SustitucionesPanel'

type Vista = 'derivaciones' | 'hoy' | 'sustituciones' | 'aula'

const PESTANAS: TabItem<Vista>[] = [
  { value: 'derivaciones', label: 'Derivaciones' },
  { value: 'hoy', label: 'Hoy en el aula' },
  { value: 'sustituciones', label: 'Sustituciones' },
  { value: 'aula', label: 'Aula' },
]

/** Ruta única `/convivencia`: la capacidad decide la vista; el servidor decide el acceso. */
export function ConvivenciaPage() {
  const user = useUser()
  const gestiona = puede(user.roles, 'convivencia.gestionar')
  const [vista, setVista] = useState<Vista>('derivaciones')

  return (
    <>
      <PageHeader
        title="Aula de convivencia"
        description={
          gestiona
            ? 'Derivaciones, sustituciones y cuadrante del día.'
            : 'Alumnado derivado durante tu guardia en el aula de convivencia.'
        }
      />
      {gestiona ? (
        <div className="stack">
          <Tabs items={PESTANAS} value={vista} onChange={setVista} label="Secciones del aula de convivencia" />
          {vista === 'derivaciones' && <DerivacionesPanel />}
          {vista === 'hoy' && <CuadrantePanel />}
          {vista === 'sustituciones' && <SustitucionesPanel />}
          {vista === 'aula' && <AulaPanel />}
        </div>
      ) : (
        <AulaPanel />
      )}
    </>
  )
}
