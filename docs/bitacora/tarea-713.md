# Tarea #713 — T27.6c Registro de proyectos para que cada proyecto use su propia plantilla

## 2026-12-02 09:28 — Completada ✅

- **Rama:** `feat/713-registro-proyectos`
- **PR:** ver la PR de esta rama → `develop` (`Closes #713`)
- **Spec/ADR:** SPEC-039 (AC7, T27.6) · SPEC-013 (T8.4, plantillas en filesystem) · nota de #708
- **Dependencias:** ninguna (#573/#711 ya integradas)

### Dónde estaba el problema
El motor leía `pipeline_templates.package()` —la plantilla de la revista— en todas las piezas que no son agentes ni flujo (lista en #713 y en la bitácora de #573, limitación 3). Un proyecto «Paper científico» tenía sus perfiles y su flujo, pero la compuerta, el bucle de revisión, la abstención del Investigador, las reglas del Flow Designer, el planificador y la exportación eran los de Publicaciones.

### Qué se hizo y por qué
- `backend/app/platform/projects/resolution.py` (nuevo): resuelve proyecto/artículo → slug de plantilla desde `use_case_type` (`slug_for_use_case`, `slug_for_project`, `slug_for_article`, `slug_for_project_id`, `slug_from_state`). Sin plantilla propia (custom, desarrollo…) o sin proyecto → Publicaciones, que es lo que ocurría antes.
- `domain/pipeline_templates.py`: `package/graph_spec/loops/review_loop(slug=None)` y `register_project(slug)` (anticipado en su docstring); `register()` queda como alias.
- `AgentState.project_slug` (`domain/entities.py`): lo fija `Orchestrator.run` desde el proyecto de la ejecución; `compile_graph(flow, project_slug)` registra y compila con los bucles de ese proyecto; `route_after_revisor` y `_halt_for_human_review` lo leen del estado.
- Adaptadores: `investigador.py` (`_min_sources/_min_substantive_fragments/_max_subqueries(state)`), `publicador.py` (`_apply_gate`), `redactor.py` (secciones obligatorias de `gate.structure`).
- `routers/articles.py`: los cuatro sitios de `gate` y toda la exportación (`_declared_formats`, `_output_config`, `_resolve_template`, `_templates_info`, `_official_templates_info`, `_export_mode`, `_latex_export`, `_export_version`) piden la plantilla del proyecto del artículo. **Cambio de orden**: en `paper.tex/.zip/.pdf` el artículo se carga antes de validar `?template=` (hace falta su proyecto), así que un artículo inexistente da 404 antes que 422.
- `routers/flows.py`: `_reject_invalid` usa las reglas del proyecto del flujo; `GET /flows/rules` usa la cabecera `X-Project-Id` (el cliente ya la envía; ausente o inválida → Publicaciones; son reglas de plantilla, no datos del proyecto).
- `routers/agents.py`: fuentes de literatura, validación de la secuencia al ejecutar, catálogo/RAG, planificador y contexto, con la plantilla del proyecto.
- `projects/paper-cientifico/template.yaml`: ahora **declara** `research:`, `planner:` y `gate:` (copiados de la revista; la estructura IMRaD de la compuerta coincide con la del paper). Sin ellos, aplicar «su» plantilla habría hecho que el paper publicase **sin compuerta**.
- Tests: `tests/test_project_template_registry.py` (nuevo, 17 tests). Ajustados los dobles de tests existentes que parcheaban sin argumentos (`lambda: ...` → `lambda slug=None: ...`) en 5 ficheros.
- Docs: SPEC-039 §4 (nota «Plantilla por proyecto») y CLAUDE.md.

### Efecto lateral de `seed_preloaded_flow` (revisado)
Sigue siendo genérico: un proyecto `publicaciones` creado por API recibe el flujo guardado de **su** plantilla (la revista), no el del paper. Se considera aceptable: es el mismo flujo que el sistema ya siembra, válido contra sus propias reglas, no duplica si ya existe uno y `custom` sigue naciendo vacío. Queda fijado por `test_seed_preloaded_flow_a_un_proyecto_revista_por_api_es_su_propio_flujo`.

### Definition of Done
- [x] Registro de proyectos por proyecto/artículo (`register_project(slug)`) y los sitios lo consultan — `resolution.py`, `pipeline_templates.py`, sitios 1-6 del issue; test estructural que falla si reaparece `pipeline_templates.package()` sin slug.
- [x] Tests de que cada pieza usa la plantilla del proyecto del artículo — `test_project_template_registry.py` (compuerta, bucle/registro, abstención, reglas del Flow Designer, fuentes, catálogo/planificador, exportación).
- [x] Efecto lateral de `seed_preloaded_flow` revisado — ver sección anterior, con test.

### Verificación
- `cd backend && DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q` → 29 fallos en la primera pasada, todos por dobles de test sin argumento y corregidos; reejecutados esos ficheros: 200 passed, 1 failed. El único fallo restante es `test_no_tracked_databases::test_a_fresh_dev_database_is_created_and_migrated` (WinError 32 al borrar `dev.db` en Windows; ya documentado en #573, ajeno). Resto de la suite: 2649 passed en la pasada completa.
- `python -m pytest tests/test_project_template_registry.py` → 17 passed.
- `python scripts/validate_specs.py` → OK.
- Frontend no tocado (sin `npm run build`).
- **No verificado:** ejecución real del pipeline con un proyecto paper contra Ollama/Qdrant.

### Fuera de alcance / notas
- Los perfiles `.agent.md` ya se resolvían por proyecto; `profiles.agents_dir()` y `generic.load_agent_profile` siguen con Publicaciones por defecto (no están en la lista del issue).
- El paper ahora tiene compuerta: sus artículos pasan a `in_review` y necesitan aprobación humana, como los de la revista.
- La compuerta del paper repite los criterios de la revista; ajustes específicos del paper (p. ej. guías de reporte) son seguimiento.
