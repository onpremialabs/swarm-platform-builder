# Tarea #759 — El PDF no compila con fuentes de varios autores: el .bib une los autores con «, » y bibtex falla

## 2026-12-09 15:50 — Completada ✅

- **Rama:** `fix/759-autores-bib` (desde `origin/develop`)
- **PR:** pendiente de número (se anota en la descripción de la PR)
- **Spec/ADR:** — (SPEC-044 / T32.4 para el exportador LaTeX)
- **Dependencias:** ninguna

### Dónde estaba el problema
`modules/agents/adapters/investigador.py`, `_autores`, unía los autores con «, »; el exportador
(`paper_latex.references_to_bibtex`) y `csl_json` los parten por «;». Sin «;» todo quedaba como un
solo «autor» con muchas comas y bibtex abortaba («Too many commas in name»). Además
`platform/latex_compile.py` solo buscaba líneas `!` (propias de TeX), así que el error de bibtex se
reportaba como «sin mensaje reconocible».

### Qué se hizo y por qué
- `platform/authors.py` (nuevo): contrato único, autores separados por «;» (`join_authors`,
  `split_authors`). La coma no sirve: «Apellido, Nombre» ya la usa.
- Productores al contrato: `investigador._autores`, `literature/verification.py` (ficha del
  candidato y su inverso) y `publication_gate/reference_resolver._enrich`.
- Consumidor: `paper_latex.references_to_bibtex` usa `split_authors` («A and B» en el `.bib`). La
  lista de referencias del paper (Formateador y bloque de omitidas) imprime la cadena tal cual:
  «Freeman, Scott; Eddy, Sarah L.», sin ambigüedad.
- `latex_compile.py`: `summarize_bibtex_log` extrae los errores reales del `.blg` (descarta cabecera,
  avisos y estadísticas) y se usa en el paso de bibtex; el 422 de `paper.pdf` ya cita el mensaje.
- `tests/test_autores_contrato_759.py`: contrato, `.bib`, referencia omitida, resumen del `.blg` y
  dos compilaciones reales (fuente con tres autores; `.bib` roto -> «Too many commas»).

### Definition of Done
- [x] Un único formato de autores y «A and B» en el `.bib` — `platform/authors.py` + productores/consumidor.
- [x] La referencia del paper separa a los autores sin ambigüedad — separador «;».
- [x] El 422 incluye el mensaje real de bibtex/pdflatex — `summarize_bibtex_log`.
- [x] Test del `.bib` con varios autores y compilación donde hay motor — `test_autores_contrato_759.py`.

### Verificación
- `python -m pytest -q tests/test_autores_contrato_759.py tests/test_latex_compile.py tests/test_paper_latex.py` (con MiKTeX 25.12 en PATH, compilación real incluida) → 66 passed.
- `python -m pytest -q` (suite completa, Windows) → 2821 passed, 39 skipped, 2 failed: los conocidos de Windows `test_frontend_gate` (CRLF/node) y `test_no_tracked_databases` (bloqueo de fichero), en código que este cambio no toca.

### Fuera de alcance / notas
- #760 (autores partidos por comas al subir) y #761 (marcadores `[F#]`) no se tocan; `doc_metadata.py` y `formateador.py` quedan intactos.
- Datos ya guardados o fuentes con autores «A, B, C» sin «;» siguen siendo ambiguos; no se reescriben.
