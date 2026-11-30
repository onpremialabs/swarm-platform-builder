# Tarea #683 — T31.8 Datasets EDD del planificador (golden y regresiones) con provenance declarada

## 2026-11-30 15:30 — Completada ✅

- **Rama:** `feat/683-edd-planificador`
- **PR:** ver enlace en la PR abierta contra `develop` (`Closes #683`)
- **Spec/ADR:** SPEC-043 (AC13), SPEC-014 / ADR-0006 (harness EDD)
- **Dependencias:** #676 (planificador: catálogo, validación y propuesta), ya en `develop`.

### Dónde estaba el problema
El harness EDD (`backend/evals/agent_behavior/`) solo conocía a los agentes del pipeline
(investigador, redactor, revisor, formateador). El planificador (`app/platform/planner/`)
no es un nodo del grafo y su salida es un plan, no un texto, así que no había dataset,
métrica ni proveedor `live` que lo evaluara, ni umbral en el gate.

### Qué se hizo y por qué
- `metrics/planner.py` (nuevo, registrado en `metrics/__init__.py`): `plan_validity` reutiliza
  `validate_plan` del planificador (sin segundo validador) y `plan_minimality` compara contra
  `expect.expected_sequence`. Dos métricas porque un plan inflado es válido y solo la segunda lo caza.
- `providers.py`: `PlannerProvider` para `--mode live`; llama a `propose_plan` real y serializa el plan
  con la forma del JSON del modelo. Si falla cerrado, la salida queda vacía y el caso falla (no se salta).
  `replay` no cambia. `runner.py`: el agente `planificador` resuelve el modelo con el nombre interno `planner`
  (único cambio del runner).
- `datasets/planificador-golden.jsonl` (3 casos: sin cuerpo, con cuerpo, republicación) y
  `datasets/planificador-regressions.jsonl` (omite Publicador, agente inexistente, sin redactor sin cuerpo
  previo, y plan inflado). Ambos `provenance: handwritten`; el informe ya avisa de ello y del modo `replay`.
- `thresholds.yaml`: entrada `planificador` (ambas métricas min 100, baseline 100). `enforce` sigue en `false`.
- `.github/workflows/edd-gate.yml`: se vigila `backend/app/platform/planner/**`.
- `README.md` del harness: datasets y métricas nuevas. `tests/test_edd_planner.py`: tests nuevos.

### Definition of Done
- [x] **AC13** — dataset golden (plan válido y mínimo por caso) y de regresiones (omite Publicador, agente
  inexistente, omite redactor sin cuerpo previo), con `provenance` declarada — ver datasets y
  `test_edd_planner.py`.

### Verificación
- `python -m evals.agent_behavior.runner --dataset planificador-golden --mode replay` → 3/3, ambas métricas 100.
- `python -m evals.agent_behavior.runner --dataset planificador-regressions --mode replay` → 0/4 (falla a propósito, exit 1),
  cada caso por la regla esperada.
- `python -m evals.agent_behavior.gate` → sin métricas bajo umbral, incluida `planificador`.
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q` (backend) → 2213 passed, 38 skipped, 1 failed (`test_no_tracked_databases`, WinError 32 en Windows) y 7 errores de teardown (`test_language_selector`, `test_traceability_abstention`: sin node_modules en el worktree); todos ajenos y previos.

### Fuera de alcance / notas
- Regrabar el golden con `--mode live` y pasarlo a `recorded` queda pendiente (como el resto de golden).
- En Windows hay que usar `PYTHONIOENCODING=utf-8` para imprimir el informe (emojis); es previo a esta tarea.
