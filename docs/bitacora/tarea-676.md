# Tarea #676 — T31.2 Planificador LLM: propuesta con esquema JSON, reintento único con el motivo y fallo cerrado

## 2026-11-30 13:56 — Completada ✅

- **Rama:** `feat/676-planificador-llm`
- **PR:** ver enlace en la PR de esta rama → `develop`
- **Spec/ADR:** `docs/specs/SPEC-043-agent-planner.md` (AC1, AC3, AC12)
- **Dependencias:** #675 (T31.1, catálogo y validación) — cerrada/mergeada en `develop`

### Dónde estaba el problema
T31.1 dejó el catálogo cerrado y `validate_plan`, pero nada pedía un plan al LLM ni
decidía qué hacer cuando el LLM propone uno inválido o no responde.

### Qué se hizo y por qué
- `backend/app/platform/planner/propose.py`: `propose_plan(catalog, article, ...)`.
  - Llama a `call_llm` con un prompt que lista **solo** el catálogo de la plantilla, el
    artículo (título, enfoque, palabras clave, si hay cuerpo) y un esquema JSON
    (`agents[{name, reason}]`, `rationale`). Modelo y temperatura por la cascada
    `resolve_agent_model` / `resolve_agent_temperature` (agente `planner`); sin ajuste se usa
    0.1. El recorte al rango del proveedor lo hace `call_llm` (`_clamp_temperature`).
  - Valida lo recibido (JSON, esquema, motivo por agente) y después con `validate_plan` (T31.1).
  - Plan inválido → **un único reintento** con los motivos por código de regla en el prompt.
    Segundo fallo → `PlanProposalError` con el motivo por regla; **no** hay secuencia por defecto.
  - LLM caído/sin respuesta → `PlanProposalError` (`llm_unavailable`) sin reintentar: se falla
    cerrado, como el Revisor (SPEC-036 AC2).
  - Devuelve `PlanProposal` (pasos con motivo, rationale, modelo, intentos). No ejecuta nada.
- `planner/__init__.py` exporta la nueva API.
- `backend/tests/test_planner_propose.py`: 15 casos con LLM simulado.

### Definition of Done
- [x] **AC1** — el plan sale solo de agentes del catálogo (validado con `validate_plan`) y cada
  agente lleva su motivo; no se ejecuta nada. La **persistencia ligada al artículo** es de
  T31.4 (`agent_plans`) y el endpoint de T31.4/T31.5; esta tarea entrega la propuesta.
- [x] **AC3** — un reintento exacto con el motivo en el prompt; segundo fallo → error con
  motivo por regla, sin plan por defecto. (Editar el plan a mano y revalidarlo entero es de
  la API de edición, tarea posterior; `validate_plan` ya sirve para ello.)
- [x] **AC12** — LLM sin respuesta o JSON no válido → falla cerrado con el motivo, sin plan inventado.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_planner_propose.py tests/test_planner_catalog_validate.py` (desde `backend/`) → 31 passed.
- Suite completa `python -m pytest -q` (desde `backend/`) -> 2145 passed, 38 skipped, 1 failed, 7 errors. Todos son `PermissionError` de Windows al borrar directorios temporales con SQLite bloqueado (`test_no_tracked_databases.py::test_a_fresh_dev_database_is_created_and_migrated` y los de teardown de `test_traceability_abstention.py`, mismo patron que en la bitacora #675); no tocan planner ni esquema. Reproducidos aislados: los tests de abstencion pasan su logica (12 passed) y solo erran en el teardown.

### Fuera de alcance / notas
- Endpoints, persistencia, comprobación de RAG, modelo recomendado y UI: tareas T31.3–T31.7.
- Un fallo del LLM no se reintenta (el dispatcher ya reintenta timeouts); solo los planes
  inválidos consumen el reintento.
