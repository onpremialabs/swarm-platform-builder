# Tarea #748 — Citas y referencias duplicadas en el paper: «Fuente: Soto, 2024 (Soto, 2024)» y dos listas de referencias

## 2026-12-09 09:05 — Completada ✅

- **Rama:** `fix/748-citas-referencias-duplicadas` (desde `origin/develop`)
- **PR:** ver la PR que cierra #748 (`Closes #748`)
- **Spec/ADR:** SPEC-044 parte A (conversión determinista de citas del Formateador)
- **Dependencias:** ninguna

### Qué se hizo y por qué
- Causa 1: el Formateador convertía todo `[F#]`, también el de una línea `- **Fuente:** Soto, 2024 [F1]`
  que ya nombra autor y año, y salía «Soto, 2024 (Soto, 2024)».
  `platform/citation_style.py`: antes de convertir, `_drop_markers_on_attributed_lines` retira el marcador de
  esas líneas (solo si el texto escrito trae año y algún nombre). Una línea «Fuente: [F1]» sin autor/año se convierte.
- Causa 2: `split_references_section` solo reconocía `Referencias` como cabecera simple o `#`; el bloque
  `**Referencias:**` que escribe el modelo sobrevivía junto a la `## Referencias` determinista (y en el `.tex`
  salía como `\item \citeunv{}`). `platform/manuscript.py`: `_REF_HEADING` admite negrita/cursiva y dos puntos.

### Checklist del DoD
- [x] El Formateador retira la lista de referencias escrita por el modelo y deja solo la determinista.
- [x] No se añade cita convertida a una línea «Fuente:» que ya nombra autor y año.
- [x] Tests con ambas formas (`tests/test_formateador_sin_perdida.py`, sección #748).

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_formateador_sin_perdida.py tests/test_manuscript*.py tests/test_citation*.py tests/test_redactor*.py tests/test_paper*.py tests/test_article_latex_export_api.py tests/test_docx_export.py tests/test_gate*.py` → 621 passed.
- `tests/test_abstention_state.py` falla también sin mis cambios (git stash) en este entorno local: preexistente, ajeno a la tarea; la CI lo decide.

### Notas
- No toca `paper_latex.py`, para no chocar con la PR #750.
