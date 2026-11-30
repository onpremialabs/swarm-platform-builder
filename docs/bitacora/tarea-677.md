# Tarea #677 — T31.3 Comprobación determinista del RAG contra los mínimos de la plantilla antes de lanzar

## 2026-11-30 — Completada ✅

- **Rama:** `feat/677-rag-minimos-plantilla`
- **PR:** ver PR contra `develop` (`Closes #677`)
- **Spec/ADR:** SPEC-043 (AC5, "Comprobación de RAG sin LLM"), SPEC-034 (AC7, AC16), SPEC-013 (T8.5, namespace)
- **Dependencias:** #675 (T31.1, catálogo y validación del plan) resuelta e incluida en `develop`.

### Dónde estaba el problema
La cuenta «fuentes citables / fragmentos sustantivos frente a `research.min_sources` y
`research.min_substantive_fragments`» solo existía incrustada en `run_investigador`
(`adapters/investigador.py`): el aviso previo al lanzamiento no tenía de dónde sacarla, y copiarla
habría permitido que aviso y abstención se contradijeran.

### Qué se hizo y por qué
- `backend/app/platform/capabilities/literature/evidence.py` (nuevo): único sitio de la cuenta
  (`es_sustantivo`, `contar_sustantivos` con la regla de `abstract_only` = 1 fragmento, `assess` →
  `EvidenceAssessment` con faltantes y `reason` en el mismo orden que el agente: fuentes antes que contenido).
  Función pura, sin LLM.
- `backend/app/modules/agents/adapters/investigador.py`: usa `evidence` (sin copia local de
  `_es_sustantivo`, el recuento ni las dos comparaciones con el mínimo). Comportamiento idéntico.
- `backend/app/platform/capabilities/rag.py`: `list_doc_chunks` lee fragmentos de un documento por
  `doc_id` (Qdrant o almacén local), sin embeddings; si el índice falla, lanza.
- `backend/app/platform/planner/rag_readiness.py` (nuevo) + export en `planner/__init__.py`:
  `check_rag_readiness(session, project_id, plan, research_agents=, min_sources=, min_substantive_fragments=)`.
  La colección se deriva con `ProjectContext(project_id).collection(...)` (no se recibe); no nombra
  agentes (los pasa el llamador); índice caído → `unavailable`, no «faltan fuentes». Devuelve
  mensajes («1 de 3 fuentes verificadas») y acciones (subir PDF, importar por DOI, completar autores,
  declarar aportado por el autor).
- `backend/tests/test_planner_rag_readiness.py` (nuevo, 13 tests).

### Definition of Done
- [x] **AC5** — con el Investigador en el plan se cuentan, sin LLM, fuentes verificadas y fragmentos
  sustantivos de la biblioteca del proyecto; si no se alcanzan se informa antes de lanzar, con lo que
  falta y la acción que lo resuelve (tests de fuentes, contenido, solo-resumen, listo, no aplica,
  no citables, índice caído, aislamiento por proyecto).
- [x] Un único cálculo compartido con la abstención del Investigador (tests de identidad de función
  y de uso de `evidence.*` en ambos; mínimos leídos de la plantilla).

### Verificación
- `cd backend && DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_planner_rag_readiness.py` → 13 passed.
- Suite completa (`python -m pytest -q`) → 2140 passed, 38 skipped, 1 failed, 7 errors. Ajenos al cambio: `test_no_tracked_databases::test_a_fresh_dev_database_is_created_and_migrated` (WinError 32, bloqueo de SQLite en Windows al borrar `dev.db` temporal; pasa 12/13 en aislado y falla igual) y 7 errores de `test_language_selector`/`test_traceability_abstention` (`vite` no resuelve: el worktree no tiene `node_modules`).

### Fuera de alcance / notas
- No se expone endpoint ni se integra en `POST /plan` (T31.4/T31.5); `research_agents` lo aporta el llamador.
- No se considera la similitud con la consulta: es una comprobación de la biblioteca, no de una búsqueda concreta;
  la abstención del Investigador sigue siendo la garantía final.
