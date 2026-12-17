# Tarea #857 — T34.10: subir la propuesta del autor y marcarla como tal, sin que se cite (resuelve #841)

## 2026-12-17 06:40 — Completada (AC21; #841 queda parcialmente cubierta)

- **Rama:** `feat/857-propuesta-del-autor`
- **PR:** contra `develop`, con `Closes #857` (relacionada con #841, que no se cierra)
- **Spec/ADR:** SPEC-046 (AC21, y AC20 en el requisito de material del autor); ADR-0011 y ADR-0013; épica #851
- **Dependencias:** #853 (cerrada y mergeada)

### Dónde estaba el problema
La propuesta del autor entraba como una fuente más (#841): se indexaba en el RAG y creaba una ficha
de biblioteca, así que el texto se citaba a sí mismo, el borrador salía en Referencias «sin
verificar» y la compuerta (`author_supplied` = `block`) impedía exportar el PDF final.

### Qué se hizo y por qué
- **Almacén aparte.** La propuesta se guarda en el artículo (`proposal_filename`, `proposal_text`,
  `proposal_uploaded_at`; migración `0024_article_author_proposal`), no en la biblioteca ni en
  Qdrant. Sin ficha ni índice no hay camino a `sources`: no se cita, no figura en Referencias y no
  cuenta para `min_sources` por construcción, en cualquier tipo y en cualquier plantilla.
- `platform/author_proposal.py` (nuevo): valida (solo `.tex`, `.md`, `.pdf`; 10 MB, el límite de la
  biblioteca; contenido real por `validate_upload`), extrae el texto, guarda, sustituye, anula lo
  confirmado y arma el bloque para el Redactor.
- `routers/articles.py`: `GET|POST|DELETE /api/v1/articles/{id}/proposal`, con `get_project_context`
  (un artículo de otro proyecto da 404), solo autor o administrador, y 409 si está publicado.
- `platform/uploads.py`: `.tex` como extensión de texto conocida (cada llamador sigue pasando su
  lista permitida; la biblioteca no acepta `.tex`).
- Pipeline: `AgentState.author_proposal`, `Orchestrator.run(author_proposal=...)` y
  `routers/agents.py` lo pasan; el Redactor lo recibe delimitado como dato, marcado «NO es una
  fuente», con `<<<`/`>>>` neutralizados y recortado a 30 000 caracteres.
- `platform/paper_run.py`: la propuesta cuenta como material del autor para AC20 (con ella no se
  exige descripción).
- Frontend: tarjeta «Propuesta del autor» (`AuthorProposalCard.jsx`) en la página del artículo,
  para su autor mientras no esté publicado; confirma antes de sustituir o quitar; mensajes es/en.
- `docs/governance/data-retention.md` y SPEC-046 §4.

Decisiones que la spec no fijaba (anotadas en SPEC-046 §4):
- La propuesta se almacena en el artículo, no como un documento marcado de la biblioteca.
- Se sube desde el artículo ya creado: el modal de ejecución crea el artículo al lanzar, así que
  allí aún no hay dónde guardarla (ver «Fuera de alcance»).
- Sustituir y quitar anulan la lista de componentes; la primera subida no toca lo declarado a mano.
- Formato ajeno: 415; contenido que no es lo que dice, 400; sin texto legible, 422. Todos con
  `code` y mensaje.
- Un artículo publicado no cambia su propuesta (409).

### Definition of Done
- [x] AC21 — LaTeX, Markdown y PDF se aceptan y guardan como propuesta (tests por formato, con un
  PDF real generado en el test); no se indexa ni crea ficha (test: 0 filas en `library_documents`;
  test estructural: el módulo no importa la biblioteca ni `upsert_chunks`); otro formato o un
  archivo ilegible (PDF corrupto, PDF sin texto, binario con extensión `.md`, vacío) se rechaza con
  código y mensaje; una segunda subida sustituye a la anterior y anula la lista de componentes; la
  propuesta llega al Redactor y vale como material de AC20.
- [ ] #841, criterio «las cifras tomadas de la propuesta quedan trazadas a ella» — **no** cubierto
  aquí: pertenece a las tareas de extracción de tablas y de compuerta de cifras de la épica.

### Verificación
- `tests/test_author_proposal.py` + `test_migrations.py` + `test_paper_type_run.py` +
  `test_upload_magic_bytes.py` → 94 pasan.
- Estructurales (`test_data_retention`, `test_frontend_layers`, `test_i18n_checks`,
  `test_i18n_publicaciones_keys`, `test_spec_plan_coherence`, `test_project_isolation`,
  `test_planner_launch`, `test_frontend_i18n`) → 138 pasan.
- Suite completa (`python -X utf8 -m pytest -q -p no:warnings`, backend/, Windows, 26 min) → 3434
  pasan, 39 saltados, 7 fallos: los mismos 7 conocidos de `tarea-853.md` (`test_async_states` x2,
  `test_design_tokens` x2, `test_frontend_gate`, `test_no_tracked_databases`,
  `test_tests_no_tocan_la_base_de_desarrollo`); ninguno toca este cambio.
- `python scripts/validate_specs.py` → specs válidas; `python scripts/check_i18n.py` → paridad y
  sin literales nuevos.
- `python -X utf8 -m evals.agent_behavior.gate` → ninguna métrica bajo su umbral (replay: no evalúa
  al modelo).
- `npm ci`, `npm run build` y `npm run build:public` → compilan.
- Las rutas se ejercitaron por ASGI con la base de pruebas, no contra un servidor levantado; **no
  se probó la tarjeta en un navegador**, solo que compila. La migración se probó en SQLite.

### Fuera de alcance / notas
- No hay subida desde el modal de ejecución (crea el artículo al lanzar); hoy se sube en la página
  del artículo y la ejecución la usa. Subirla antes de lanzar necesita crear el artículo antes.
- La extracción de tablas de la propuesta y su revisión (T34.8), la lista propuesta (T34.7) y la
  trazabilidad de cifras (#841, tercer criterio) no están. `clear_confirmations` es el punto donde
  T34.8 deberá anular también las tablas.
- El Investigador no lee la propuesta; solo el Redactor.
- Archivos que comparte con PRs abiertas: #875 (SPEC-046 §4, `adapters/redactor.py`) y #876
  (SPEC-046 §4, `platform/paper_run.py`).
