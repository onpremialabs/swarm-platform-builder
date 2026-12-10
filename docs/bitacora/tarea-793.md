# Tarea #793 (T33.2) — Los arquetipos entregan su trabajo como investigación o borrador

- **Fecha:** 2026-12-10
- **Issue:** [#793](https://github.com/onpremialabs/swarm-platform-builder/issues/793) · épica E33 · [SPEC-045](../specs/SPEC-045-project-agent-harness-generator.md)
- **Rama:** `feat/793-arquetipos-entregan-trabajo` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/805

## Qué se hizo

En `backend/app/modules/agents/adapters/generic.py`, un perfil con `archetype:` es un agente
del catálogo:

- Entrega su trabajo en la clave que declara el catálogo (`research_data`, `draft_text`),
  además de `agent_output`; el revisor devuelve nota y motivos.
- Recibe lo que declara que lee: el redactor, el material de investigación; en una segunda
  vuelta, también su borrador y los comentarios.
- El recuperador busca en la biblioteca del proyecto por título y palabras clave.
- Sin plantilla propia, cada arquetipo tiene su tarea.
- Un arquetipo que no está en el catálogo detiene la ejecución.

## Por qué

SPEC-045: un proyecto generado se compone de estos arquetipos, y tienen que pasarse el
trabajo entre ellos.

## Definition of Done

- **AC3:** cumplido.
- **AC5:** cumplido. Un fallo del LLM o una respuesta vacía detienen la ejecución y el agente
  siguiente no corre.

## Verificación

- `backend/tests/test_archetype_pipeline.py` (nuevo).
- Ejecución real de los tres arquetipos con Ollama (`qwen2.5:7b-instruct`) y la biblioteca del
  proyecto de papers: material recuperado, borrador y nota 85.

Suite completa del backend: 2975 pasan, 39 se saltan, 2 fallan; los dos son fallos conocidos
en Windows y no tocan este cambio.

## Pendiente (no incluido)

- Solo los perfiles `.agent.md` pueden declarar `archetype:`. Guardarlo en perfiles de base de
  datos y resolverlo por proyecto es T33.3 (#794) y T33.4 (#795).
- Umbral y vueltas del revisor siguen fijos (80 y 3): T33.3.
- Si la biblioteca no devuelve material, el recuperador solo avisa. Detener la ejecución es el
  control `source_abstention`, que se aplica al compilar el diseño (T33.6).
- Con el modelo local los documentos salen cortos (unas 100 palabras en la prueba).
