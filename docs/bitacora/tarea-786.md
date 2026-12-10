# Tarea #786 — Los agentes creados desde la interfaz no se ejecutaban

- **Fecha:** 2026-12-10
- **Issue:** [#786](https://github.com/onpremialabs/swarm-platform-builder/issues/786)
- **Rama:** `fix/786-agentes-de-la-interfaz` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/787

## Qué se hizo

El motor carga de la base de datos los agentes del flujo que se crearon desde la interfaz
en el proyecto del artículo, y los ejecuta con el runner genérico. Sin `prompt_template`,
usa como instrucciones el contenido del perfil.

## Por qué

La interfaz los guarda en `agent_profiles` y el motor solo buscaba ficheros `.agent.md`.
La API aceptaba la ejecución y no corría ningún paso.

## Dónde

- `backend/app/modules/agents/application/use_cases.py`: `_load_project_agents` (filtra por
  proyecto y excluye los de serie), `compile_graph` y `Orchestrator.run`.
- `backend/app/modules/agents/adapters/generic.py`: `profile_from_db`; `run_generic_agent`
  acepta el perfil; respeta el `prompt_template` de la ejecución; una llave suelta en la
  plantilla ya no tumba la ejecución.
- `backend/tests/test_project_agents_run.py` (nuevo).

## Verificación

- Antes del cambio, contra el backend local: dos agentes creados por la API, ejecución
  aceptada, 0 pasos en la traza.
- Después, mismo guion: los dos pasos `completed` con `qwen2.5:7b-instruct`, y el segundo
  tituló el texto del primero. El guion borra el artículo y los agentes que crea.
- No se probó pulsando en el navegador.
- Suite completa en Windows: 2912 pasan, 39 saltadas, 2 fallan y ya fallaban antes
  (`test_la_logica_del_aviso_de_autoaprobacion_con_node`,
  `test_a_fresh_dev_database_is_created_and_migrated`).

## Pendiente (no incluido)

- Desde la interfaz no se puede marcar un agente como revisor (`role: reviewer` solo existe
  en los ficheros `.agent.md`): haría falta un campo en el perfil.
- La salida de estos agentes se ve en la traza, pero no se guarda como cuerpo del artículo.
- Un agente nuevo recibe por defecto el modelo `llama3.2:1b` si no se elige otro.
