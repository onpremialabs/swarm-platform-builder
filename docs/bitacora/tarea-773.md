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

## 2026-12-13 — Seguimiento: la comilla recta no es una comilla en LaTeX

- **Rama:** `fix/773-comillas-latex` (desde `origin/develop`)
- **PR:** #828 → `develop`
- **Origen:** comentario en la issue #773 ([Errores frecuentes en LaTeX](https://www.texnia.com/latexerr.html)).

### Qué faltaba
`shorthands=off` evitó la `ç`, pero el `.tex` seguía llevando `"`, reservada en LaTeX.

### Qué se hizo y por qué
- `paper_latex.py`: `escape_latex` y `_escape_bib` convierten `"` en ` `` ` o `''` según el contexto,
  también cuando negrita o cursiva parten el texto. En código en línea se emite `\textquotedbl{}`,
  porque ahí la comilla recta es la correcta.
- No se convierten a comillas latinas («»): sería cambiar la tipografía elegida por el autor.
- `shorthands=off` se mantiene.

### Verificación
- Tests de exportación (LaTeX, PDF, DOCX): 362 passed, 1 skipped.
- Documento de muestra compilado con `pdflatex` (MiKTeX): comillas tipográficas en título, resumen y cuerpo.
