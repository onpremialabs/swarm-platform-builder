// A dónde lleva la pantalla «Plan de redacción» tras lanzar o al volver (SPEC-043 / T31.7).
//
// El builder pinta la pantalla pero no sabe qué ruta del proyecto muestra la
// ejecución ni la ficha del objeto que se planifica. El proyecto lo registra al
// arrancar (`main.jsx`), igual que `setRunTarget`.
let rutas = null;

/**
 * @param {{execution: (id: string) => string, detail: (id: string) => string}} r
 */
export function setPlanRoutes(r) {
  rutas = r || null;
}

export function planRoutes() {
  return rutas;
}
