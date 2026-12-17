# Tarea #518 — T21.3 API del brief y del log de resultados con límites y aislamiento de proyecto

## 2026-12-17 — Completada (suite completa: ver Verificación)

- **Rama:** `feat/518-api-brief-resultados`
- **PR:** ver la PR de la rama → `develop` (`Closes #518`)
- **Spec/ADR:** SPEC-033 (AC1, AC3), apoyada en SPEC-046 (tipo de paper) y T21.2 (catálogo)
- **Dependencias:** #516 (modelos/migración 0026) y #517 (catálogo `reporting_guides`), ambas mergeadas

### Dónde estaba el problema
La columna `articles.study_brief` y la tabla `article_results_items` existían (T21.1) pero ninguna ruta las
escribía, y `POST /agents/{id}/run` lanzaba sin ficha: AC1 no se cumplía en el backend.

### Qué se hizo y por qué
- `backend/app/platform/study_brief.py` (nuevo): valida la ficha contra `reporting_guides` de la plantilla del
  proyecto del artículo (tipo de estudio del catálogo, guía aplicable a ese tipo, pregunta); errores 422 con
  `detail.code` estable; calcula `guide_items` (refs `<guía>:<sección>`) en el servidor; `require_for_run`.
- `backend/app/platform/results_log.py` (nuevo): parseo de CSV/JSON/Markdown, ids `T1…`/`M1…` por orden de
  aparición, `content_sha256` canónico por tabla/métrica (reutiliza el de `models/results_item.py`), huella y
  nombre del fichero de origen, y límites (2 MB, 50 tablas, 200 métricas, 5 000 celdas por tabla, 50 000 en
  total, 500 caracteres por celda).
- `backend/app/routers/articles.py`: `GET /articles/brief/catalog`, `GET|PUT /{id}/brief`,
  `GET|POST|DELETE /{id}/results`; todas con `get_project_context` (artículo de otro proyecto = 404),
  escritura solo autor o admin (`_article_for_proposal`), 409 si está publicado. `ArticleResponse` incluye
  `study_brief` (así el detalle del artículo lo trae).
- `backend/app/routers/agents.py`: tras `paper_run.resolve`, si el proyecto declara `reporting_guides` y el
  artículo no tiene ficha, 422 `brief_required`. No se exige al reanudar.
- `backend/tests/test_paper_type_run.py`: el helper `_entorno` siembra una ficha válida en proyectos Paper
  científico (si no, todos los tests existentes de ejecución recibirían `brief_required`).
- `backend/tests/test_study_brief_api.py` (nuevo, 29 casos), `docs/api/endpoints.md`, comentario de
  `projects/paper-cientifico/template.yaml` y docstrings del guardián `test_paper_cientifico_template.py`.

### Decisiones
- **Sin bloque `brief:` en la plantilla**: el catálogo ya es `reporting_guides`; «exige ficha» se deriva de que
  el proyecto lo declare. El guardián de la plantilla sigue verde sin cambio de lógica.
- **Sin migración 0027**: el esquema de T21.1 basta. Sin tablas ni trazas nuevas, así que
  `data-retention.md` no cambia.
- **Subir un log sustituye al anterior** (como la propuesta); los ids se reasignan por orden y la huella
  delata qué cambió. Los ids son estables para un mismo fichero, no entre ficheros distintos.
- **Convivencia con T34**: ficha y `paper_type` son independientes; se valida primero el tipo
  (`paper_run.resolve`) y después la ficha. Un proyecto sin `reporting_guides` (Publicaciones) no cambia.

### Definition of Done
- [x] **AC1** — la ficha se persiste con el artículo (`PUT /brief`) y el lanzamiento sin ficha da 422
  `brief_required` en proyectos con catálogo (el modal que lo muestra es #519). Tests:
  `test_la_ficha_se_guarda...`, `test_sin_ficha_no_se_lanza_y_con_ficha_si`, `test_publicaciones_no_exige_ficha`.
- [x] **AC3** — el log se parsea, cada tabla/métrica recibe id estable y hash y se lista (`GET /results`) y la
  ficha viaja en el detalle (`GET /articles/{id}`). El panel visual es #519. Tests:
  `test_json_asigna_ids_estables_y_huella`, `test_csv_y_markdown`, rechazos y límites.

### Verificación
- `python -m pytest tests/test_study_brief_api.py` desde `backend/` con `DEBUG=true SECRET_KEY=ci-secret-not-for-prod`: 29 pasan.
- `python scripts/validate_specs.py`: OK.
- Suite completa (`python -m pytest -q`, 18 min): 3652 pasan, 3 fallos y 7 errores. Un fallo era mío
  (`test_model_preflight::test_run_sin_el_juez_se_lanza_con_aviso` lanzaba Paper científico sin ficha; corregido
  y verificado: pasa). El resto no es de este cambio: `test_frontend_gate` (node), `test_no_tracked_databases`,
  `test_language_selector` y `test_traceability_abstention` (errores de entorno local); los tres de
  `test_no_tracked_databases`/`test_frontend_gate`/`test_traceability_abstention` fallan igual sin mis cambios
  (comprobado con `git stash`). `test_language_selector` no se repitió sin cambios; es un test de navegador.
  Tras el arreglo no se repitió la suite entera: se repitieron `test_model_preflight`, `test_paper_cientifico_template`
  y `test_migrations` (52 pasan). La CI cubre el resto.

### Notas / no verificado
- El frontend (#519) no se tocó; `npm run build` no aplica.
- El parseo Markdown es heurístico (tablas con tuberías y viñetas `nombre: valor`); prosa con números no se
  extrae como métrica. No se probó con logs reales de autores, solo con fixtures.
- La detección CSV usa `csv.Sniffer` (`, ; tab`); CSV atípicos pueden leerse con otro delimitador.
- No se probó contra PostgreSQL (solo SQLite); la API no usa SQL específico.
