# Tarea #754 — El .tex y el PDF del borrador no llevan sección de referencias cuando las fuentes no están verificadas

## 2026-12-09 12:12 — Completada ✅

- **Rama:** `fix/754-referencias-no-verificadas` (desde `origin/develop`)
- **PR:** pendiente de número (`Closes #754`)
- **Spec/ADR:** SPEC-032 (compuerta, `reference_existence`), SPEC-039 / T27.2 (exportación verificada)
- **Dependencias:** ninguna

### Dónde estaba el problema
`build_latex_export` (`backend/app/modules/agents/adapters/paper_latex.py`) solo emitía `\bibliography` si había
referencias verificadas. Con todas sin verificar (o parte), las omitidas quedaban solo como comentario en el
`.tex`/`.bib`: el PDF terminaba sin bibliografía ni aviso aunque el cuerpo las citara.

### Qué se hizo y por qué
- `paper_latex.py`: nueva `_unverified_section(...)`; si hay `omitted`, el `.tex` añade tras la bibliografía
  una sección `\section*` («Referencias sin verificar» si también hay verificadas, «Referencias» si no; en
  inglés para estilos no es) con una nota y cada fuente marcada `[sin verificar]`/`[unverified]`. Texto plano
  escapado con `escape_latex`. No toca el `.bib` ni el CSL JSON, que siguen solo con las verificadas.
- `tests/test_csl_bib_verified.py`: tres tests nuevos.
- No se toca el manejo de listas de `markdown_to_latex` (PR #755), así que no hay conflicto.

### Definition of Done
- [x] Sección de referencias visible con las no verificadas marcadas — `_unverified_section`; compilado con MiKTeX y verificado en el PDF.
- [x] La exportación final no imprime como verificadas las no verificadas — siguen fuera del `.bib`/CSL y de `\bibliography`; la marca va en cada entrada.
- [x] Test del `.tex` con fuentes no verificadas — `test_sin_verificadas_el_tex_lleva_seccion_de_referencias_marcadas`, `test_con_verificadas_la_seccion_solo_lista_las_no_verificadas`, `test_todo_verificado_no_añade_seccion`.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_csl_bib_verified.py tests/test_paper_latex.py tests/test_article_latex_export_api.py tests/test_docx_export.py tests/test_latex_package_zip.py tests/test_export_template_catalog.py tests/test_latex_compile.py` → 274 passed, 2 skipped.
- pdflatex + bibtex sobre un export con una fuente sin verificar → PDF con la bibliografía y la sección «Unverified references».

### Fuera de alcance / notas
- La sección aparece también en la exportación final si hubiera omitidas; es una lista marcada, no una verificación.
- El exportador .docx no cambia.
