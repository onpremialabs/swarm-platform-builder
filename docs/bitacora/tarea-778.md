# Tarea #778 — El juez de citas solo ve 280 caracteres de cada fragmento

## 2026-12-10 — Completada ✅

- **Rama:** `fix/778-extracto-completo-juez` (desde `origin/develop`)
- **PR:** `Closes #778` → `develop`
- **Spec/ADR:** SPEC-035 (AC3), sin cambios de texto
- **Dependencias:** ninguna

### Dónde estaba el problema
`platform/citations.EXTRACT_CHARS = 280`: el mapa guardaba solo el inicio del fragmento, y contra eso
trabajaban el solape y el juez.

### Qué se hizo y por qué
- `EXTRACT_CHARS = EXCERPT_MAX_CHARS` (2000): lo que ya admite la columna y declara la política de
  retención. Sin cambio de esquema.
- `tests/test_citation_excerpt_length.py`.

### Efectos
- El solape léxico compara contra más texto, así que menos citas quedan `low_overlap`.
- La pestaña Fuentes muestra el fragmento entero.
- Los mapas ya guardados no cambian: aplica a las ejecuciones nuevas.
