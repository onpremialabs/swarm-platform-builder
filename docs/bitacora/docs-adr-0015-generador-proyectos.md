# docs: ADR-0015 — generador de proyectos desde un catálogo cerrado

- **Fecha:** 2026-12-10
- **Rama:** `docs/adr-0015-generador-proyectos` → `develop`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/790

## Qué se hizo

ADR en estado `Propuesto` que fija cómo un modelo puede proponer proyectos: elige piezas de
un catálogo cerrado, un compilador determinista construye la plantilla e impone los
controles mínimos, y una persona aprueba antes de que exista nada.

## Por qué

SPEC-045 lo exige antes de pasar a `Ready`: que un modelo decida los agentes y controles de
un proyecto es difícil de revertir y afecta a la seguridad.

## Dónde

- `docs/adr/0015-generador-de-proyectos-catalogo-cerrado.md` (nuevo)
- `docs/adr/README.md`: fila en el índice.
- `docs/specs/SPEC-045-project-agent-harness-generator.md`: enlace al ADR en la cabecera.

## Verificación

- `python scripts/validate_specs.py`: pasa.

## Pendiente

- Aceptar el ADR en la revisión.
- Actualizar la §1 de SPEC-045: los fallos de los agentes genéricos que describe se
  corrigieron en #784, #786 y #788.
- `/speckit-checklist` y `/speckit-analyze` antes de pasar la spec a `Ready`.
