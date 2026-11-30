# Tarea #679 — T31.4 Persistencia del plan (agent_plans), aprobación y traza de explicabilidad

## 2026-11-30 — Completada ✅

- **Rama:** `feat/679-persistencia-plan`
- **PR:** ver PR contra `develop` (`Closes #679`)
- **Spec/ADR:** `docs/specs/SPEC-043-agent-planner.md` (AC10; AC15 en la parte de aprobación)
- **Dependencias:** #676 (T31.1) resuelta; el plan se apoya en T31.2 (`propose_plan`), T31.3 (`check_rag_readiness`) y T31.9 (contexto conversacional).

### Dónde estaba el problema
`propose_plan` (T31.2) proponía y validaba, pero el plan no se guardaba: sin registro no había quién lo editó, quién lo aprobó ni traza de por qué se propuso así.

### Qué se hizo y por qué
- `backend/app/models/agent_plan.py` + migración `alembic/versions/0013_agent_plans.py` (continúa tras 0012; `test_migrations.py` verde): tabla `agent_plans` (id, article_id, project_id, plan JSON, context_digest, model, validation, questions, edits, status `proposed|approved|superseded`, created_by, approved_by/at, superseded_by/at). Una fila por **versión**: editar no pisa la fila.
- `backend/app/platform/planner/plans.py` (nuevo; no importa agentes concretos): digest del contexto sin datos personales (enfoque, palabras clave, formato y solo las *preguntas*; correos y teléfonos enmascarados; las respuestas literales no se guardan), resultado de **cada** regla de validación, diff de ediciones (añadidos, quitados, orden, cambios de modelo), alta/edición/aprobación y `trace_steps`.
- `backend/app/routers/agents.py` (todas con `get_project_context`):
  - `POST /agents/{article_id}/plan` — une `context` (o el de la última conversación `ready`; 409 si la conversación sigue abierta) y `answers`, `propose_plan` (falla cerrado: 422, o 503 si el LLM cae), validación y `check_rag_readiness`; **no ejecuta**. Endpoint asignado aquí (la spec no lo reparte).
  - `PUT /agents/{article_id}/plan/{plan_id}` — lista completa ordenada de agentes del catálogo + modelo opcional; revalida entero; nace una versión `proposed` y la anterior pasa a `superseded` con diff, quién y cuándo. Un plan inválido se guarda con sus motivos pero no es aprobable; una edición sin cambios o sobre un plan no vigente se rechaza (422/409).
  - `POST .../approve` — solo la persona autora o administradora con rol `admin`; el resto 403 (AC15). Guarda quién y cuándo; exige plan válido y RAG listo (409 si no). No equivale a aprobar la publicación.
  - `GET /agents/{article_id}/plan` (vigente) y `GET /agents/{article_id}/plan/explain` (traza: propuesta, ediciones, aprobación + todas las versiones).
- Retención: `RETENTION_AGENT_PLANS_DAYS` (90 días, no caduca con el artículo publicado) en `config.py`, `config.yaml`, `retention.py` y `docs/governance/data-retention.md`; `test_data_retention.py` incluye el conjunto.
- `backend/tests/test_planner_plans.py`: 7 tests (persistencia sin PII, edición/diff/superseded, aprobación 403/admin/409, RAG no listo, orden de la traza, fallo cerrado sin persistir, exigencia de proyecto).

### Definition of Done
- [x] **AC10** — la traza guarda contexto sin datos personales, modelo, plan, resultado de cada regla, preguntas, cada edición (diff, quién, cuándo) y quién aprobó y cuándo; se lee por `GET /agents/{article_id}/plan/explain`.
- [x] **AC15 (aprobación)** — solo autor/administrador (403 al resto) y se guarda quién y cuándo. La parte de ejecución por `plan_id` es T31.5 y no se toca.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_planner_plans.py tests/test_migrations.py tests/test_data_retention.py` (desde `backend/`) -> 60 passed.
- Suite completa (`--ignore` de `test_language_selector.py` y `test_traceability_abstention.py`, que fallan al montar por falta de `frontend/node_modules` en el worktree) -> 2210 passed, 38 skipped, 1 failed: `test_no_tracked_databases.py::test_a_fresh_dev_database_is_created_and_migrated` (WinError 32 al borrar el temporal en Windows, ajeno).

### Fuera de alcance / notas
- **Desviación declarada:** la traza se lee de `agent_plans` por `/plan/explain` con forma de pasos de `/explain`, y **no** se escribe en `agent_run_steps`: `group_executions` separa ejecuciones por `step_index == 0` y un paso de plan se contaría como una ejecución, pisando `scope=last` ("el texto actual") y la cadena de integridad. Unificarlo en `/explain` queda para decidir con T31.5/T31.7.
- No se toca la ejecución por `plan_id` (T31.5) ni el frontend (T31.7); el modelo por agente del plan se guarda pero aún no lo aplica el motor.
- El modelo recomendado (T31.6) es independiente: aquí el modelo es el del planificador y la elección manual por agente.
