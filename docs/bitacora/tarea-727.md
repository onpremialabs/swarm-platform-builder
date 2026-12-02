# Tarea #727 — T20.17 Mostrar el aviso de autoaprobación («sin revisión independiente»)

## 2026-12-02 14:10 — Completada ✅

- **Rama:** `feat/727-aviso-autoaprobacion`
- **PR:** ver la PR de esta rama → `develop` (`Closes #727`)
- **Spec/ADR:** SPEC-032 (AC18) · seguimiento de #642 / PR #724
- **Dependencias:** #642 (PR #724) ya mergeada en `develop` (migración 0017 presente). Verificado: `GET /articles/{id}/gate-report` emite `self_approved` y `notice` cuando `approved_by` no es nulo y `self_approved` es verdadero (`backend/app/routers/articles.py`, `_gate_payload`).

### Qué se hizo y por qué
- `frontend/src/projects/alejandria-magazine/gate.js`: `isSelfApproved(data)`, lógica pura (verdadero solo con informe y `self_approved === true`). Vive en `projects/` porque la compuerta es una vista de AlejandrIA; `platform/` no se toca.
- `components/GateReportPanel.jsx`: bajo la insignia de bloqueantes muestra el aviso (`role="status"`, color de advertencia) cuando `isSelfApproved(data)`.
- `i18n/es.json` y `i18n/en.json`: clave `gate.selfApproved`. Se usa el catálogo y no el `notice` del backend porque este viene en un solo idioma; así no hay literales nuevos en el JSX.
- Tests: `gate.test.mjs` (node, lógica pura) y dos tests en `backend/tests/test_frontend_gate.py` (ejecuta el test node; comprueba el panel, ambos catálogos y que el backend sigue emitiendo el dato).
- No se tocaron `LibraryRecordsPanel.jsx`, `authorProvided.js` ni las claves `library.*` de #728.

### Definition of Done
- [x] Aviso en el informe de compuerta del detalle del artículo con `self_approved` verdadero, es/en, sin literales nuevos — `GateReportPanel.jsx`, `gate.selfApproved`; `check_i18n.py` OK (deuda sin cambios, 2).
- [x] Test de la lógica pura — `gate.test.mjs` (3 tests).
- [x] `npm run build` y `npm run build:public` — ambos OK.

### Verificación
- `node --test frontend/src/projects/alejandria-magazine/gate.test.mjs` → 3 pass.
- `cd frontend && npm run build && npm run build:public` → OK.
- `python scripts/check_i18n.py` → OK (sin `--update`; la deuda no bajó).
- `python scripts/validate_specs.py` → OK.
- `cd backend && python -m pytest -q tests/test_frontend_gate.py tests/test_i18n_checks.py tests/test_frontend_layers.py` → 37 passed.
- `cd backend && DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q` → 2730 passed, 40 skipped, 1 failed: `test_no_tracked_databases::test_a_fresh_dev_database_is_created_and_migrated` (WinError 32 conocido en Windows, ajeno; no se deseleccionó).
- **No verificado:** la apariencia en navegador (comprobación manual).

### Notas
En `en.json` varios textos de `gate.*` siguen en español (estado previo); el aviso nuevo sí está traducido.
