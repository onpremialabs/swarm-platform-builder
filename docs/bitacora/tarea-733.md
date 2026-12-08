# Tarea #733 — El borrador del Redactor llega al paper con la valla ```markdown y un comentario del modelo

## 2026-12-08 — Completada ✅

- **Rama:** `fix/733-valla-markdown-redactor` (desde `origin/develop`, independiente de #737)
- **PR:** pendiente → `develop`
- **Spec/ADR:** — (comprobación de truncado: SPEC-036 / T24.9-T24.10)
- **Dependencias:** ninguna

### Dónde estaba el problema
`backend/app/modules/agents/adapters/redactor.py`, `run_redactor._generar`: la salida del
modelo se unía y se entregaba tal cual como `draft_text`. Nadie la limpiaba después.

### Qué se hizo y por qué
- `backend/app/platform/draft_integrity.py`: `strip_wrapping_fence`, pura y sin LLM. Quita la
  valla que abre el documento (`markdown`/`md`, o sin etiqueta con `# ` y `## ` dentro), su
  cierre y lo escrito después.
- `redactor.py`, `_generar`: se aplica antes de `detect_truncation`. Por ahí pasan la primera
  generación, el reintento por truncado, la ampliación, el reintento de citas y las vueltas del
  bucle de revisión, así que Revisor, Formateador, mapa de citas, hash de citas y compuerta
  reciben el texto limpio. El comentario final ya no cuenta para el truncado.
- `backend/tests/test_redactor_wrapping_fence.py`: la forma observada y los casos que no se tocan.

Ante la duda no se toca el texto: encabezados `#` tras el cierre, o un cierre que no va seguido
de línea en blanco ni del final.

### Definition of Done
- [x] Eliminación determinista de la valla envolvente y del texto posterior, sin tocar bloques de
  código legítimos — `strip_wrapping_fence`, dentro de los límites de las notas.
- [x] Test con esta forma de salida — `test_redactor_wrapping_fence.py`.

### Verificación
- `python -m pytest -q tests/test_redactor_*.py` → 79 passed.
- `python -m pytest -q` (suite completa, Windows) → 2747 passed, 40 skipped, 2 failed: los fallos conocidos de Windows `test_no_tracked_databases` (WinError 32) y `test_frontend_gate` (CRLF), en código que este cambio no toca.

### Fuera de alcance / notas
- No se probó con un modelo real; el test usa un doble con la forma descrita en el issue.
- **Streaming:** los tokens se emiten en crudo, así que la vista previa muestra la valla y el
  comentario mientras se genera. Al llegar `agent_end`, las dos páginas que la pintan sustituyen
  la vista por `draft_text`, ya limpio.
- No se limpia: comentario del modelo sin valla, preámbulo antes de la valla, comentario pegado al
  cierre sin línea en blanco o con encabezados `#`.
- Los artículos ya guardados con la valla no se reescriben.
