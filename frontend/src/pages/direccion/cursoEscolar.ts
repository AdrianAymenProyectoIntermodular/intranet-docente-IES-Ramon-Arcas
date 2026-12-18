/** Curso escolar (septiembre a agosto) en formato `AAAA/AAAA`. */
export function cursoEscolarActual(fecha = new Date()): string {
  const inicio = fecha.getMonth() >= 8 ? fecha.getFullYear() : fecha.getFullYear() - 1
  return `${inicio}/${inicio + 1}`
}

/** El curso actual y los dos anteriores, para el selector de los paneles de Dirección. */
export function cursosDisponibles(actual: string): string[] {
  const inicio = Number(actual.split('/')[0])
  return [0, 1, 2].map((offset) => `${inicio - offset}/${inicio - offset + 1}`)
}
