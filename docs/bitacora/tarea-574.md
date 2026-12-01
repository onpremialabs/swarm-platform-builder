# Tarea #574 — T27.7 Frontend: menú Exportar que unifica la tarjeta Descargas de SPEC-044, y selector de plantilla

## 2026-12-01 — Completada (verificación de UI en navegador pendiente)

- **Rama:** `feat/574-menu-exportar`
- **PR:** a `develop` (`Closes #574`); el número se enlaza en la propia PR
- **Spec/ADR:** SPEC-039 (§4 Frontend, AC1, AC2, notas T27.1–T27.4), SPEC-044 (tarjeta «Descargas», T32.7), ADR-0014
- **Dependencias:** #568 y #570, cerradas

### Dónde estaba el problema
`ArticleDetailPage.jsx` tenía una tarjeta «Descargas» con tres botones fijos (.tex, .bib, .pdf), su propio estado
(`exportsInfo`, `exportsLoading`, `exportsError`, `downloading`) y un `downloadExport(id, kind, draft)` que solo
conocía esos tres. El backend ya servía además `paper.zip`, `paper.csl.json`, `paper.docx`, el catálogo de plantillas
en `/exports` y las cabeceras de aviso; la UI no ofrecía nada de eso.

### Qué se hizo y por qué
- **`projects/alejandria-magazine/exportMenu.js` (nuevo, puro):** qué acciones ofrecer según `/exports`, parámetros de
  consulta (`draft=true` en borrador; `template=<id>` solo si no es la por defecto y solo en `.tex`/`.zip`/`.pdf`),
  validación de la plantilla elegida contra el catálogo, URL de plantillas oficiales (solo `https`), avisos a partir de
  cabeceras y clasificación de errores de descarga (409/422 plantilla/403/404). Sin React ni red: se prueba con `node`.
- **`components/ExportMenu.jsx` (nuevo):** el menú. Es el dueño del estado de `/exports` (antes en la página) y se recarga
  al cambiar `status` del artículo, como la tarjeta. Patrón disclosure: botón con `aria-haspopup="true"`,
  `aria-expanded`, `aria-controls`; el panel (`role="group"`: `test_modal_a11y` prohíbe `role="dialog"` a mano en la UI, y no es un modal) recibe el foco al abrir, flechas navegan, Esc y clic fuera cierran, Tab fuera
  cierra y el foco vuelve al botón al cerrar con Esc o tras descargar. Estados cargando/error con reintento (componentes
  compartidos de `states.jsx`) y vacío (botón deshabilitado con la explicación visible, enlazada con `aria-describedby`).
- **`api/articles.js`:** `downloadExport(id, kind, params)` sigue siendo la única vía de descarga; amplía los `kind`
  (`zip`, `csl`, `docx`), recibe los parámetros ya construidos y devuelve los avisos que salen de las cabeceras.
- **`pages/ArticleDetailPage.jsx`:** se elimina la tarjeta «Descargas» y su estado; se monta `<ExportMenu/>`.
- **i18n es/en:** claves nuevas con paridad; se retiran las de la tarjeta (`exportsTitle`, `downloadTex*`, `downloadBib*`,
  `downloadPdf*` salvo `downloadPdfBusy`).
- **Tests:** `exportMenu.test.mjs` (10 casos, node) y `backend/tests/test_frontend_export_menu.py` (lo ejecuta, y comprueba
  que la página ya no conserva la tarjeta, que hay una sola descarga, que las rutas/cabeceras coinciden con el backend, la
  accesibilidad por construcción y la capa).

### Decisiones
- **Capa:** el menú vive en `projects/alejandria-magazine/`, no en `platform/`. Habla del artículo de AlejandrIA y de su
  API (`articlesApi`); moverlo a `platform/` obligaría a un registro nuevo sin otro consumidor. `platform/` no se toca.
- **Un solo flujo de descarga:** no se creó otro cliente; se amplió el existente.
- **Sin selector si solo hay `generic`** (`hasTemplateChoice`). La opción por defecto la manda el backend (`default: true`).
- **Plantilla que no admite un formato:** la acción se deshabilita con el motivo (el backend respondería 422), en vez de
  ocultarla o enviar y fallar.
- **Vacío:** botón deshabilitado con explicación (no se oculta), porque `/exports` también devuelve vacío cuando el
  artículo no tiene texto y la persona debe saber por qué.
- **Errores:** mensajes i18n por estado; solo en fallos del motor del PDF (422/503/504 con detalle en texto) se añade el
  motivo del servidor, pintado como texto (React escapa). 409 y 422 de plantilla recargan `/exports`.
- **Nota `figuras`:** el aviso de figuras del `.tex` suelto se reformuló: dice que el `.zip` sí las lleva.
- **Backend sin tocar.** Hallazgo: no hay `expose_headers` en el CORS de `main.py`, así que con la API en otro origen
  (`VITE_API_URL`) ni `Content-Disposition` ni las cabeceras `X-*` serían legibles (el nombre cae a `articulo.<ext>` y los
  avisos no salen). Con el proxy de Vite o mismo origen funciona. No se cambió por salirse del alcance; queda anotado en
  SPEC-039 y en el guion QA (9.13).

### Checklist del DoD
- [x] **AC1** — el menú ofrece LaTeX `.zip` (`main.tex`, plantilla elegida, `references.bib`, `figures/`: lo arma el backend,
  T27.1), `.tex` y `.bib`; envía `?template=` y `?draft=true` según el contrato. El contenido del `.zip` y del `.bib` es del
  backend y está cubierto por sus tests; aquí se verificó el cableado (URLs/params), no la descarga real en navegador.
- [x] **AC2** — el menú ofrece `.docx` (`paper.docx`), con aviso de figuras omitidas y de referencias no verificadas. La
  estructura IMRaD/citas es del backend (T27.3).
- [x] Menú que unifica la tarjeta «Descargas» (sin mantener las dos) y selector de plantilla con licencia y enlaces oficiales.

### Verificación (desde `C:\Proyectos\wt-574`, con junction a `node_modules` del repo principal)
- `node --test frontend/src/projects/alejandria-magazine/exportMenu.test.mjs` → 10 passed.
- `npm run build` y `npm run build:public` (en `frontend/`) → OK.
- `python scripts/check_i18n.py` → OK (paridad; deuda en línea base sin aumentar: 2). `check_async_states.py` → OK.
  `check_design_tokens.py` → OK. `validate_specs.py` → OK.
- `pytest tests/test_frontend_export_menu.py tests/test_frontend_layers.py tests/test_frontend_i18n.py tests/test_frontend_gate.py`
  → 30 passed.
- Vite en modo dev (`vite --port 5199`): `ExportMenu.jsx`, `ArticleDetailPage.jsx`, `exportMenu.js` y `api/articles.js` se
  transforman y sirven con HTTP 200 (sin error de compilación). Eso **no** monta la página ni ejecuta el menú.
- Suite completa de backend (`DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q`, una sola pasada, 953 s): 2672 passed, 40 skipped, 2 failed. `test_no_tracked_databases` (WinError 32, conocido y ajeno) y `test_modal_a11y::test_ninguna_pagina_declara_su_propio_dialog`, que fallaba por mi `role="dialog"`; se cambió a `role="group"` y `test_modal_a11y.py` + `test_frontend_export_menu.py` + ambos builds + `check_i18n.py` se repitieron en verde.

### No verificado (requiere navegador; apuntado en `docs/qa/recorrido-paper.md` §9 y para #708)
- Que el menú se vea y se comporte bien: apertura/cierre, foco, teclado (flechas, Esc, Tab), clic fuera.
- Los textos en es y en, y los temas claro y oscuro; el panel en pantallas estrechas.
- La descarga real de cada formato, los avisos tras `.docx` y referencias omitidas, y los mensajes de 409/422/403/404.
- El selector con una plantilla real (`paper-cientifico` / `two-column`) y los enlaces oficiales.
- Los avisos con la API en otro origen (CORS sin `expose_headers`).
- Nada de lo anterior se afirma como probado: solo hay build, tests de lógica pura y comprobaciones estructurales.

### Fuera de alcance
- Cambios de backend (CORS `expose_headers`), retención, y estilos por plantilla.
- El proyecto «Paper científico» (T27.6).
