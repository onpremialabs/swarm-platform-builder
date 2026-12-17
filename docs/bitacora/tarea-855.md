# Tarea #855 — T34.4: tabla determinista de estado de implementación

## 2026-12-17 05:10 — Completada

- **Rama:** `feat/855-tabla-estado-implementacion`
- **PR:** contra `develop`, con `Closes #855`
- **Spec/ADR:** SPEC-046 (AC7); ADR-0011; épica #851
- **Dependencias:** #853 (cerrada, PR #872)

### Dónde estaba el problema
T34.2 deja la lista de componentes (`name`, `status`) en el artículo y en `AgentState.components`,
pero nadie la usaba: ni el Redactor, ni el Revisor, ni el manuscrito.

### Qué se hizo y por qué
- `platform/component_status.py` (nuevo): `render_table` (Markdown, sin LLM, es/en, `|` escapado),
  `insert_table` (antes de la lista de referencias o al final; idempotente, sustituye una tabla
  igual escrita por el modelo), `prompt_block` y `normalize`. No nombra ningún tipo.
- `adapters/redactor.py`: añade el bloque con la lista al contexto del prompt y, al final del
  paso, inserta la tabla en `draft_text` y vuelve a leer las citas para que el hash corresponda al
  texto compuesto (3 líneas de lógica).
- `adapters/revisor.py`: el prompt recibe la lista y la instrucción de señalar un componente
  `planned` presentado como hecho.
- SPEC-046 §4: nota de la tabla de estado y sus decisiones.
- `tests/test_component_status.py` (10 casos).

Decisiones que la spec no fijaba:
- El título de la tabla va en negrita, no como cabecera, para no entrar en las reglas de
  estructura/secciones fuera de su sitio del tipo (T34.3).
- La tabla se compone al terminar el Redactor (el Revisor la ve en el borrador); el Redactor y el
  Revisor reciben la lista, no la tabla, y al Redactor se le pide no escribirla.
- «Planificado por defecto» en `design_proposal` ya lo cumple `RunComponent` (T34.2); aquí un
  estado desconocido se normaliza a `planned`.
- Sin lista, ningún tipo genera tabla ni bloque.

### Definition of Done
- [x] AC7 — la tabla sale de la lista sin LLM (test que falla si se llama al LLM), el Redactor y
  el Revisor reciben la lista, `design_proposal` hereda el `planned` por defecto de T34.2 y sin
  lista no hay tabla. La métrica EDD `component_status` y el dataset de regresión (AC11) no son de
  esta tarea.

### Verificación
- `tests/test_component_status.py` + redactor + revisor + `test_paper_type_run.py` → 148 pasan
- Suite completa (`DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -X utf8 -m pytest -q -p no:warnings`,
  backend/, Windows, 23 min) → 3368 pasan, 39 saltados, 7 fallos: los 7 conocidos de
  `tarea-853.md` (lints de frontend, `gate.test.mjs` con CRLF, base de desarrollo en Windows)
- `python scripts/validate_specs.py` → specs válidas
- `python scripts/check_i18n.py` → paridad correcta, sin literales nuevos
- `python -X utf8 -m evals.agent_behavior.gate` → ninguna métrica bajo su umbral (replay: no
  evalúa al modelo)
- Frontend sin cambios: no se ejecutaron los builds. Sin prueba manual ni en `live`.

### Fuera de alcance / notas
- El editor de componentes en la interfaz es de T34.5; solo se declaran por API.
- Conflicto probable con la PR #874 (T34.3) en `redactor.py` y `revisor.py` (mismas zonas de
  prompt/retorno) y SPEC-046 §4.
