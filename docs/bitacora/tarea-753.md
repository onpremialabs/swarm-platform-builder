# Tarea #753 — Las listas numeradas con subviñetas salen como varios `\begin{enumerate}` de un ítem

## 2026-12-09 — Completada ✅

- **Rama:** `fix/753-listas-numeradas-latex` (desde `origin/develop`)
- **PR:** pendiente de número (→ `develop`)
- **Spec/ADR:** — (exportación LaTeX del paper, `paper_latex.py`)
- **Dependencias:** ninguna

### Dónde estaba el problema
`backend/app/modules/agents/adapters/paper_latex.py`, `markdown_to_latex`: cada línea se
recortaba (`strip()`), así que se perdía la sangría; una línea en blanco cerraba la lista y las
subviñetas (`- ...`) cambiaban el tipo de lista, forzando un `flush_list` por ítem. Resultado: un
`enumerate` por ítem numerado y un `itemize` hermano, no anidado.

### Qué se hizo y por qué
- Los ítems se acumulan como `(sangría, tipo, texto)` y `_render_list` los emite con una pila de
  entornos: un ítem más sangrado abre una sublista dentro del ítem anterior; uno menos sangrado
  cierra los niveles necesarios. Un cambio de tipo al mismo nivel abre otro entorno.
- Una línea en blanco entre ítems ya no parte la lista si lo siguiente es otro ítem (si no, la
  numeración volvía a 1).
- Tests nuevos en `backend/tests/test_paper_latex.py` (`test_t753_*`).

### Definition of Done
- [x] Una lista numerada se emite como un solo `enumerate`, con numeración 1, 2, 3 — `test_t753_lista_numerada_es_un_solo_enumerate_con_sublistas_anidadas`, `..._lineas_en_blanco_...`.
- [x] Las sublistas indentadas se anidan dentro de su ítem — mismo test (orden de `\begin{itemize}` respecto de los ítems).
- [x] Test con esta forma de lista y compilación con TeX donde haya motor — `test_t753_compila_con_tex_si_hay_motor` (se salta sin `pdflatex`; aquí corrió con MiKTeX).

### Verificación
- `python -m pytest -q tests/test_paper_latex.py tests/test_latex_compile.py tests/test_latex_package_zip.py tests/test_article_latex_export_api.py` → 98 passed antes de añadir el test de compilación; `tests/test_paper_latex.py` → 44 passed con `pdflatex` en el PATH (la compilación real no se saltó).
- Suite completa: no concluyente en esta máquina. Dos ejecuciones completas simultáneas compartieron la BD SQLite y dieron fallos espurios («no such table: users»); `tests/test_abstention_state.py` falla igual sin este cambio (verificado con `git stash`). Se verificó el flujo afectado: `test_paper_latex.py`, `test_latex_compile.py`, `test_latex_package_zip.py`, `test_article_latex_export_api.py` en verde. La CI corre la suite completa.

### Fuera de alcance / notas
- Sin cambios en el exportador HTML. Sangrías irregulares (p. ej. 2 y luego 3 espacios) se tratan por comparación de anchura, no por múltiplos fijos.
