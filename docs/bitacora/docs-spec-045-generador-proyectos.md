# docs: SPEC-045 — generador de proyectos con agentes y harness

- **Fecha:** 2026-12-10
- **Rama:** `docs/spec-045-generador-proyectos` → `develop`
- **PR:** [#781](https://github.com/onpremialabs/swarm-platform-builder/pull/781)
- **Issue:** ninguno todavía (la épica E33 se sembrará con `/sdd-sync` cuando la spec pase a `Ready`)

## Qué se hizo

Se redactó la spec en estado `Draft`: al crear un proyecto se podrá pedir que se genere
automáticamente, con sus agentes y su harness de controles, componiendo solo piezas de un
catálogo cerrado y con revisión humana antes de crearlo.

Decisiones recogidas en la spec: solo `admin` genera; no se exporta al repositorio en la
v1; la búsqueda de literatura en internet solo con la compuerta científica; para papers se
reutilizan los cinco agentes de la plantilla «Paper científico».

## Por qué

Hoy un caso de uso nuevo exige escribir la plantilla a mano en el repositorio, y un
proyecto sin plantilla nace vacío y hereda los controles de Publicaciones.

## Dónde

- `docs/specs/SPEC-045-project-agent-harness-generator.md` (nueva)

El problema que describe está en `adapters/generic.py`, `application/use_cases.py`,
`platform/projects/{loader,profiles,resolution}.py` (detalle y líneas en la §1).

## Verificación

- `python scripts/validate_specs.py`: pasa.
- Los fallos de los agentes genéricos de la §1 se identificaron **leyendo el código**; no
  se han reproducido ejecutándolos.

## Pendiente

- ADR sobre que un modelo decida los agentes y controles de un proyecto, antes de `Ready`.
- `/speckit-checklist` y `/speckit-analyze`.
