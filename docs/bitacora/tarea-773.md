# Tarea #773 — El PDF en español convierte `"c` en `ç`

## 2026-12-10 — Completada ✅

- **Rama:** `fix/773-babel-sin-abreviaturas` (desde `origin/develop`)
- **PR:** #775 → `develop` (`Closes #773`)
- **Spec/ADR:** SPEC-044 (exportador LaTeX), sin cambios de contrato
- **Dependencias:** ninguna

### Dónde estaba el problema
`paper_latex.py`, `_PREAMBLE_TAIL`: `babel` con `spanish` (añadido en #767) activa `"` como
abreviatura, así que `"computational steering"` salía como `çomputational steering"`.

### Qué se hizo y por qué
- `\usepackage[<idioma>,shorthands=off]{babel}`: solo se quiere `babel` para los rótulos; ninguna
  abreviatura debe reinterpretar el texto del artículo. Vale para todos los idiomas.
- Goldens `tests/golden/generic_*.tex`, hash del manifiesto y `test_paper_latex.py` actualizados.

### Verificación
- Tests de exportación LaTeX: 250 passed, 1 skipped.
- Paper real recompilado con MiKTeX: `"computational steering"` sale literal; «Resumen» e «Índice»
  se mantienen.
