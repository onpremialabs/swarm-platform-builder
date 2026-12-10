# Tarea #774 — El soporte de citas no funciona entre idiomas

## 2026-12-10 — Completada ✅

- **Rama:** `fix/774-soporte-citas-entre-idiomas` (desde `origin/develop`)
- **PR:** #776 (`Closes #774`) → `develop`
- **Spec/ADR:** SPEC-035 (AC4, con la excepción nueva); ADR-0011 sin cambios (sigue fallando cerrado)
- **Dependencias:** ninguna

### Dónde estaba el problema
`publication_gate/citation_support.py`: el solape léxico (AC4) filtra antes del juez. Entre una
afirmación en español y un extracto en inglés es casi nulo aunque la traducción sea fiel, así que
las citas quedaban `low_overlap` y el juez no las veía.

### Qué se hizo y por qué
- `citation_support.cross_language`: determinista, por palabras funcionales, solo es/en. Ante la
  duda (texto corto, otro idioma) devuelve falso y se aplica el solape como antes.
- Entre idiomas distintos el solape no se aplica: decide el juez (`citation_judge._judgeable`). Sin
  veredicto no se aprueba, y sin juez declarado queda `cross_language` en revisión humana.
- SPEC-035 AC4 y `tests/test_citation_cross_language.py`.

### Verificación
- Tests de citas y compuerta: 90 passed.
- Suite completa en Windows: 2865 passed, 39 skipped, 2 failed. Los dos fallos son conocidos del
  entorno y ajenos al cambio (`test_frontend_gate`, CRLF con node; `test_no_tracked_databases`,
  WinError 32).
- Paper real (58 citas, manuscrito en español, fuentes en inglés), juez `qwen2.5:7b-instruct`:
  antes 1 evaluada; después 38 en 90 s (10 `supported`, 13 `partial`, 15 `unsupported`).

### Fuera de alcance / limitaciones que siguen
- 19 de las 20 citas aún `not_verified` son afirmaciones como «Harris et al.»: la segmentación corta
  en el punto de «et al.».
- El juez solo ve el extracto guardado (280 caracteres, el inicio del fragmento), así que parte de
  los `unsupported` pueden ser falsos.
- Solo español e inglés.
