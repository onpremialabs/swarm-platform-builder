# Tarea #794 (T33.3) — Revisor con umbral y vueltas configurables, también en base de datos

- **Fecha:** 2026-12-10
- **Issue:** [#794](https://github.com/onpremialabs/swarm-platform-builder/issues/794) · épica E33 · [SPEC-045](../specs/SPEC-045-project-agent-harness-generator.md)
- **Rama:** `feat/794-revisor-configurable` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/806

## Qué se hizo

- Migración `0018_agent_profile_archetype`: `agent_profiles` gana `archetype`,
  `review_threshold` y `review_max_loops`.
- Un revisor toma umbral y vueltas de su perfil (`.agent.md` o base de datos); sin ellos, 80 y 3.
  Los límites son los del control `review_loop` del catálogo (60–95 y 1–3). Fuera de ellos la
  ejecución no arranca.
- Un revisor creado en la base de datos ya gobierna su bucle: antes no podía rechazar nada.
- Al rechazar, el flujo vuelve al redactor del catálogo aunque haya otro agente en medio.
- La API de agentes acepta y valida los tres campos (422 si no cumplen). En `routers/agents.py`.

## Por qué

SPEC-045/AC4: el diseño de un proyecto generado fija lo estricto que es su revisor.

## Definition of Done

- **AC4:** cumplido. Nota de 0 a 100 con motivos; bajo el umbral vuelve al redactor; sin nota
  válida la ejecución se detiene.

## Verificación

- `backend/tests/test_configurable_reviewer.py` (nuevo).
- Backend real con Ollama: un redactor y un revisor creados por la API, con mínimo 95 y 2
  vueltas. El revisor dio 85 dos veces y el artículo quedó en `requires_human_review`. Un
  umbral 5 se rechazó con 422.
- Suite completa del backend: 2997 pasan, 39 se saltan, 2 fallan; los dos son fallos
  conocidos en Windows y no tocan este cambio.

## Pendiente (no incluido)

- La interfaz todavía no muestra estos campos: es T33.8 (#799).
