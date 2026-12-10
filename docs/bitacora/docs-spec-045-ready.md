# docs: SPEC-045 pasa a Ready

- **Fecha:** 2026-12-10
- **Rama:** `docs/spec-045-ready` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/801
- **Issues:** épica #791, tareas #792–#800

## Qué se hizo

SPEC-045 pasa a `Ready`: se actualiza el problema (§1) y las tareas T33.2 y T33.3 a lo que
queda por hacer, y se añade al índice. Se crean en GitHub la épica E33 y sus tareas.

## Por qué

Los fallos de los agentes genéricos que describía ya están corregidos (#784, #786, #788) y
el ADR que faltaba es el ADR-0015.

## Dónde

- `docs/specs/SPEC-045-project-agent-harness-generator.md`
- `docs/specs/README.md`

## Verificación

- `python scripts/validate_specs.py`: pasa.
- No se ejecutaron `/speckit-checklist` ni `/speckit-analyze` (recomendados, no bloqueantes).
