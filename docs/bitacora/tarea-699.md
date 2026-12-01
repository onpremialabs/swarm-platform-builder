# Tarea #699 — T32.4 Renderizador determinista a LaTeX y BibTeX (plantilla generic)

## 2026-12-01 06:30 — Completada ✅

- **Rama:** `feat/699-renderizador-latex`
- **PR:** pendiente de numerar (ver la PR que cierra #699) → `develop`
- **Spec/ADR:** SPEC-044 (§3 parte B, §4 «Parte B», AC8, AC9, AC10, AC11, AC14)
- **Dependencias:** #696 (T32.1–T32.3). El issue seguía abierto solo porque la PR #694 se
  mergeó sin `Closes #696`; el código (`manuscript.py`, `citation_style.py`, Formateador sin
  pérdida) ya está en `develop` (commit `ea63077`), verificado con git. No se ha tocado ese issue.

### Dónde estaba el problema
No existía salida LaTeX: `paper_layout.py` solo produce HTML. Esta tarea añade el renderizador
puro; los endpoints de descarga (T32.7, #702), el bloque `output:` de `template.yaml` (T32.5,
#700) y el PDF (T32.6) quedan fuera.

### Qué se hizo y por qué
- `backend/app/modules/agents/adapters/paper_latex.py` (nuevo, hermano de `paper_layout.py`):
  - `markdown_to_latex(md, style, refs, asset_resolver, figures)`: mismo subconjunto de Markdown
    que `markdown_to_html` (cabeceras, listas, negrita/cursiva/código, enlaces, imágenes) más
    tablas. Reutiliza `_safe_href` y `_MANUAL_NUMBER_RE` de `paper_layout`.
  - `references_to_bibtex(unique_sources)`: una entrada `@article`/`@misc` por fuente; clave `ref<n>`.
  - `build_latex_export(...)`: ensambla el `.tex` con la plantilla `generic` (título, autores y
    afiliaciones, resumen, índice, secciones numeradas, tablas booktabs, natbib + `.bib`) y
    devuelve `LatexExport(tex, bib, figures)`. Otras plantillas lanzan `ValueError`.
  - **Mapeo de citas a `\cite` sin alterar el texto:** las citas ya convertidas por el Formateador
    (`[n]`, `(n)` Vancouver, superíndices Nature, `(Autor, Año; ...)` APA/Chicago/ACL) se emiten
    literales dentro de `\citeas{ref1,ref2}{<texto literal>}`, macro de la plantilla que imprime
    exactamente ese texto y registra la clave con `\nocite`. Las claves son `ref<n>` con `n` el
    número de la bibliografía determinista (el mismo que el Formateador imprime). Se añade
    `\nocite{ref1,...}` en orden antes de `\bibliography` para que `unsrtnat` numere igual que el
    texto. Una cita que no casa con ninguna referencia queda como texto, sin clave (no se inventa).
    Limitación conocida: las citas narrativas «Autor et al. (Año)» del estilo ACL no se enlazan.
  - **Misma regla de fuentes que la bibliografía impresa (AC11):** el `.bib` se genera con
    `_build_references` del Formateador (SPEC-032/AC2: incompletas no se emiten, sintéticas
    fuera, deduplicación por URL).
  - La lista de referencias impresa en el texto se sustituye por `\bibliography`; lo que haya
    tras ella (apéndice) se conserva, vía `split_references_section`.
  - **Seguridad (AC10):** `escape_latex` neutraliza `\ & % $ # _ { } ~ ^ < > | [ ]` (los corchetes
    evitan argumentos opcionales espurios tras `\item`/`\\`); en BibTeX las llaves van como
    `\textbraceleft{}` porque BibTeX cuenta llaves sin mirar la barra. Se descartan caracteres de
    control. Los enlaces solo salen como `\href` con esquema permitido y sin `\ { } ^ | " < >` ni
    espacios; si no, se conserva el texto sin ancla. Las cabeceras no llevan citas ni enlaces
    (van al índice). La plantilla fija los paquetes y no contiene `\input`/`\include`/`\write`.
  - **Imágenes (AC14):** solo si `asset_resolver` devuelve un `data:image/png|jpeg` del almacén;
    los bytes se devuelven en `LatexExport.figures` (`figures/fig-<sha1>.png`). Una URL remota,
    otro tipo MIME o una referencia no resuelta se omiten; el módulo no importa ningún cliente de
    red (hay un test que lo comprueba).
- `backend/tests/test_paper_latex.py` (nuevo, 35 tests).

### Definition of Done
- [x] **AC8** (parte de esta tarea) — `build_latex_export` genera `.tex` y `.bib` sin LLM;
  `test_ac8_no_llm_is_called` sustituye `call_llm` por una función que falla. La descarga por API
  es T32.7 (#702).
- [x] **AC9** — `test_ac9_headings_and_paragraphs_in_order` compara el contenido del `.tex`, tras
  retirar los comandos LaTeX, con el texto de entrada; `test_ac9_full_document_contains_every_block`
  comprueba el documento completo y el orden.
- [x] **AC10** — `test_ac10_*`: los diez caracteres especiales se escapan y 12 cargas hostiles
  (`\write18`, `\input`, `\include`, `\immediate`, `\openin`, `\catcode`, `^^5c`, cierre de
  documento...) inyectadas en título, autores, resumen, cabeceras, párrafos, listas, tablas,
  enlaces, imágenes y bibliografía no producen ningún comando fuera de la lista permitida.
- [x] **AC11** — `test_ac11_*`: una entrada `.bib` por referencia impresa, incompleta/sintética/
  duplicada no se emite, claves `ref<n>` coherentes con las citas del `.tex` en los estilos
  numérico, Vancouver, Nature y autor-año.
- [x] **AC14** — `test_ac14_*`: tablas a `tabular` booktabs con las mismas celdas y alineación;
  imagen solo si está almacenada; la red está bloqueada en el test y no se descarga nada.

### Verificación
- `cd backend && DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest tests/test_paper_latex.py -q`
  → 35 passed.
- Suite completa de backend (`python -m pytest -q -x`): 1635 passed, 38 skipped y 1 fallo conocido ajeno en Windows (`test_no_tracked_databases::test_a_fresh_dev_database_is_created_and_migrated`, WinError 32); `-x` detuvo la corrida ahi, asi que el resto de ficheros (orden alfabetico posterior) se ejecuto aparte: 710 passed. Se enlazo `frontend/node_modules` con una junction para los tests que lo necesitan (no se versiona).
- NO se ejecutó: compilación con un motor TeX (no hay motor en el entorno ni se añade; el `.tex`
  no se ha compilado, la corrección sintáctica de la plantilla se ha verificado por inspección),
  `npm run build` (no se toca frontend).

### Fuera de alcance / notas
- Endpoints `paper.tex`/`.bib` y UI (T32.7), bloque `output:` en `template.yaml` (T32.5), PDF (T32.6).
- Autores con formato «Apellido N, Apellido N» se emiten como un solo campo entre llaves salvo que
  vengan separados por `;` (se unen con `and`).
- La numeración manual de cabeceras («3. Método») se elimina porque LaTeX numera las secciones
  (mismo criterio que el HTML de ACL).
