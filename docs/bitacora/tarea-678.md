# Tarea #678 — T31.9 Agente conversacional de contexto: diálogo por turnos, extracción estructurada validada, tope de turnos y caducidad

## 2026-11-30 15:10 — Completada ✅

- **Rama:** `feat/678-contexto-conversacional`
- **PR:** ver enlace en la PR de esta rama → `develop`
- **Spec/ADR:** `docs/specs/SPEC-043-agent-planner.md` (AC6, AC14; §4 «Agente conversacional de contexto»)
- **Dependencias:** #675 (T31.1) cerrada

### Dónde estaba el problema
No existía ningún agente que recogiera de la persona el contexto del artículo antes de
planificar. Sin él, un contexto incompleto (sin enfoque, sin palabras clave, RAG corto) llegaba
al planificador tal cual, o dependía de texto libre sin validar, con el riesgo de que un modelo
pequeño inventara respuestas que la persona no dio.

### Qué se hizo y por qué
- `backend/app/platform/planner/config.py` (nuevo): `parse_planner` valida el bloque `planner:`
  de `template.yaml` (`context_max_turns`, `context_ttl_minutes`; enteros >= 1; claves
  desconocidas rechazadas). `loader.py` lo carga en `ProjectPackage.planner` y lo convierte en
  `TemplateError` al cargar. `projects/alejandria-magazine/template.yaml` declara 8 turnos y 60 min.
- `backend/app/platform/planner/context_agent.py` (nuevo): `validate_context` (esquema +
  literalidad) y `run_turn` (un turno por LLM, con la cascada `resolve_agent_model` /
  `resolve_agent_temperature` bajo el nombre `context`). El modelo propone un cierre; el código
  lo valida: cada valor (enfoque, palabras clave, formato con su cita, respuestas) debe ser cita
  literal —salvo espacios— de un mensaje de la persona; lo que falte solo se acepta si la persona
  lo **descarta** con una cita literal. Un cierre inválido (vacío, JSON roto, inventado) no pasa:
  la respuesta pasa a ser un mensaje determinista que pide lo que falta (nunca la del modelo) y,
  agotado el tope, el estado es `failed` con motivo por código. LLM caído -> `ContextAgentUnavailable`.
- `backend/app/platform/planner/context_service.py` (nuevo): persistencia y reglas de
  conversación (tope, caducidad por inactividad -> `failed: expired` sin procesar el mensaje
  tardío, `failed` terminal, `ready` exige `restart`). Si el LLM cae no se guarda el turno.
- `backend/app/models/context_conversation.py` + migración `0012_context_conversations.py`
  (Alembic; `test_migrations.py` verde): tabla `context_conversations` (turnos con rol, texto,
  modelo y fecha; contexto validado; estado; motivo).
- `backend/app/routers/agents.py`: `POST /agents/{article_id}/context/turns` ->
  `{conversation_id, status: open|ready|failed, reply, context, reason, issues, turns_used,
  max_turns, expires_at}`. Pide `get_project_context`, comprueba autoría y que el artículo sea del
  proyecto de la cabecera. Los avisos de RAG (sin LLM, `check_rag_readiness`) se pasan al agente
  para que los comente; no bloquean el diálogo.
- Retención: `RETENTION_CONTEXT_CONVERSATIONS_DAYS` (30 días, desde la última actualización) en
  `config.py`, `config.yaml`, `retention.py` (purga) y `docs/governance/data-retention.md`; el test
  `test_data_retention.py` incluye el nuevo conjunto.
- `backend/tests/test_planner_context.py`: tests de config, validación, turnos, servicio,
  purga y endpoint.

### Definition of Done
- [x] **AC6** — el agente conversacional pregunta lo que falta (enfoque, palabras clave, formato)
  y recibe los avisos de RAG por debajo del mínimo; el estado solo pasa a `ready` cuando el
  contexto cumple el esquema o la persona descarta el campo con cita literal.
- [x] **AC14** — el cierre se entrega como objeto validado con respuestas literales; campos
  vacíos, JSON no válido o citas inventadas no pasan (la conversación sigue o termina `failed` con
  motivo), sin rellenar huecos; tope de turnos y caducidad declarados en `template.yaml`
  (`planner.context_max_turns`, `planner.context_ttl_minutes`) y validados al cargar.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_planner_context.py tests/test_data_retention.py tests/test_migrations.py` (desde `backend/`) -> 97 passed.
- Suite completa `python -m pytest -q` (desde `backend/`) -> 2207 passed, 38 skipped, 1 failed, 7 errors. El fallo es `test_no_tracked_databases.py::test_a_fresh_dev_database_is_created_and_migrated` (PermissionError/WinError 32 al borrar el directorio temporal; SQLite bloqueado en Windows, ajeno al cambio). Los 7 errores son de `test_language_selector.py` y `test_traceability_abstention.py`: el worktree no tiene `frontend/node_modules` (comprobado), ajenos al cambio.

### Fuera de alcance / notas
- Frontend (T31.7) y el cableado del contexto al endpoint del plan (T31.2/T31.4 en adelante): el
  contexto `ready` queda persistido y devuelto, pero el planificador aún no lo consume por API.
- Las citas del contexto solo se admiten desde mensajes de la persona en la conversación (no desde
  el enfoque ya guardado en el artículo): es más estricto a propósito; reconfirmar cuesta un turno.
- El descarte explícito se verifica por cita literal de la persona, no por semántica; es una
  garantía contra invención, no contra una cita descontextualizada.
- Las `answers` a las preguntas del planificador están soportadas por el esquema pero el
  endpoint aún no recibe esas preguntas (se enlazan cuando exista `POST /plan`).
