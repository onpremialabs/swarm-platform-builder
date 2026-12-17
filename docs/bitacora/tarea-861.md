# Tarea #861 — T34.6 Perfiles, prompts y datasets EDD de los dos tipos nuevos

## 2026-12-17 10:10 — Completada ✅

- **Rama:** `feat/861-perfiles-prompts-edd`
- **PR:** ver la PR de la rama → `develop` (`Closes #861`)
- **Spec/ADR:** SPEC-046 (AC4, AC5, AC11, AC19, AC20); SPEC-014 / ADR-0006 (harness EDD)
- **Dependencias:** #854 (T34.3), #855 (T34.4), #857 (T34.10), resueltas y mergeadas en `develop`

### Dónde estaba el problema
- `backend/app/platform/paper_type_rules.py:review_frame` solo decía al Revisor las secciones del
  tipo; `review_criteria` de `template.yaml` se cargaba y validaba pero **nadie la leía** (AC19).
- Los perfiles `redactor.agent.md` y `revisor.agent.md` hablaban solo de IMRaD.
- No había datasets ni métrica EDD de los tipos nuevos (AC11), y el gate solo sabía evaluar «un
  agente = un dataset golden» con la clave igual al nombre del agente.

### Qué se hizo y por qué
- `paper_type_rules.review_frame`: añade los criterios del tipo (`review_criteria`) y, si el tipo
  prohíbe resultados, «do not score results» y no penalizar su ausencia (AC19). Sin tipo o con el
  por defecto no cambia nada (AC3).
- `projects/paper-cientifico/template.yaml`: solo el comentario (los criterios ya cubrían los
  cuatro puntos de AC19; no se cambió ningún dato).
- `agents/redactor.agent.md` y `agents/revisor.agent.md`: sección «Tipos de paper» (secciones y
  orden de cada tipo, sin resultados, origen `literature`/`author`, `planned` nunca como
  disponible, «no declarada», resumen solo resume; el Revisor no puntúa resultados y contrasta la
  tabla de estado). El bloque del prompt del Redactor (`_type_block`) ya cubría AC4/AC5/AC20 desde
  T34.3/T34.4/T34.10 (con tests en `test_paper_type_behaviour.py`); aquí se alinean los perfiles.
- `evals/agent_behavior/metrics/paper_type_conformance.py` (nueva, determinista, sin LLM): secciones
  del tipo en orden y con los títulos de `template.yaml` (es/en), ninguna prohibida, ningún
  componente `planned` descrito como disponible, «Disponibilidad» «no declarada» sin datos.
- Datasets (`handwritten`): `propuesta-diseno-golden|regressions` y
  `descripcion-sistema-golden|regressions`. Las regresiones fallan a propósito: sección de
  resultados (es y en), secciones desordenadas o ausentes, componente `planned` como disponible o
  «operativo», y «Disponibilidad» inventada.
- `gate.py`: campo opcional `agent:` en cada entrada de `thresholds.yaml` (la clave nombra la
  entrada; `agent` al agente evaluado). `thresholds.yaml`: entradas `propuesta-diseno` y
  `descripcion-sistema` con `agent: redactor`. `enforce` sigue en `false`; el check no es obligatorio.
- `.github/workflows/edd-gate.yml`: añade `paper_type_rules.py` a los paths (fija el prompt del
  Revisor). `evals/agent_behavior/README.md`: datasets y métrica documentados.
- `tests/test_edd_paper_types.py` (31 tests): golden pasa, cada regresión falla por su motivo, el
  gate vigila los dos tipos, comportamiento de la métrica, rúbrica del Revisor por tipo y perfiles.

### Definition of Done
- [x] **AC4** — el Redactor pide las secciones de `design_proposal` en orden y sin resultados
  (`_type_block`, tests previos) y el golden las cumple; `paper_type_conformance` lo comprueba.
- [x] **AC5** — igual para `system_description`.
- [x] **AC11** — `golden` pasa y `regressions` falla (propuesta con «Resultados»/«Results»;
  componente `planned` descrito como disponible) → `python -m evals.agent_behavior.gate`.
- [x] **AC19** — el prompt del Revisor lleva los criterios del tipo y «do not score results»
  (tests unitarios del prompt por tipo).
- [x] **AC20** — perfiles y `_type_block` por origen de sección; «no declarada»; sin descripción ni
  propuesta no se lanza (T34.10, test existente `test_ac20_sin_descripcion...`).

### Verificación
- `python -m pytest tests/test_edd_paper_types.py -q` → 31 passed.
- `python -m pytest -q -k "edd or paper_type or profile or perfil or template or seed or i18n or revisor or redactor or project_paper"` → 876 passed, 2 skipped.
- `python -m evals.agent_behavior.gate` → ninguna métrica bajo su umbral (modo aviso).
- `python scripts/validate_specs.py` → OK.
- Suite completa (`python -m pytest -q`, 16 min) → 3612 passed, 39 skipped, 2 failed, 7 errors, todos ajenos
  al cambio: `test_frontend_gate::...con_node` y `test_no_tracked_databases` (fallos conocidos de
  `tarea-853.md`) y 7 errores de `test_language_selector` / `test_traceability_abstention`, que
  compilan un banco Vite y no encuentran `@vitejs/plugin-react` porque el worktree no tiene
  `node_modules` (entorno, no código). La CI los cubre.

### Fuera de alcance / notas — lo que NO se verificó
- **Nada de esto se ha probado con un LLM real.** Los datasets son `handwritten` y se corren en
  `replay`: un verde dice que la métrica detecta esos fallos, no que llama3.2 o Claude redacten
  una propuesta sin resultados ni que el Revisor puntúe bien con la rúbrica nueva. Falta grabar
  `--mode live` y pasar la `provenance` a `recorded`.
- Los prompts del Revisor y del Redactor se probaron como texto, no por su efecto en un modelo.
- La detección de «`planned` descrito como disponible» es léxica (ver la docstring de la métrica):
  falsos negativos con paráfrasis y posibles falsos positivos con negaciones no reconocidas.
- No se añadió dataset del Revisor por tipo (solo pruebas unitarias del prompt, como pide el plan
  de pruebas de AC19); queda como siguiente paso cuando haya salidas reales.
- No hay cambios de esquema, SQL ni datos nuevos: `data-retention.md` no aplica.
