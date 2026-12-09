# Tarea #742 — El .tex exportado no es un paper compilable (título como \section, sin abstract, \author vacío)

## 2026-12-09 08:10 — Completada ✅

- **Rama:** `fix/742-tex-paper-compilable` (desde `origin/develop`)
- **PR:** ver PR de la rama (`Closes #742`)
- **Spec/ADR:** SPEC-044 parte B (exportador LaTeX), SPEC-039 (borradores), ADR-0013 (autoaprobación), ADR-0014 (PDF)
- **Dependencias:** ninguna (#743 y #744 ya estaban en `develop`; no toca `redactor.py` ni `draft_integrity.py`, que están en la PR #745)

### Qué se hizo y por qué
- Causa: el texto formateado que sale del pipeline abre con `# <título>` y una sección `## Resumen`,
  mientras `articles.abstract` queda vacío. `build_latex_export` ponía `\title` bien, pero convertía
  también esas dos cabeceras a `\section`, y sin `abstract` guardado no emitía el entorno.
- `adapters/paper_latex.py`: nueva `split_front_matter(body, title)`. Quita el H1 inicial **solo si
  coincide con el título** y la primera sección llamada Resumen/Abstract/Resumo (hasta la siguiente
  cabecera de igual o mayor rango). Si `article.abstract` está vacío, ese texto se emite como
  `\begin{abstract}`; si no, manda el campo y la sección del cuerpo no se duplica. El resto del texto
  no se toca (un «Resumen ejecutivo» sigue siendo sección).
- `routers/articles.py`: `_export_authors` — autores registrados del artículo; si no hay, la persona
  que lo creó (`author_id`, dato del registro; no se inventa nada). Lo usan el `.tex`, el `.docx` y el
  hash de versión (`_export_version(..., authors=)`), para que .zip y .docx sigan compartiendo identidad.
- Bibliografía: el exportador ya emitía `\bibliography{...}` y un `.bib` con las fuentes que la
  compuerta resolvió (`reference_existence`); las no verificadas se omiten a propósito (SPEC-032,
  falla cerrada). El `.bib` de 155 bytes del informe son las fuentes ficticias, que no resuelven en
  Crossref/OpenAlex: comportamiento correcto, no un bug. Se añade test con fuentes verificadas.

### Decisión: PDF y recorrido con un solo usuario (sin cambios de configuración ni de reglas)
- **PDF:** `paper-cientifico` sigue con `output.formats: [html, latex]`. `pdf` compila en un sandbox con
  el TeX Live de la imagen Docker (ADR-0014) y es decisión explícita de cada despliegue; activarlo en
  la plantilla del proyecto lo impondría a quien no tiene motor TeX. Quien lo quiera pone
  `formats: [html, latex, pdf]` (el endpoint y las plantillas con `formats: [latex, pdf]` ya existen).
  Un despliegue con TeX Live puede además compilar el `.zip` descargado (ahora con `\title`, `abstract`
  y `\author` correctos).
- **Una sola persona:** la autoaprobación sigue bloqueada (403; ADR-0013, revisión independiente) y no
  se toca. El recorrido de prueba con un usuario llega hasta el **borrador** (`?draft=true`, con marca
  de agua `BORRADOR`); la exportación **final** exige que la apruebe otra persona (revisor/admin
  distinto de quien lanzó el pipeline). Con dos usuarios de prueba el recorrido completo funciona.

### Definition of Done
- [x] Título → `\title`, resumen → `abstract`, autor del artículo en `\author`.
- [x] Con fuentes verificadas, el `.tex` incluye bibliografía (`\bibliography` + `.bib` con entradas). La
      compilación con un motor TeX real la cubre `tests/test_latex_compile.py` cuando hay `pdflatex`
      (se salta si no; no había motor en este entorno, así que no se compiló aquí).
- [x] Decisión sobre PDF y recorrido con un solo usuario, documentada (arriba).

### Verificación
- `python -m pytest -q tests/test_paper_latex.py tests/test_article_latex_export_api.py` → 47 passed
  (nuevos: título/resumen/abstract, abstract explícito sin duplicar, sin falsos positivos, autor por defecto).
- Export/zip/docx/plantillas: 295 passed, 2 skipped (antes de añadir los tests nuevos).
- Suite completa: 2768 passed; 2 fallos ajenos al cambio y que ya fallan sin él en este entorno Windows (`test_frontend_gate::...con_node`, `test_no_tracked_databases::test_a_fresh_dev_database_is_created_and_migrated`).

### Notas
- Fuera de alcance: compilar PDF en CI, cambiar `output.formats`, regla de autoaprobación.
