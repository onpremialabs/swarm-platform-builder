# Tarea #675 — T31.1 Catálogo cerrado de agentes y validación del plan contra flow_rules y el proyecto

## 2026-11-29 20:10 — Completada ✅

- **Rama:** `feat/675-planner-catalogo-validacion`
- **PR:** ver enlace en la PR de esta rama → `develop`
- **Spec/ADR:** `docs/specs/SPEC-043-agent-planner.md` (AC2, AC4)
- **Dependencias:** ninguna

### Dónde estaba el problema
No existía `platform/planner/`. Un plan propuesto por un LLM no tenía dónde validarse
contra la plantilla: `validate_sequence` (`platform/flow_validation.py`) solo comprueba
el orden de `flow_rules`, no que los agentes existan ni que el plan cierre en el
publicador.

### Qué se hizo y por qué
- `backend/app/platform/planner/catalog.py`: `build_catalog(package, profiles)` construye
  un `Catalog` cerrado desde el `ProjectPackage` (agentes, capacidades, `graph.sequence`,
  `flow_rules`) y, opcionalmente, `model_profile` de los perfiles de BD. Los perfiles de
  agentes no declarados se ignoran. Los roles salen de datos de la plantilla: cierre = último
  de `graph.sequence`; redactores = `any_of` de las reglas `satisfied_by_existing_output`.
- `backend/app/platform/planner/validate.py`: `validate_plan(sequence, catalog, existing_output)`
  devuelve `PlanValidation` con `valid` y problemas por código de regla (`unknown_agent`,
  `cycle`, `missing_dependency`/`wrong_order` vía `validate_sequence`, `missing_writer`,
  `must_end_with_closing_agent`, `empty_plan`). Nunca corrige el plan en silencio.
- `backend/app/platform/planner/__init__.py`: exporta la API.
- `backend/tests/test_planner_catalog_validate.py`: 13 tests, incluido uno estructural que
  comprueba que el módulo no importa nada de `app.modules` (agentes concretos).

### Definition of Done
- [x] **AC2** — el plan se valida con `validate_sequence` + `flow_rules` y existencia de cada
  agente en el catálogo; agente desconocido, ciclo (agente repetido) o error de `flow_rules`
  dan `valid=False` con el motivo por regla. Esta tarea entrega la validación; el cableado
  para que un plan inválido no llegue al motor (router) es de tareas posteriores de la épica.
- [x] **AC4** — con cuerpo (`existing_output=True`) se pueden omitir investigador y redactor;
  sin cuerpo falta redactor => `missing_writer`; en ambos casos el plan debe terminar en el
  agente de cierre de la plantilla (publicador) => `must_end_with_closing_agent`.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_planner_catalog_validate.py` (desde `backend/`) → 13 passed.
- Suite completa `python -m pytest -q` (desde `backend/`) → 2134 passed, 38 skipped, 1 failed: `tests/test_no_tracked_databases.py::test_a_fresh_dev_database_is_created_and_migrated`, un `PermissionError` de Windows al borrar el directorio temporal (`dev.db` bloqueado); falla igual aislado, ajeno al cambio (no toca esquema ni BD). Nota: dos corridas concurrentes comparten SQLite y producen fallos espurios; la corrida válida fue única.

### Fuera de alcance / notas
- Un «ciclo» en una secuencia lineal se modela como agente repetido; el bucle de revisión
  pertenece al grafo de la plantilla, no al plan.
- Sin reglas `satisfied_by_existing_output` en la plantilla, no se puede inferir quién
  redacta y `missing_writer` no se aplica.
- Pendiente (otras tareas de E31): `propose.py`, endpoints, persistencia, comprobación de RAG.
