# Tarea #725 — Seguimiento T20.16: elegir el tipo de documento al declarar una fuente aportada por el autor

## 2026-12-02 13:45 — Completada ✅

- **Rama:** `feat/725-tipo-documento-fuente-autor`
- **PR:** ver enlace en la PR (`Closes #725`) → `develop`
- **Spec/ADR:** SPEC-032 AC17, ADR-0013
- **Dependencias:** #641 (mergeada, PR #722)

### Dónde estaba el problema
El endpoint `author-provided` y `library.declare_author_provided` aceptan `document_type`, pero el
cliente solo enviaba `{ declared }`: toda fuente declarada quedaba como `other`, aunque la
estructura mínima de la clase (AC17) exige el tipo de documento.

### Qué se hizo y por qué
- `frontend/src/platform/authorProvided.js` (nuevo, puro): lista de tipos (los de `DOCUMENT_TYPES`
  del backend), normalización y cuerpo de la petición; el tipo solo viaja al declarar.
- `api/agents.js`: `declareLibraryRecordAuthorProvided(id, declared, documentType)` usa ese cuerpo.
- `LibraryRecordsPanel.jsx`: «Declarar aportado por el autor» abre un modal con selector de tipo;
  quitar la declaración sigue siendo directo. La insignia muestra «Aportado por el autor · <tipo>».
- i18n es/en: `library.authorProvidedModal.*` y `library.documentType.*` (sin literales nuevos).
- No se toca la compuerta de aprobación (PR #724) ni el backend.

### Definition of Done
- [x] Selector de tipo de documento al declarar, es/en — `check_i18n.py` OK, sin literales nuevos.
- [x] El valor viaja al endpoint y se muestra en la biblioteca — payload + insignia.
- [x] Test del cliente y build de ambos builds — `authorProvided.test.mjs` (vía `test_frontend_author_provided.py`), `npm run build` y `npm run build:public` OK.

### Verificación
- `python -m pytest -q tests/test_frontend_author_provided.py tests/test_i18n_checks.py tests/test_platform_i18n_keys.py tests/test_frontend_layers.py` → 35 passed.
- `python scripts/check_i18n.py` → OK (deuda en línea base: 2, sin cambios).
- `npm run build` y `npm run build:public` → OK.
- `python scripts/validate_specs.py` → OK.
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q --deselect tests/test_no_tracked_databases.py` (backend/) → 2701 passed, 40 skipped (la deselección es el fallo conocido de WinError 32 en Windows).

### Fuera de alcance / notas
- No hay tests de componente en el repo; el selector se cubre con un test de cableado.
