# Tarea #798 (T33.7) — Agente diseñador y API de diseños, con pruebas de entradas hostiles

## 2026-12-11 — Completada

- **Rama:** `feat/798-agente-disenador`
- **PR:** [#826](https://github.com/onpremialabs/swarm-platform-builder/pull/826) → `develop`
- **Spec/ADR:** [SPEC-045](../specs/SPEC-045-project-agent-harness-generator.md) · [ADR-0015](../adr/0015-generador-de-proyectos-catalogo-cerrado.md)
- **Dependencias:** #797 (cerrada)

### Dónde estaba el problema

El compilador y la creación (#797) existían, pero nada los llamaba: no había quien produjera un
diseño a partir de una descripción ni API para revisarlo y aprobarlo.

### Qué se hizo y por qué

- `platform/generator/designer.py` (nuevo): extrae objetivo, entradas y resultado esperado
  como citas literales, pide el diseño, lo valida y reintenta una vez.
- `platform/generator/dialog.py` (nuevo): turnos, preguntas pendientes, tope y fallo con motivo.
- `routers/project_designs.py` (nuevo): abrir, leer, responder, editar y aprobar. Solo
  `admin`; con el flag apagado responde 404.
- `platform/generator/creation.py`: `attach_proposal`, compartida con el diálogo.
- `core/config.py` y `config.yaml`: `PROJECT_GENERATOR_ENABLED` (apagado) y
  `PROJECT_GENERATOR_MAX_TURNS` (8).
- `platform/metrics.py`: `project_designs_total` por evento y motivo.
- `models/project_design.py`: estados `open` y `failed`. Sin migración: `status` ya era texto.
- SPEC-045 y `data-retention.md`: el diálogo y que se guarda cada turno.

### Decisiones que la spec no fijaba

- Los controles obligatorios que el modelo omita los añade la plataforma; la propuesta
  original se guarda tal cual en `proposal`. Un campo no previsto invalida la propuesta.
- Las respuestas de riesgo son campos de la API: el modelo no las lee de la conversación.
- Un modelo caído devuelve 503 sin consumir turno ni guardar nada.
- Se añade `GET /project-designs/{id}`.

### Definition of Done

- [x] **AC6** — pregunta solo lo que falta; agotado el tope, `failed` con motivo.
- [x] **AC7** — la propuesta pasa por el esquema cerrado.
- [x] **AC9** — un reintento con los motivos; después, error y nada creado.
- [x] **AC14** — descripción hostil y campos como `entrypoint` o `tools`, del modelo y por la
  API, no cambian funciones ni quitan controles.
- [x] **AC18** (API) — 403 para cada rol no admin en cada endpoint. Ocultar la opción en la
  interfaz es #799.

### Verificación

- `python -m pytest tests/test_generator_designer.py -q` → 54 pasan.
- Suite completa (`python -m pytest -q`, Windows) → 3235 pasan, 39 omitidos, 2 fallan. Son los
  mismos que ya fallaban en `develop` antes de #797: `test_frontend_gate.py` (CRLF en
  `gate.test.mjs`) y `test_no_tracked_databases.py` (`dev.db` abierta al borrarla).
- `python scripts/validate_specs.py` → specs válidas.

### Fuera de alcance / notas

- No se ha probado con un modelo real: todo con el LLM simulado. Que un modelo local sepa
  diseñar bien, y que elija el equipo de papers cuando toca (AC19), se mide en #800.
- Sin interfaz (#799).
