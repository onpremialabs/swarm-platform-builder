# Tarea #859 — T34.8: extraer las tablas de la propuesta, revisarlas en la interfaz e insertarlas sin pasar por el modelo

## 2026-12-17 07:58 — Completada (AC15, AC16, AC18 y AC22)

- **Rama:** `feat/859-tablas-del-autor`
- **PR:** contra `develop`, con `Closes #859`
- **Spec/ADR:** SPEC-046 (AC15, AC16, AC18, AC22); ADR-0011 y ADR-0013; épica #851
- **Dependencias:** #855, #856 y #857 (cerradas y mergeadas)

### Dónde estaba el problema
La propuesta del autor (#857) se guardaba como texto plano en `articles.proposal_text`: sus tablas
solo llegaban al Redactor como texto, que las podía reescribir o perder, y no había ninguna forma
de revisarlas. La parte de AC22 sobre tablas (más de 20 tablas o 2 000 celdas) quedó pendiente en
#853 porque las tablas no existían. `author_proposal.clear_confirmations` dejaba un comentario
«T34.8: se anulan también aquí».

### Qué se hizo y por qué
- **Extracción sin modelo** (`backend/app/platform/proposal_tables.py`, nuevo). Markdown (tablas
  de tuberías), LaTeX (`tabular`, `tabularx`, `tabular*`, `longtable`, con el `\caption` de la tabla
  flotante) y PDF. Para el PDF **no se añade ninguna dependencia**: se usa `pypdf`, que ya estaba,
  con `extraction_mode="layout"` y una heurística (racha de al menos 3 líneas con celdas separadas
  por 2 o más espacios). Lo que no se sabe leer queda `readable = false` con su `problem` y el texto
  original, y no se puede confirmar hasta corregirlo celda a celda; nunca se rehace. Markdown y
  LaTeX legibles nacen `confirmed`; PDF nace `pending` y no se usa hasta confirmarla.
- **Almacén**: columna `articles.proposal_tables` (JSON), migración
  `0025_article_proposal_tables` (la última era la 0024). `author_proposal.store` la guarda y
  `clear_confirmations` (sustituir o quitar la propuesta) la anula, como pedía #857.
- **API** (`routers/articles.py`, con `get_project_context`, autor o admin, 409 si está publicado):
  `GET /articles/{id}/proposal/tables?paper_type=` (tablas, recuentos, límites, secciones del tipo y
  la sección sugerida por el encabezado), `PATCH …/tables/{table_id}` y `POST …/tables/discard`.
  Un archivo con más de 200 tablas o 20 000 celdas se rechaza al subirlo
  (`proposal_too_many_tables`) para acotar lo guardado.
- **Límites AC22** (`paper_run.resolve`): con más de 20 tablas o 2 000 celdas sin descartar, la
  ejecución se rechaza con 422 (`too_many_tables` / `too_many_cells`) y no corre ningún agente.
- **Inserción sin LLM** (`backend/app/platform/author_tables.py`, nuevo; llamada desde
  `adapters/redactor.py`): tras las comprobaciones de citas y antes de la tabla de estado, cada
  tabla confirmada y legible se inserta al final de su sección con las mismas celdas. Una tabla sin
  confirmar, sin leer, sin sección, con sección que el tipo no tiene o que el borrador no trae no
  se inserta y se avisa (registro de la ejecución y `citation_check.author_tables`). Una copia
  idéntica escrita por el modelo se quita para no duplicar. El Redactor solo recibe título,
  columnas y sección de cada tabla, y la instrucción de no copiarlas.
- **Mediciones (AC18)**: la plantilla declara qué sección las recibe con `measurements: true`
  (`PaperSection`, validado en `paper_types.py`: opcional, origen `author`, una por tipo; puesto
  en `preliminary_evidence` y `illustrative_evaluation` de `paper-cientifico/template.yaml`). Con
  tablas marcadas la sección se crea en su lugar si el modelo no la escribió; sin ninguna usable el
  prompt pide no escribirla y, si aparece, se quita. Ningún módulo de `platform/` nombra un tipo
  ni una sección.
- **Interfaz** (`ProposalTablesPanel.jsx`, `proposalTables.js`, i18n es/en, estilos con tokens en
  `index.css`, `ArticleDetailPage.jsx`, `AuthorProposalCard.jsx`, `api/articles.js`,
  `platform/paperRun.js`): la página del artículo muestra cada tabla antes de ejecutar; se corrigen
  celdas, filas y columnas, se descarta/recupera, se elige sección (con la sugerida por el
  encabezado) y se marca «mediciones»; la revisión se guarda y se retoma. Una tabla sin leer se
  guarda primero («Guardar corrección») y se confirma después. Avisa de los límites y ofrece
  descartar las no confirmadas.
- Docs: SPEC-046 §4 (extracción, inserción, mediciones, revisión) y `data-retention.md`.

### Definition of Done
- [x] **AC15** — inserción con las mismas filas, columnas y celdas, sin LLM (test que hace explotar
  `call_llm`/`call_llm_stream`, test del Redactor con LLM de mentira); una tabla ilegible, sin
  confirmar, sin sección o con sección ausente se avisa y no se rehace (tests por motivo).
- [x] **AC16** — tablas de PDF, LaTeX y Markdown visibles antes de ejecutar y revisables (corregir,
  descartar, sección, «mediciones»); revisión guardada y retomada (test de API y recarga en el
  navegador); PDF no se usa hasta confirmarla (test del Redactor y navegador).
- [x] **AC18** — «mediciones» a `preliminary_evidence` (entre trabajo relacionado y diseño
  propuesto) o `illustrative_evaluation` (entre estado y limitaciones); sin tablas marcadas la
  sección no existe (tests de composición en es/en).
- [x] **AC22 (parte de tablas)** — más de 20 tablas o 2 000 celdas: aviso en la interfaz y 422 sin
  agente (test de API, comprobado también contra un servidor levantado). El resto de AC22 ya
  estaba (#853).

### Verificación
- Tests nuevos: `test_proposal_tables.py` (29), `test_proposal_tables_api.py` (11),
  `test_frontend_proposal_tables.py` (con `node --test` de `proposalTables.test.mjs`), y casos
  nuevos en `test_project_paper_types.py` para `measurements`.
- Dirigidos y estructurales (nuevos + `test_author_proposal`, `test_migrations`,
  `test_paper_type_*`, `test_project_paper_types`, `test_paper_types_catalog`,
  `test_component_status`, `test_data_retention`, `test_frontend_layers`, `test_i18n_checks`,
  `test_i18n_publicaciones_keys`, `test_spec_plan_coherence`, `test_project_isolation`,
  `test_planner_launch`, `test_frontend_i18n`, `test_frontend_paper_run`,
  `test_upload_magic_bytes`) → 415 pasan.
- Suite completa (`python -X utf8 -m pytest -q -p no:warnings`, backend/, Windows, 28 min 35 s) →
  3508 pasan, 39 saltados, 7 fallos: los mismos 7 conocidos de `tarea-853.md`
  (`test_async_states` x2, `test_design_tokens` x2, `test_frontend_gate`,
  `test_no_tracked_databases`, `test_tests_no_tocan_la_base_de_desarrollo`).
- `python scripts/validate_specs.py`, `check_i18n.py`, `check_design_tokens.py`,
  `check_contrast.py` (68 pares AA en claro y oscuro) y `check_async_states.py` → OK.
- `python -X utf8 -m evals.agent_behavior.gate` → ninguna métrica bajo su umbral (replay: no evalúa
  al modelo).
- `npm ci`, `npm run build` y `npm run build:public` → compilan.
- Navegador (Playwright, Chromium) contra backend y frontend levantados con una SQLite propia:
  subida de un `.md`, un `.tex` y un PDF real (generado con Chromium); revisión completa
  (mediciones, sección, celda corregida, confirmar, descartar), recarga y retoma, es/en, claro y
  oscuro, 22 tablas con aviso y 422 de la ejecución. **No se pudo ejecutar el pipeline real**: no
  hay Ollama ni clave de Anthropic en esta máquina; la composición se probó con un LLM de mentira
  en el Redactor, no con un modelo real ni con el pipeline completo.

### Fuera de alcance / notas
- La subida y la revisión están en la página del artículo, no en el modal de ejecución (que crea
  el artículo al lanzar; ya anotado en #857).
- El Redactor no recibe las celdas (la propuesta ya las trae); la spec decía «título y contenido»,
  se prefirió no darle el contenido para no invitar a reescribirlas.
- No cubre #842 ni la compuerta de cifras (T34.9): las tablas confirmadas quedan listas como
  origen de cifras para ella.

## Ajuste tras fusionar con develop (#858 y #860)

- Conflictos aditivos en `routers/articles.py` (endpoints de componentes y de tablas, uno tras otro), `paper_types.py` (claves `unsourced_figures` y `measurements`) y `api/articles.js`.
- **Las tablas confirmadas valen como origen de cifras (T34.9, AC17).** `author_tables.origin_texts` las ofrece y se registra con `register_origin_provider` al importar el módulo (lo importa `routers/articles.py` al arrancar). Pendientes y descartadas no cuentan. Cambiar las tablas cambia la huella de orígenes y obliga a reevaluar la compuerta. Test: `tests/test_author_tables_origin.py`.
- `test_unsourced_figures.py`: el test del proveedor de orígenes asumía que no había ninguno; ahora guarda y restaura la lista en vez de vaciarla. No cambia lo que comprueba.
- Verificación tras el merge: 374 tests dirigidos pasan; `check_i18n`, `validate_specs` y los dos builds del frontend, correctos. La suite completa no se repitió: se confía en la CI.
