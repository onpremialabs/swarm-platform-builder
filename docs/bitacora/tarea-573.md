# Tarea #573 — T27.6 Proyecto Paper científico con agentes, guías y flujo precargado en el Flow Designer

## 2026-12-01 11:10 — Completada (con limitaciones de alcance declaradas)

- **Rama:** `feat/573-proyecto-paper-cientifico`
- **PR:** ver la PR de esta rama → `develop` (`Closes #573`)
- **Spec/ADR:** SPEC-039 (AC7) · SPEC-013 (T8.4, plantillas en filesystem) · SPEC-033 (brief; **no implementado**)
- **Dependencias:** ninguna

### Dónde estaba el problema
Solo existía una plantilla de proyecto (`backend/projects/publicaciones/`) y `ProjectUseCaseType` no tenía una opción de paper. `seed_agents_for_project` solo sabía sembrar la revista y `POST /projects` no guardaba ningún flujo, así que el Flow Designer de un proyecto nuevo nacía vacío.

### Qué se hizo y por qué
- `backend/projects/paper-cientifico/template.yaml` + `agents/*.agent.md` (5 perfiles propios, orientados a manuscrito: revisión de literatura, IMRaD, revisión por pares contra guía, estilo bibliográfico, publicación). Mismos nombres de agente, adaptadores y capacidades que la revista (el registro global de agentes del motor es por nombre; un test lo garantiza). Secuencia y bucle de revisión **en el YAML**.
- `reporting_guides:` en la plantilla (CONSORT 2010, PRISMA 2020, STROBE): nombre, tipo de estudio, enlace oficial y estructura por secciones. **No se transcribe ningún ítem.** Validación al cargar en `app/platform/projects/guides.py` (`parse_guides`; agente destino inexistente = `TemplateError`). `ProjectPackage.reporting_guides` en `loader.py`.
- `agents_seed.py`: la siembra anexa el bloque «Guías de reporte del proyecto» a los perfiles `redactor` y `revisor`, y `seed_preloaded_flow` guarda el flujo de la plantilla (`guides.preloaded_flow`) como `SavedFlow` del proyecto; `routers/projects.py` lo llama tras sembrar agentes. `loader.slug_for_use_case` resuelve plantilla por `use_case_type`.
- `ProjectUseCaseType.PAPER_CIENTIFICO` + migración Alembic `0015_paper_cientifico_use_case` (en Postgres `ALTER TYPE ... ADD VALUE`; en SQLite no hace nada, el enum es VARCHAR).
- Frontend: opción «Paper científico» en `ProjectSelectionPage.jsx`, icono/etiqueta/color en `DashboardPage.jsx`, claves i18n es/en.
- Tests: `backend/tests/test_paper_cientifico_template.py`.

### Definition of Done
- [x] **AC7** — crear un proyecto con `use_case_type: paper_cientifico` siembra sus 5 agentes (con guías anexadas a redactor/revisor) y un flujo guardado precargado (5 nodos, 4 aristas, secuencia de la plantilla) — `test_crear_un_proyecto_paper_siembra_agentes_guias_y_flujo`. **Parcial en «brief»**: ver limitaciones.

### Verificación
- `cd backend && DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q` → 1 failed, 2457 passed, 39 skipped; el único fallo es `test_no_tracked_databases` (WinError 32 en Windows, ajeno a esta tarea).
- `python -m pytest tests/test_paper_cientifico_template.py` → 21 passed.
- `npm run build` y `npm run build:public` → OK. `scripts/check_i18n.py`, `check_async_states.py`, `check_design_tokens.py`, `validate_specs.py` → OK.
- **No verificado:** interfaz en navegador (selector «Paper científico», Flow Designer mostrando el flujo precargado), ejecución de un pipeline real con Ollama, migración sobre Postgres real.

### Fuera de alcance / notas — LIMITACIONES
1. **Brief (SPEC-033): no implementado.** No hay `study_brief` ni `PUT /articles/{id}/brief` en el código; la plantilla no declara un brief inventado (un test avisa cuando SPEC-033 exista). AC7 queda sin cubrir en ese punto hasta entonces.
2. **Guías de reporte: contenido pendiente de revisión humana por una persona del dominio** (secciones y enlaces de CONSORT, PRISMA, STROBE; no se han contrastado contra las guías oficiales). Solo se muestran como texto en los perfiles; no hay UI ni endpoint propios para consultarlas.
3. **El motor sigue leyendo `pipeline_templates.package()`** para lo que no es agentes ni flujo. Para un proyecto «Paper científico» ya creado, **funciona**: crearlo, sus perfiles propios (la ejecución resuelve el perfil por proyecto), el flujo guardado y ejecutar el pipeline con los mismos adaptadores. **No aplican a su plantilla (usan los de la revista)**, por orden de impacto:
   1. Compuerta de publicación: `adapters/publicador.py:150`, `adapters/redactor.py:408`, `routers/articles.py:269,505,608,882` (también `gate_required`).
   2. Bucle de revisión y registro: `application/use_cases.py:506-594` (`MAX_REVIEW_LOOPS`, `review_loop()`, `pipeline_templates.register()`, `pipeline_templates.loops()`); hoy coinciden con los del paper porque la plantilla repite umbral 80 / 3 vueltas.
   3. Abstención del Investigador: `adapters/investigador.py:46-60` (`min_sources`, etc.).
   4. Reglas del Flow Designer: `routers/flows.py:21,38`, `routers/agents.py:1061`.
   5. Fuentes de literatura, planificador y catálogo: `routers/agents.py:537,1236,1289,1341,1384`.
   6. Exportación (formatos y plantilla): `routers/articles.py:860,932`.
   Por eso la plantilla del paper **no declara** `gate:`, `research:` ni `planner:` (no se aplicarían). Cambiarlo exige un registro de proyectos por artículo/proyecto y se deja como seguimiento (la propia docstring de `pipeline_templates.py` lo anticipa: `register_project(slug)`).
4. `seed_preloaded_flow` es genérico: también crea un flujo a un proyecto `publicaciones` creado por API (la UI ya lo excluye de la selección).
5. Catálogo de agentes del frontend (`setAgentCatalog` en `main.jsx`) es el de Publicaciones; los nodos del flujo usan los mismos `agentId`, por eso se pintan igual.
6. Sin cambios en `data-retention.md`: no hay tablas ni rastro nuevos.
