# Tarea #784 — Los agentes genéricos no componían un pipeline

- **Fecha:** 2026-12-10
- **Issue:** [#784](https://github.com/onpremialabs/swarm-platform-builder/issues/784) (requisito previo de SPEC-045)
- **Rama:** `fix/784-agentes-genericos` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/785

## Qué se hizo

1. La salida de un agente genérico llega al siguiente. Si su `prompt_template` usa
   `{agent_output}` va ahí; si no, se añade al final del prompt.
2. Un perfil con `role: reviewer` en el frontmatter puntúa de 0 a 100. Por debajo de 80
   devuelve el trabajo, con sus comentarios, al agente que tiene delante; tras 3 vueltas el
   artículo queda en revisión humana. Una respuesta sin puntuación válida detiene la
   ejecución.
3. Un fallo del LLM o una respuesta vacía termina la ejecución con error.

## Por qué

Reproducido con un grafo real antes de cambiar nada: `agent_output` no estaba declarado en
`AgentState` y LangGraph lo descartaba; un revisor genérico no emitía puntuación ni tenía
bucle, así que `approval_score` se quedaba en 100; y el `except` devolvía el mensaje de
error como si fuera el resultado.

## Dónde

- `backend/app/modules/agents/adapters/generic.py`: `_work_under_review`, `_with_inputs`,
  `_review_result`, `run_generic_agent`.
- `backend/app/modules/agents/application/use_cases.py`: `_loops_for_flow` (bucles de la
  plantilla más los de revisores genéricos), usada por `compile_graph` y
  `_halt_for_human_review`.
- `backend/app/modules/agents/domain/entities.py`: clave `agent_output`.
- `backend/app/platform/explainability.py`: la traza guarda `agent_output`.
- `backend/tests/test_generic_agent_pipeline.py` (nuevo).

## Verificación

- Pruebas nuevas con el grafo que compila el orquestador y el LLM simulado.
- Ejecución real con Ollama (`qwen2.5:7b-instruct`), tres agentes genéricos: el revisor
  recibió el resumen, puntuó 95 y el tercer agente tituló ese texto. El rechazo y el
  bucle solo se probaron con el LLM simulado.
- No se probó desde la interfaz.
- Suite completa en Windows: 2907 pasan, 39 saltadas, 2 fallan y ya fallaban antes
  (`test_la_logica_del_aviso_de_autoaprobacion_con_node`,
  `test_a_fresh_dev_database_is_created_and_migrated`).

## Pendiente (no incluido)

- Los agentes creados desde la interfaz se guardan solo en base de datos y el motor busca
  perfiles solo en ficheros `.agent.md` (SPEC-045 / T33.4). Visto en el código, no
  reproducido. `role: reviewer` tampoco se puede elegir desde la interfaz.
- La salida de un agente genérico no pasa a `draft_text`: un Formateador o Publicador
  colocado detrás no la recibe.
