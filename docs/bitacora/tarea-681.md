# Tarea #681 — T31.6 Modelo recomendado por agente según su perfil, con Revisor distinto del Redactor

## 2026-11-30 — Completada ✅

- **Rama:** `feat/681-modelo-por-agente`
- **PR:** ver enlace en la PR de esta rama -> `develop`
- **Spec/ADR:** `docs/specs/SPEC-043-agent-planner.md` (AC11); `SPEC-042` (`model_profile`); `SPEC-036` AC3
- **Dependencias:** #676 (T31.2) cerrada

### Dónde estaba el problema
El plan propuesto era solo una secuencia de agentes: no decía qué modelo instalado convenía a cada
uno, y nada impedía que Revisor y Redactor acabaran con el mismo modelo (SPEC-036 AC3).

### Qué se hizo y por qué
- `backend/app/platform/planner/recommend.py` (nuevo): `recommend_models(sequence, catalog,
  installed, review_pairs, rules)` devuelve una `AgentRecommendation` por agente (`recommended`,
  `no_model`, `no_candidate`, `distinct_unmet`) con motivo y aviso. Reglas de SPEC-042: `reasoning` y
  `writing` prefieren el de más parámetros que cabe; `light`, el más pequeño suficiente; `fits_partial`
  solo si nada cabe en GPU (con aviso). Los redactores se resuelven antes que sus revisores, y el
  revisor excluye el modelo del redactor al que revisa; si solo queda ese, **no se recomienda
  ninguno** y se explica. Sin agente ni modelo concretos en el código: los roles salen de los bucles
  de revisión de la plantilla (`pairs_from_loops(package.graph.loops)`) y el perfil, de `AgentEntry.model_profile`.
- `propose.py` (mínimo): `propose_plan(..., installed_models=None, review_pairs=())` y
  `PlanProposal.recommendations` / `model_recommendations` en `as_dict`. Sin modelos instalados no
  recomienda (campo vacío). `planner/__init__.py` reexporta lo nuevo.
- El planificador solo **recomienda**: no instala ni aplica; la cascada `resolve_agent_model` decide.
- `backend/tests/test_planner_recommend.py`: 8 tests.

### Contrato mínimo con SPEC-042 (aún Draft)
SPEC-042 no está implementada, así que se fija la interfaz de lectura sin importarla:
`InstalledModel(name, params_b, fit)` con `fit` in `fits_gpu | fits_partial | fits_cpu |
does_not_fit | None` (desconocido se admite) y `model_profile` por agente vía `AgentEntry`
(ya existente en el catálogo, T31.1). Cuando exista el inventario de SPEC-042 bastará un adaptador a
`InstalledModel`; las reglas por perfil (`ProfileRule`) pueden sustituirse por las del proyecto.
Pendiente de otras tareas: cablear el inventario real y los `review_pairs` en el endpoint (T31.4/T31.7).

### Definition of Done
- [x] **AC11** — cada agente con `model_profile` lleva modelo recomendado entre los instalados que
  cumplen su perfil; el Revisor nunca coincide con el Redactor; sin candidato adecuado se dice
  (`no_candidate` / `distinct_unmet`) en vez de elegir uno que no cumple.

### Verificación
- `cd backend && DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_planner_recommend.py tests/test_planner_propose.py` -> 26 passed.
- Suite completa (`python -m pytest -q`): 2215 passed, 38 skipped, 1 failed, 7 errors. El fallo es `test_no_tracked_databases` (WinError 32, Windows) y los errores son de teardown de `test_language_selector` / `test_traceability_abstention` (sin `node_modules` en el worktree); ninguno guarda relación con este cambio.

### Notas
- El caso del 2026-11-26 (`qwen2.5:7b-instruct` / `qwen3.5:9b`) es solo dato del test.
