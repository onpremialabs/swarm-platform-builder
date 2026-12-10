# Tarea #792 (T33.1) — Catálogo cerrado del generador de proyectos

- **Fecha:** 2026-12-10
- **Issue:** [#792](https://github.com/onpremialabs/swarm-platform-builder/issues/792) · épica E33 · [SPEC-045](../specs/SPEC-045-project-agent-harness-generator.md) · [ADR-0015](../adr/0015-generador-de-proyectos-catalogo-cerrado.md)
- **Rama:** `feat/792-catalogo-generador` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/802

## Qué se hizo

El catálogo del que saldrán los proyectos generados: tres arquetipos (recuperador,
redactor, revisor), el equipo de papers (los cinco agentes de la plantilla
`paper-cientifico`) y cuatro controles con sus límites y el nivel de riesgo desde el que son
obligatorios. Se valida al arrancar la aplicación.

## Por qué

ADR-0015: un modelo solo puede elegir piezas que estén aquí. Es la base del resto de E33.

## Dónde

- `backend/app/platform/generator/catalog.yaml` y `catalog.py` (nuevos).
- `backend/app/main.py`: `lifespan` carga el catálogo.
- `backend/tests/test_generator_catalog.py` (nuevo).

## Definition of Done

- **AC1:** cumplido. Capacidad, función, plantilla, agente o control inexistentes impiden la
  carga y el error los nombra.
- **AC2:** cumplido.
- **AC19:** cumplida la parte del catálogo (el equipo y su plantilla). Que el diseñador lo
  proponga y que no se pueda quitar el publicador llega con T33.5–T33.7.

## Verificación

- `tests/test_generator_catalog.py`: 27 pasan.
- El backend local recargó y sirve con el catálogo.
- Suite completa del backend: 2950 pasan, 39 se saltan, 2 fallan. Los dos fallos son
  conocidos en Windows y no tocan este cambio
  (`test_la_logica_del_aviso_de_autoaprobacion_con_node` y
  `test_a_fresh_dev_database_is_created_and_migrated`).

## Pendiente (no incluido)

- Nada usa todavía el catálogo para ejecutar. Los arquetipos apuntan al runner genérico, que
  aún no escribe `research_data` ni `draft_text`: es T33.2 (#793).
