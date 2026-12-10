# Tarea #778 — El juez de citas solo ve 280 caracteres de cada fragmento

## 2026-12-10 — Completada ✅

- **Rama:** `fix/778-extracto-completo-juez` (desde `origin/develop`)
- **PR:** #780 (`Closes #778`) → `develop`
- **Spec/ADR:** SPEC-035 (AC3), sin cambios de texto
- **Dependencias:** ninguna

### Dónde estaba el problema
`platform/citations.EXTRACT_CHARS = 280`: el mapa guardaba solo el inicio del fragmento, y contra eso
trabajaban el solape y el juez.

### Qué se hizo y por qué
- `EXTRACT_CHARS = EXCERPT_MAX_CHARS` (2000): lo que ya admite la columna y declara la política de
  retención. Sin cambio de esquema.
- `tests/test_citation_excerpt_length.py`.

### Verificación
- Suite completa en Windows, con #777 y #778 juntos: 2883 passed, 39 skipped, 2 failed (fallos
  conocidos del entorno: `test_frontend_gate` y `test_no_tracked_databases`).
- Ejecución nueva del paper de ejemplo con ambos arreglos: 37 citas (23 `supported`, 11 `partial`,
  2 `unsupported`, 1 `not_verified`).

### Efectos
- El solape léxico compara contra más texto, así que menos citas quedan `low_overlap`.
- La pestaña Fuentes muestra el fragmento entero.
- Los mapas ya guardados no cambian: aplica a las ejecuciones nuevas.
