# Tarea #741 — La sección «EVIDENCIA SIN COBERTURA» llega al paper final y al .tex

## 2026-12-09 — Completada ✅

- **Rama:** `fix/741-evidencia-sin-cobertura` (desde `origin/develop`)
- **PR:** ver la PR con `Closes #741`
- **Spec/ADR:** — (abstención del Investigador: `platform/capabilities/subqueries.py`)
- **Dependencias:** ninguna

### Dónde estaba el problema
`subqueries.render_gaps` le da al Redactor un aviso que empieza por «EVIDENCIA SIN COBERTURA».
El modelo lo copiaba como una sección más del borrador («No se proporciona evidencia para esta
sección.») y nada lo detectaba: llegaba al texto final y a `main.tex`.

### Qué se hizo y por qué
- `backend/app/platform/draft_integrity.py`: `strip_coverage_scaffold`, pura y sin LLM. Quita el
  encabezado (`#`, negrita o línea sola) cuyo texto es exactamente el rótulo (es/en) y su cuerpo
  hasta el siguiente encabezado. Una frase suelta que mencione «evidencia sin cobertura» no se toca.
- `redactor.py`, `_generar`: se aplica tras quitar la valla y antes de juzgar el truncado, así que
  cubre primera generación, reintentos y vueltas del bucle de revisión; Revisor, Formateador y
  compuerta reciben el texto limpio. Se informa en el log de la ejecución (traza). Se eligió quitar
  la sección en vez de hacerla bloqueante: es andamiaje interno, no un defecto del autor.
- Tests en `backend/tests/test_redactor_wrapping_fence.py`.

### Definition of Done
- [x] La sección no se emite en el cuerpo del paper (se informa en el log/traza).
- [x] Test con un borrador que la contiene (unitarios y de extremo a extremo por `run_redactor`).

### Verificación
- `python -m pytest -q tests/test_redactor_*.py` → 86 passed.
- `python -m pytest -q` (suite completa, Windows) → 2761 passed, 40 skipped, 2 failed: los fallos conocidos de Windows `test_no_tracked_databases` y `test_frontend_gate` (CRLF/node), en código que este cambio no toca.

### Fuera de alcance / notas
- Los artículos ya guardados no se reescriben.
- No se probó con un modelo real; el test usa un doble con la forma del issue.
- Si el modelo no usa el rótulo exacto (p. ej. lo traduce o lo reformula), no se detecta.
