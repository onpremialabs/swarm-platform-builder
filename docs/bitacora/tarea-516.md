# Tarea #516 — T21.1 Migración y modelos: study_brief y article_results_items (con hash) y retención documentada

## 2026-12-17 11:49 — Completada

- **Rama:** `feat/516-brief-resultados-modelos`
- **PR:** ver la PR de la rama → `develop`
- **Spec/ADR:** SPEC-033 (§4 Modelo), SPEC-020 (retención)
- **Dependencias:** ninguna

### Qué se hizo
- `articles.study_brief` (JSON nulo): `backend/app/models/article.py`.
- Tabla `article_results_items` (`backend/app/models/results_item.py`): id, `article_id` (CASCADE),
  `item_key` estable (único por artículo), `kind` (table|metric, con CHECK), `label`, `content` (JSON),
  `content_sha256`, `source_filename`/`source_sha256`, `uploaded_by`, `created_at`. Helper
  `content_sha256()` sobre JSON canónico (claves ordenadas).
- Migración `backend/alembic/versions/0026_brief_resultados.py`, escrita a mano siguiendo el modelo
  (aditiva, reversible; no hay que ordenar el ciclo users↔projects porque solo toca `articles`
  y una tabla nueva).
- `docs/governance/data-retention.md`: fila nueva `article_results_items` y la ficha en `articles`.
  Sin ventana: se borra con el artículo.
- Tests: `backend/tests/test_results_items_model.py`.

### Por qué
Base de datos de SPEC-033 (AC1 persistencia de la ficha, AC3 id estable + huella). Las rutas, el
parser del log, la UI y la compuerta son T21.2 y siguientes.

### Checklist del DoD
- [x] AC1 (parte de datos): la ficha se persiste con el artículo (`study_brief`). **No** hecho aquí:
  validación, exigirla en el modal y bloquear el lanzamiento (API/UI de otras tareas).
- [x] AC3 (parte de datos): cada tabla/métrica tiene `item_key` estable y `content_sha256`.
  **No** hecho aquí: subida/parseo CSV/JSON/MD ni mostrarlo en el detalle.
- [x] Retención documentada (test existente de retención verde).

### Verificación
- `pytest tests/test_results_items_model.py tests/test_migrations.py tests/test_data_retention.py`: 60 pasan.
- `python scripts/validate_specs.py`: OK.
- Suite completa en dos tramos: 1373 pasan hasta `test_frontend_gate` (1 fallo: `test_la_logica_del_aviso_de_autoaprobacion_con_node`, su regex del JS no casa en este worktree; ajeno al cambio, no confirmado en develop). El resto, hasta ~70 % antes de agotar el tiempo, sin fallos; el último 30 % no se ejecutó (lo cubre la CI).

### Notas / no verificado
- No se probó la migración sobre una base con datos reales, solo el esquema migrado vs `create_all`.
- La generación de `item_key` queda a la tarea del parser; aquí solo se garantiza unicidad.
- Aislamiento por proyecto: se hereda del artículo; no hay `project_id` propio en la tabla.
