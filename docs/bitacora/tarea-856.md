# Tarea #856 — T34.5: selector de tipo, editor de componentes y oferta de candidatos en la interfaz

## 2026-12-17 05:30 — Completada (AC2, AC8 y AC10, la parte de interfaz)

- **Rama:** `feat/856-tipo-paper-interfaz`
- **PR:** contra `develop`, con `Closes #856`
- **Spec/ADR:** SPEC-046 (AC2, AC8, AC10); ADR-0011, ADR-0013; épica #851
- **Dependencias:** #853 (PR #872) y #854 (PR #874), cerradas y mergeadas

### Dónde estaba el problema
T34.2 y T34.3 dejaron el backend listo (tipo y componentes en `AgentRunRequest`, 422
`components_required` y `description_required`, `research_coverage.search_offer`, evento SSE
`coverage_gap`), pero ninguna pantalla los usaba: el modal de ejecución
(`platform/pages/FlowDesignerPage.jsx`) no pedía tipo ni lista, y las pantallas con stream
(`ExecutionPage.jsx`, `TraceabilityPage.jsx`) ignoraban `coverage_gap`. Además la interfaz no tenía
de dónde leer los tipos del proyecto: ningún endpoint los servía.

### Qué se hizo y por qué
Backend (mínimo, para que el selector salga de la plantilla y no del código):
- `routers/flows.py`: `GET /api/v1/flows/paper-types`, con el mismo criterio de proyecto que
  `/rules` (`X-Project-Id`, Publicaciones si falta). Sin `paper_types`, lista vacía.
- `platform/paper_run.py`: `catalog(types)` arma la respuesta (id, nombre, `requires_components`,
  `requires_description`, límites). `requires_description` repite la regla de `resolve` (todo tipo
  que no es el por defecto).
- `models/agent_run.py`: `MAX_COMPONENTS` y `MAX_COMPONENT_NAME` pasan a constantes que usa la
  petición y sirve el catálogo, para que la interfaz no copie 50 y 200.

Frontend:
- `platform/paperRun.js` (nuevo): lógica pura (qué impide lanzar, qué se manda, qué códigos del
  servidor se explican). No nombra ningún tipo.
- `platform/components/flow/RunPaperFields.jsx` (nuevo): selector (solo con más de un tipo) y editor
  de componentes (nombre y estado `implemented`/`planned`, máximo y largo del catálogo), con errores
  en `role="alert"`.
- `platform/pages/FlowDesignerPage.jsx`: pide los tipos al abrir el modal (cargando / error con
  reintento; sin tipos cargados no se lanza), marca la descripción como obligatoria cuando el tipo
  la exige y comprueba lista y descripción **antes de crear el artículo**. Manda tipo y componentes
  por el estado de navegación.
- `platform/lastRun.js`: recuerda tipo y lista junto con lo último escrito.
- `projects/publicaciones/pages/{ExecutionPage,TraceabilityPage}.jsx`: añaden tipo y componentes a
  la petición (una reejecución desde ahí usa los mismos), explican un 422/409 del servidor y pintan
  la oferta.
- `projects/publicaciones/components/CoverageGapPanel.jsx` (nuevo) y `pipelineEvents.js`: secciones
  sin evidencia con sus consultas; el botón busca (`searchLibrary`) solo cuando la persona lo
  pulsa y solo crea candidatos; aceptar es en Documentos y requiere reejecutar (botón al terminar).
  Las dos pantallas con stream lo tratan (un test estructural lo exige, como con la abstención).
- Catálogos es/en de la plataforma y de Publicaciones; SPEC-046 §4 (decisiones de la interfaz).

Decisiones que la spec no fijaba (en SPEC-046 §4): el endpoint nuevo y su forma; el selector solo
con más de un tipo; la lista solo para tipos distintos del por defecto; la comprobación en el
cliente antes de crear el artículo; el tipo y la lista se recuerdan por persona y proyecto; el
nombre del tipo es el de la plantilla y no se traduce; el aviso `coverage_gap` no se guarda.

### Definition of Done
- [x] AC2 — el modal manda el tipo elegido; verificado en el navegador contra un backend real: el
  artículo quedó con `paper_type`, la lista y la descripción, y `agent_runs.input_payload` lleva
  `paper_type`. Que una reejecución o reanudación use el mismo tipo lo cubren los tests de T34.2
  (`test_paper_type_run.py`); aquí no se repitió en el navegador, y la pantalla de ejecución manda el
  mismo tipo y lista al reejecutar.
- [x] AC8 — con `system_description` y sin lista, el modal lo pide y no crea el artículo ni lanza
  nada (comprobado en el navegador: 5 artículos antes y después, sin navegar). Con lista y sin
  descripción pide la descripción. Si el servidor responde 422, las pantallas de ejecución lo
  explican en vez de quedarse en «en ejecución» (probado con tests estructurales y de lógica; el
  camino 422 del servidor no se forzó en el navegador).
- [x] AC10 — la interfaz informa qué secciones quedaron sin evidencia, con sus consultas, y ofrece
  buscar candidatos verificados. En el navegador, con el stream simulado: aparece el panel; con la
  búsqueda desactivada lo dice; activada, buscó de verdad (OpenAlex/Crossref) y dejó 29 fichas en
  estado `candidate`, ninguna aceptada; al reejecutar el panel se limpia. Que el Investigador emita
  `coverage_gap` de verdad no se probó aquí (necesita LLM y Qdrant); lo cubren los tests de T34.3.

### Verificación
- `tests/test_paper_types_catalog.py`, `tests/test_frontend_paper_run.py` (nuevos) → 13 pasan.
- Dirigidos y estructurales (`test_frontend_layers`, `test_i18n_checks`, `test_design_tokens`,
  `test_frontend_paper_run`, `test_paper_types_catalog`, `test_frontend_last_run`,
  `test_stream_pages_abstention`, `test_platform_i18n_keys`, `test_frontend_i18n`, `test_modal_a11y`,
  `test_paper_type_run`, `test_flow_rules`, `test_migrations`) → 138 pasan, 9 saltados, 2 fallan:
  `test_design_tokens.py::test_detecta_un_hex_literal_reintroducido` y
  `::test_detecta_un_token_inexistente`, por `UnicodeDecodeError` al leer la salida del script en
  Windows (cp1252). Con `PYTHONUTF8=1` el archivo entero pasa (12). Es el problema de entorno
  de los «lints de frontend» ya anotado en la bitácora 853, no el cambio.
- `node --test` de `paperRun`, `lastRun` y `pipelineEvents` → pasan.
- `python scripts/check_i18n.py` → paridad es/en, sin literales nuevos (deuda en línea base: 1, igual);
  `check_async_states.py`, `check_design_tokens.py`, `check_contrast.py` → OK.
- `python scripts/validate_specs.py` → specs válidas.
- `python -m evals.agent_behavior.gate` → ninguna métrica bajo su umbral (replay: no evalúa al modelo).
- `npm run build` y `npm run build:public` (frontend/) → correctos.
- Suite backend completa (`python -X utf8 -m pytest -q -p no:warnings`, backend/, Windows):
  3429 pasan, 39 saltados, 7 fallos en 17 min. Son
  los 7 conocidos de la bitácora 853 (dos de `test_async_states`, dos de `test_design_tokens`,
  `test_frontend_gate::...autoaprobacion_con_node`, `test_no_tracked_databases` y
  `test_tests_no_tocan_la_base_de_desarrollo`): lints de frontend y base de desarrollo en Windows,
  no tocan este cambio. No se repitieron en un worktree limpio de `origin/develop`; la
  coincidencia es con la lista de la 853.
- Navegador (Chrome con Playwright, app y backend de este worktree en SQLite; capturas en tema claro
  y oscuro, es y en): modal con selector y editor, bloqueo sin lista, bloqueo sin descripción,
  artículo creado y traza con tipo, panel de cobertura con la búsqueda desactivada y activada.
  El stream del Investigador se simuló interceptando la petición (no había LLM ni Qdrant); la
  búsqueda de literatura y la creación de fichas fueron reales.

### Fuera de alcance / notas
- Defecto previo, **no tocado**: `TraceabilityPage.jsx` usa `handleAssignReviewer`, que no está
  definido en ese archivo; la página se rompe al terminar un flujo sin Publicador. Ocurre en
  `origin/develop` y no depende de este cambio. Conviene un issue aparte.
- Al salir de la pantalla de ejecución se pierde el panel de cobertura (el evento no se guarda); queda
  lo que lista el informe de la compuerta.
- El modal de «Reejecutar pipeline» de la ficha del artículo (`ArticleDetailPage.jsx`) no pide tipo:
  el backend usa el guardado.
- No hay forma de elegir el idioma del nombre del tipo: es el de la plantilla.
- Tema oscuro: en la pantalla de ejecución las tarjetas de agente tienen texto claro sobre fondo
  claro (defecto previo, ajeno al panel nuevo).
