# Tarea #680 — T31.5 Ejecutar por plan_id: la secuencia del plan manda y la ejecución es ininterrumpida hasta el Publicador

## 2026-11-30 16:00 — Completada ✅

- **Rama:** `feat/680-ejecutar-por-plan`
- **PR:** ver PR contra `develop` (`Closes #680`)
- **Spec/ADR:** `docs/specs/SPEC-043-agent-planner.md` (AC7, AC8, AC9, AC15); SPEC-036 AC9 y SPEC-032 (aprobación humana de la publicación)
- **Dependencias:** #679 (T31.4) resuelta.

### Dónde estaba el problema
`POST /agents/{id}/run` solo conocía `flow_sequence` del cliente: un plan aprobado (T31.4) no se podía ejecutar, y el motor no aplicaba los modelos del plan. Además T31.4 dejó dos deudas: la aprobación usó la validación y el RAG guardados al proponer/editar (sin recomprobar), y el modelo por agente se guardaba sin que nadie lo aplicara.

### Qué se hizo y por qué
- `AgentRunRequest` (`app/models/agent_run.py`): `plan_id` opcional; `flow_sequence` deja de ser obligatoria (el endpoint exige una de las dos: 422 si falta ambas). Sin `plan_id` el comportamiento es el de siempre.
- `app/platform/planner/launch.py` (nuevo; no nombra agentes): `require_approved`, `plan_sequence`, `plan_models`, `denial_reasons` (motivos **por regla**), `apply_plan_models`, `ignored_sequence_note`, `record_launch`.
- `app/routers/agents.py`, `_resolver_plan_a_lanzar` + `run_agent_pipeline`:
  - **AC7**: con `plan_id` la secuencia sale del plan `approved` del artículo y del proyecto de la cabecera `X-Project-Id` (que debe ser el del artículo; si no, 404). Si el cliente manda otra `flow_sequence` se ignora con `logger.warning`, evento de log en la ejecución, línea en el log del pipeline y entrada en la traza del plan. Un plan `proposed`/`superseded` da 409.
  - **Heredado 1 (revalidar al lanzar)**: al lanzar (no al reanudar, que continúa algo ya autorizado) se ejecuta `validate_plan` contra el catálogo actual y `check_rag_readiness` de nuevo; si falla, 409 con `reasons: [{rule, message, ...}]` (`unknown_agent`, `wrong_order`, `rag_readiness`, ...) y el intento denegado queda registrado.
  - **Heredado 2 (modelo)**: los modelos del plan entran en `agent_settings[agente]["model"]` **antes** de que los perfiles rellenen lo que falta, es decir como ajuste de la ejecución, primer escalón de `resolve_agent_model`; la cascada (y su guarda de espacio de nombres del proveedor) sigue intacta, y el resto de ajustes del cliente (temperatura...) se respeta.
- **AC8** (`use_cases.py`, `AgentState`): `plan_id` y `unattended` viajan en el estado; con `unattended` el wrapper de nodo no inyecta `_request_decision`, así que el Revisor cae en su rama «sin canal» (`hitl.origin = no_channel`) y no se emite `await_decision`. El bucle Revisor→Redactor sigue por umbral y vueltas y, agotadas, `_halt_for_human_review` deja `requires_human_review` (SPEC-036 AC9). Un fallo detiene con `done_error` (error y `can_resume`) y se reanuda con `resume=true` + `plan_id` desde el checkpoint, sin rehacer lo hecho.
- **AC9 / AC15**: no hizo falta código nuevo: el Publicador deja `in_review` con informe de compuerta, la persona autora designa revisor (`assign-reviewer`) y `approval_denial` (SPEC-032) impide que quien lanzó apruebe su propio artículo. Aprobar el plan no publica: el test lo comprueba de extremo a extremo.
- **Traza** (migración `0014_agent_plan_launches`, siguiente a 0013): columna `agent_plans.launches` (JSON, `[]` por defecto) con cada intento —quién, cuándo, `launched|denied`, secuencia ejecutada, modelos, secuencia del cliente ignorada, motivos—. `plan_as_dict` la expone y `trace_steps` emite pasos `launch` en `/plan/explain`. `docs/governance/data-retention.md` actualizado (misma fila y ventana `agent_plans`, sin tabla nueva).
- **Enlace ejecución↔plan**: el `plan_id` va en `agent_runs.input_payload` (JSON ya existente, sin migración) de cada paso de la ejecución.

### Decisión: ¿unificar con `/explain`?
**No se escribe en `agent_run_steps`.** `group_executions` separa ejecuciones por `step_index == 0`: un paso de plan (o de lanzamiento) se contaría como una ejecución y pisaría `scope=last` y la cadena de integridad. La traza del plan se queda en `agent_plans` y se lee en `/plan/explain`; `agent_runs.input_payload.plan_id` es el enlace para que `/explain` (o T31.7) pueda mostrar de qué plan viene cada ejecución sin tocar esa lógica. Unificar las dos lecturas en una sola respuesta queda como decisión de T31.7 (frontend), por composición en la API, no por escritura en `agent_run_steps`.

### Definition of Done
- [x] **AC7** — con `plan_id` se ejecuta la secuencia del plan aprobado; la del cliente se ignora con aviso en log y traza (`test_con_plan_la_secuencia_es_la_del_plan_y_la_del_cliente_se_ignora`, `test_la_traza_del_plan_recoge_los_lanzamientos`).
- [x] **AC8** — sin pausa humana, bucle hasta agotar vueltas y luego `requires_human_review`; fallo con error y motivo, reanudable (`test_por_plan_no_se_abre_ninguna_pausa...`, `test_un_fallo_detiene_con_error_y_motivo_y_se_reanuda`). Paridad `adapters`/`capabilities` (`test_por_plan_ambos_motores_dan_el_mismo_estado`).
- [x] **AC9** — termina `in_review` con informe de compuerta; la autora no aprueba, designa revisor y este publica (`test_plan_aprobado_deja_in_review_con_informe_y_solo_otra_persona_publica`).
- [x] **AC15** — aprobar el plan no aprueba la publicación (mismo test: tras ejecutar, `published_at`/`approved_by` vacíos); la aprobación del plan por autora/administradora sigue en T31.4.
- [x] Heredados de T31.4: revalidación y RAG al lanzar con motivo por regla; modelos del plan por la cascada (`test_al_lanzar_se_revalida...`, `test_al_lanzar_se_vuelve_a_comprobar_el_rag`, `test_el_modelo_del_plan_...`).

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_planner_launch.py` (desde `backend/`) -> 19 passed.
- Suite completa (`python -m pytest -q`, desde `backend/`) -> 2257 passed, 38 skipped, 1 failed: `test_no_tracked_databases.py::test_a_fresh_dev_database_is_created_and_migrated` (WinError 32 al borrar el temporal en Windows, ajeno). Se enlazó `frontend/node_modules` del checkout principal al worktree con una junction (ignorada por git) y `test_language_selector` y `test_traceability_abstention` se ejecutaron y pasan.

### Fuera de alcance / notas
- Frontend (T31.7) no se toca. Reanudar con plan no revalida ni recomprueba el RAG (continúa una ejecución ya autorizada) pero sí exige el plan `approved`.
- `FLOW_RULES_ENFORCE=false` (modo relajado de dependencias) no aplica a la ejecución por plan: el plan se valida siempre con las reglas completas.
