# CORS: exponer las cabeceras de descarga del menú «Exportar»

## 2026-12-02 — Completada ✅

- **Rama:** `fix/cors-expose-headers-exportacion`
- **PR:** la de esta rama → `develop` (sin issue: hallazgo de la tarea #574, PR #719)
- **Spec:** [SPEC-039](../specs/SPEC-039-manuscript-export-and-paper-template.md), T27.7. Retira el «límite conocido» que dejó la bitácora de la tarea 574.

### Dónde estaba el problema
`backend/app/main.py` montaba `CORSMiddleware` sin `expose_headers`. Con la API en otro origen
(`VITE_API_URL`), el navegador solo deja leer a JavaScript las cabeceras «seguras» de la respuesta
(`Content-Type`, `Content-Length`…). Por eso el menú «Exportar» no veía:

- `Content-Disposition`: el fichero descargado caía a `articulo.<ext>` en vez de su nombre real
  (con el sufijo `-borrador`, la plantilla, etc.).
- `X-Docx-Figures-Omitted` y `X-Export-Omitted-References`: los avisos tras descargar no aparecían.

Con el proxy de Vite o el mismo origen no ocurría, que es lo que hizo que no se notara.

### Qué se hizo
- **`app/main.py`:** nueva lista `_EXPOSED_HEADERS` (`Content-Disposition`, `X-Export-Version`,
  `X-Export-Omitted-References`, `X-Docx-Figures-Omitted`, `X-Latex-Figures-Omitted`) pasada a
  `CORSMiddleware(expose_headers=…)`. Es una lista cerrada y explícita: sin comodín y sin cabeceras de
  autenticación.
- **`tests/test_cors_expose_headers.py` (nuevo, 4 tests):**
  - la app real, con un `Origin` permitido, devuelve `Access-Control-Expose-Headers` con cada cabecera;
  - toda cabecera `x-*` que lee `exportMenu.js`, más `Content-Disposition`, está en la lista;
  - toda cabecera `X-*` que envía `routers/articles.py` (salvo `X-Content-Type-Options`) está en la lista,
    para que una cabecera nueva no se quede sin exponer sin que nadie lo note;
  - la lista no contiene `*`, `Authorization`, `Cookie` ni `Set-Cookie`.
- **Docs:** SPEC-039 (nota de T27.7) y la fila 9.13 de `docs/qa/recorrido-paper.md` pasan de «límite
  conocido» a la comprobación del comportamiento corregido.

### Decisiones
- **No se expone `X-Request-ID`**, aunque el middleware de correlación lo envía: ningún cliente lo lee hoy y
  ampliarlo es otro cambio. Si se quiere mostrar el id de un error en la UI, se añade a la lista.
- **`X-Content-Type-Options`** queda fuera: es una cabecera de seguridad para el navegador, no un dato para el
  cliente.

### Verificación
- `python -m pytest -q tests/test_cors_expose_headers.py tests/test_global_exception_handler.py` (desde
  `backend/`, con `DEBUG=true SECRET_KEY=ci-secret-not-for-prod`): 21 passed.
- **Los tests miden algo:** con `main.py` revertido (sin `expose_headers`), los 4 tests nuevos fallan; con el
  cambio, pasan.

### No verificado
- **En un navegador con la API en otro origen real.** Los tests comprueban que la cabecera
  `Access-Control-Expose-Headers` sale; no que Chrome/Firefox entreguen la cabecera al código del cliente.
  Está en `docs/qa/recorrido-paper.md` §9, fila 9.13 (y en #708, sección 12).
- La suite completa no se ejecutó en esta rama: el cambio es una opción del middleware y solo se repitieron
  las pruebas de CORS y del manejador de errores.
