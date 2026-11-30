# Tarea #682 — T31.7 Pantalla «Plan de redacción»: chat de contexto, plan, estado del RAG, edición y aprobación (es/en)

## 2026-11-30 — Completada ✅

- **Rama:** `feat/682-pantalla-plan-redaccion`
- **PR:** ver PR contra `develop` (`Closes #682`)
- **Spec/ADR:** `docs/specs/SPEC-043-agent-planner.md` (§4 «Frontend»; AC1, AC6, AC9); SPEC-032 (aprobación de la publicación), SPEC-041 (i18n)
- **Dependencias:** #680 (T31.5) y #678 (T31.9) resueltas (y #679, T31.4, de la que cuelgan los endpoints del plan).

### Dónde estaba el problema
El backend de la épica E31 ya tenía el agente de contexto, el planificador, la persistencia/aprobación del plan y la ejecución por `plan_id`, pero no había pantalla: nadie podía conversar el contexto, ver ni editar el plan, ver qué le falta al RAG, aprobarlo o lanzarlo desde la interfaz.

### Qué se hizo y por qué
- `frontend/src/platform/pages/PlanPage.jsx` (nueva, ruta `/dashboard/articles/:id/plan`), en `platform/`:
  - **Chat de contexto** (`POST /context/turns`): mensajes, estado `open|ready|failed`, turnos usados/tope, caducidad (con aviso y bloqueo al caducar), el contexto validado cuando está `ready` (con «descartado por la persona» para lo descartado) y «empezar de nuevo» (`restart`).
  - **Plan** (`POST/GET/PUT /plan`): proponer, quitar, reordenar, añadir agentes del catálogo y cambiar el modelo por agente (lista de `GET /agents/models`); el guardado crea la versión nueva y muestra las reglas fallidas por regla y los avisos; muestra `model_recommendations` de cada agente si el plan las trae.
  - **Estado del RAG**: fuentes y fragmentos frente al mínimo, mensajes, la acción que lo resuelve (enlace a Documentos) y «volver a comprobar».
  - **Aprobar** (`POST .../approve`; solo con el plan guardado y `ready_to_launch`; el 403 de quien no es autora/administradora se explica) y **lanzar** con `plan_id`; el 409 con `reasons` se enseña **por regla** en la pantalla del plan.
  - **Traza** («Por qué este plan»): composición en el cliente (`plansApi.getTrace`) de `GET /plan/explain` y `GET /explain?scope=last`, ordenada por fecha. **No se escribe en `agent_run_steps`** (decisión de la bitácora 680: `group_executions` separa ejecuciones por `step_index == 0`).
- `planModel.js` (lógica pura: editar el borrador, `isDirty`, `ragSummary`, `conversationView`, `describeApiError`, `composeTrace`), `api/plans.js` (cliente), `planRoutes.js` (registro nuevo, como `setRunTarget`): el builder no importa de `projects/`; el proyecto registra en `main.jsx` `setPlanRoutes(PLAN_ROUTES)` (rutas de ejecución y ficha). Los agentes salen de `agentCatalog`.
- Proyecto: `App.jsx` (ruta), botón «Plan de redacción» en la ficha del artículo (solo autoría) y `ExecutionPage.jsx`: si llega `planId` envía `plan_id` en el `run`; ante un 409 con `reasons` vuelve a la pantalla del plan con los motivos. El lanzamiento por plan es sin pausas (T31.5): el servidor no abre `await_decision` y el artículo queda `in_review` con informe de compuerta.
- i18n: bloque `plan.*` en `platform/i18n/{es,en}.json` (paridad de claves y variables) y `detail.writingPlan` en el catálogo del proyecto. Sin literales nuevos en `.jsx`; la deuda del baseline no sube (2).

### Definition of Done
- [x] **AC1** — se pide el plan desde la pantalla (`POST /plan`): secuencia solo del catálogo de la plantilla, con el motivo de cada agente, persistida sin ejecutar nada; los agentes que se pueden añadir son los del catálogo del proyecto y el backend revalida entero.
- [x] **AC6** — el agente de contexto pregunta lo que falta en el chat; «Proponer plan» no se habilita hasta `ready` (contexto que cumple el esquema o descarte explícito); `failed`/caducada/tope se muestran y bloquean el envío.
- [x] **AC9** — tras lanzar, la ejecución llega a `in_review` con su informe de compuerta (T31.5) y la ficha del artículo conserva las acciones de designar revisor/aprobar con las reglas de SPEC-032; la pantalla avisa de que aprobar el plan no aprueba la publicación.
- [x] i18n es/en con paridad; verificación de ambos builds.

### Verificación
- `python scripts/check_i18n.py` -> OK (paridad; sin literales nuevos; deuda 2, sin cambios).
- `python scripts/check_async_states.py`, `python scripts/check_design_tokens.py` -> OK.
- `npm run build` y `npm run build:public` (desde `frontend/`) -> OK.
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_plan_screen.py tests/test_i18n_checks.py tests/test_frontend_layers.py tests/test_platform_i18n_keys.py tests/test_frontend_i18n.py tests/test_language_selector.py tests/test_traceability_abstention.py tests/test_stream_pages_abstention.py` (desde `backend/`) -> 58 passed.
- No hay tests de componente en el repo (ni jsdom/vitest). En su lugar: `frontend/src/platform/planModel.test.mjs` (`node --test`, lanzado por `tests/test_plan_screen.py`) cubre la lógica de la pantalla, y `test_plan_screen.py` comprueba el cableado (ruta, registro, contratos reales de los endpoints, `plan_id` y el 409). El `node_modules` del worktree es una junction al del checkout principal (ignorada por git).

### Fuera de alcance / notas
- **No se probó en navegador**: el flujo completo necesita LLM, Qdrant y datos; el comportamiento se cubrió con los tests anteriores y los dos builds. Conviene una pasada manual con `dev-local.cmd`.
- La conversación de contexto no tiene endpoint de lectura: tras recargar, el chat empieza vacío (el contexto `ready` sigue usándose en `POST /plan`); si ya hay plan, se da el contexto por hecho.
- `model_recommendations` no se persiste en el plan (`plan_json` no las guarda; `POST /plan` no pasa modelos instalados): la pantalla las muestra si aparecen en `plan.plan.model_recommendations`, hoy no llegan. Pendiente de backend.
- No existe endpoint de catálogo del planificador: los agentes añadibles salen del registro `agentCatalog` del frontend; el backend rechaza lo que no esté en la plantilla.
- Los motivos de reglas, acciones de RAG y mensajes de validación vienen del backend en español; no se traducen en esta tarea.
