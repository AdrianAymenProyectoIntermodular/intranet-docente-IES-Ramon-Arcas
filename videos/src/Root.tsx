import '@fontsource-variable/figtree'
import '@fontsource-variable/roboto-slab'
import { Composition, staticFile } from 'remotion'
import { GUIONES } from '../guiones.mjs'
import { FPS, INTRO, OUTRO, Reel, type DatosReel, type PropsReel } from './Reel'

async function cargar<T>(ruta: string): Promise<T> {
  const r = await fetch(staticFile(ruta))
  if (!r.ok) throw new Error(`Falta ${ruta}: graba y genera la voz antes de renderizar`)
  return r.json() as Promise<T>
}

export function Root() {
  return (
    <Composition
      id="Reel"
      component={Reel}
      fps={FPS}
      width={1920}
      height={1080}
      durationInFrames={300}
      defaultProps={{ id: 'anuncios' } as PropsReel}
      calculateMetadata={async ({ props }) => {
        const guion = GUIONES.find((g) => g.id === props.id)
        if (!guion) throw new Error(`Guion desconocido: ${props.id}`)
        const [grabacion, voz] = await Promise.all([
          cargar<DatosReel['grabacion']>(`grabaciones/${props.id}/grabacion.json`),
          cargar<DatosReel['voz']>(`voz/${props.id}/voz.json`),
        ])
        const cuerpo = Math.ceil((grabacion.duracion / 1000) * FPS)
        return {
          durationInFrames: INTRO + cuerpo + OUTRO,
          props: { ...props, datos: { titulo: guion.titulo, grabacion, voz } },
        }
      }}
    />
  )
}
