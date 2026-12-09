# Tarea #740 — «Fuente: autor, año» no corresponde al documento del marcador [F#]

## 2026-12-09 07:40 — Completada ✅

- **Rama:** `fix/740-fuente-autor-anio` (desde `origin/develop`, independiente de #743)
- **PR:** ver PR de la rama (`Closes #740`)
- **Spec/ADR:** SPEC-035 (citas por fragmento, contrato en `platform/citations.py`)
- **Dependencias:** ninguna

### Qué se hizo y por qué
- `backend/app/platform/citation_attribution.py` (nuevo, puro): `check_source_attribution` lee las
  líneas «Fuente: autor, año» (también `- **Fuente:** …`) y las compara con los metadatos de la
  fuente ligada al marcador `[F#]` (de la misma línea o de la anterior): `citation_map[cid].doc_id`
  → `state["sources"]` (autores, año). Compara apellidos sin acentos ni partículas y el año.
  Solo juzga lo que la fuente declara; sin autores o año no inventa discrepancia.
- `redactor.py`: tras leer las citas, avisa por log y deja `citation_check["attribution_mismatches"]`
  en la traza. No reescribe el texto ni falla el paso (mismo criterio de aviso que `no_citations`).
- `backend/tests/test_citation_attribution.py`: marcador ligado a un documento con otro autor, año
  distinto, autor correcto pero de otro documento, casos sin falso positivo.

### Definition of Done
- [x] Autor y año del texto se contrastan con la fuente del marcador y se avisa cuando difieren.
- [x] Test: marcador ligado a un documento con otro autor → se detecta la discrepancia.

### Verificación
- `python -m pytest -q tests/test_citation_attribution.py tests/test_redactor_*.py tests/test_citation_map_wiring.py` → 95 passed.
- Pruebas estructurales/capas/egress/retención → 102 passed.

### Notas
- Es detección, no corrección: el modelo sigue pudiendo escribir la línea; queda avisada y trazada.
- No toca formateador/investigador/doc_metadata/placeholders (PR #743).
