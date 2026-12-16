# Tarea #853 — T34.2: migración, API y estado del pipeline para el tipo y los componentes

## 2026-12-16 18:40 — Completada (AC8 y AC22 solo en su parte de backend)

- **Rama:** `feat/853-paper-type-api-estado`
- **PR:** contra `develop`, con `Closes #853`
- **Spec/ADR:** SPEC-046 (AC2, AC3, AC8, AC13, AC22); ADR-0011; épica #851
- **Dependencias:** #852 (cerrada, PR #862)

### Dónde estaba el problema
La plantilla declaraba `paper_types` (T34.1) pero la ejecución no los conocía: ni el artículo, ni
`AgentRunRequest` (`app/models/agent_run.py`), ni `AgentState`, ni `run_agent_pipeline`
(`app/routers/agents.py`).

### Qué se hizo y por qué
- `alembic/versions/0023_article_paper_type.py` y `models/article.py`: `paper_type`,
  `run_description` y `components`, nulas. `ArticleResponse` expone `paper_type`.
- `models/agent_run.py`: `paper_type` y `components` en la petición (máximo 50; nombres de 1 a 200
  caracteres; estado `implemented` o `planned`, por defecto `planned`).
- `platform/paper_run.py` (nuevo): decide con qué corre la ejecución y qué se guarda. No nombra
  tipos ni agentes: el redactor es `writer_agents` del catálogo del proyecto.
- `routers/agents.py`: valida antes de tocar nada (también antes de registrar el lanzamiento de un
  plan); guarda solo si no es reanudación y pasa los valores al orquestador.
- `entities.py`, `use_cases.py`, `explainability.py`: el tipo y los componentes viajan en el estado;
  el tipo queda en `agent_runs.input_payload` y en `agent_run_steps.params`.
- `paper_types.py` y `template.yaml`: clave opcional `requires_components`, puesta en
  `system_description`, para no nombrar el tipo en el código.
- `publication_gate/service.py`: el informe guarda el tipo y deja de estar vigente si el artículo
  cambia de tipo. Sin esto, si la reejecución fallaba, el informe del tipo anterior seguía
  aprobando el mismo texto.
- SPEC-046 §4, `data-retention.md` y el comentario de la plantilla.

Decisiones que la spec no fijaba (quedan anotadas en SPEC-046 §4):
- Elegir el tipo por defecto guarda `NULL`.
- Sin `components` en la petición se conserva la lista guardada; `[]` la vacía.
- Una reanudación usa lo guardado; pedir otro tipo da 409.
- La descripción guardada solo se recupera con un tipo distinto del por defecto. Una descripción
  vacía no borra la guardada.
- Al cambiar de tipo, `published`, `approved` e `in_review` vuelven a `draft`.
- En un proyecto sin `paper_types`, cualquier `paper_type` da 422.

### Definition of Done
- [x] AC2 — el tipo se guarda en el artículo y en la traza; reejecución y reanudación usan el mismo
  (hay test con checkpoint real). El **selector del modal** es de T34.5: hoy solo se elige por API.
- [x] AC3 — sin tipo, el pipeline recibe lo mismo que antes. Las sub-preguntas y la compuerta no
  leen el tipo todavía; hay que volver a comprobarlo en T34.3 (#854).
- [ ] AC8 — **parcial**: la API responde 422 `components_required` y no corre ningún agente. Pedir
  la lista **en la interfaz** antes de lanzar es de T34.5.
- [x] AC13 — editar no cambia el tipo; reejecutar con otro anula la aprobación; sin redactor, 409
  (también con `plan_id`).
- [ ] AC22 — **parcial**: 422 para tipo no declarado, más de 50 componentes o nombre de más de 200
  caracteres. El aviso de **más de 20 tablas o 2 000 celdas no está**: las tablas no existen hasta
  T34.8.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -X utf8 -m pytest -q -p no:warnings` (backend/, Windows) → 3358 pasan, 39 saltados, 7 fallos. Los mismos 7 fallan en un worktree limpio de `origin/develop` (lints de frontend, `gate.test.mjs` con CRLF y la base de desarrollo en Windows); ninguno toca este cambio
- `tests/test_paper_type_run.py` junto con tipos, migraciones, planes y reglas de flujo → 128 pasan
- `python scripts/validate_specs.py` → specs válidas
- `python -m evals.agent_behavior.gate` → ninguna métrica bajo su umbral (replay: no evalúa al modelo)
- Frontend sin cambios: no se ejecutó `npm run build`. Sin prueba manual ni en `live`; la migración se probó en SQLite, no en PostgreSQL.

### Fuera de alcance / notas
- Las secciones, sub-preguntas, instrucciones y compuerta **no cambian según el tipo** (T34.3):
  hasta entonces, un artículo marcado como propuesta se redacta como IMRaD.
- El esquema libre (`article_outline`) no se toca (T34.3).
- La tabla de estado y la entrada de componentes al Redactor y al Revisor son de T34.4.
