# Tarea #747 — El título del artículo sigue saliendo como \section en el .tex cuando difiere del H1 en tildes o mayúsculas

## 2026-12-09 08:55 — Completada ✅

- **Rama:** `fix/747-h1-titulo-tildes` (desde `origin/develop`)
- **PR:** ver PR de la rama (`Closes #747`)
- **Spec/ADR:** SPEC-044 parte B (exportador LaTeX); sigue a #742
- **Dependencias:** ninguna

### Qué se hizo y por qué
- Causa: `_norm_title` (usada por `split_front_matter`) solo pasaba a minúsculas y quitaba puntuación;
  `\W` en Unicode conserva las tildes, así que «programacion» != «Programación» y el H1 quedaba como `\section`.
- `adapters/paper_latex.py`: `_norm_title` normaliza NFKD, descarta marcas combinantes, usa `casefold` y colapsa
  puntuación. Un H1 con otro texto sigue siendo sección.

### Checklist del DoD
- [x] La comparación del H1 con el título ignora tildes, mayúsculas y puntuación.
- [x] Tests en `tests/test_paper_latex.py`: título y H1 que difieren solo en tildes/mayúsculas/punto final se quitan; un H1 distinto sigue siendo sección.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_paper_latex.py tests/test_article_latex_export_api.py tests/test_csl_bib_verified.py tests/test_docx_export.py` → 93 passed.
