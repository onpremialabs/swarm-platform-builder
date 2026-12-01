# Tarea #571 — T27.4 Catálogo de plantillas de revista/congreso que amplía output.template de SPEC-044, validado al cargar

## 2026-12-01 15:44 — Completada ✅

- **Rama:** `feat/571-catalogo-plantillas`
- **PR:** la abierta desde esta rama contra `develop` (`Closes #571`)
- **Spec/ADR:** SPEC-039 (AC6, AC5 exigido a todo lo nuevo, §4 «Plantillas versionadas», riesgo de licencias), SPEC-044 (`output:`, AC10/AC12), ADR-0014 (motor TeX y modelo de amenaza)
- **Dependencias:** #568 y #700, cerradas

### Dónde estaba el problema
`output.template` solo admitía `generic` (`platform/projects/output.py`, `PLANTILLAS_SOPORTADAS`) y el preámbulo
de `generic` era una constante dentro del renderizador (`adapters/paper_latex.py`, `_PREAMBLE`). Añadir una plantilla
exigía tocar Python y no había dónde declarar su nombre, licencia ni procedencia.

### Qué se hizo y por qué
- **Forma del catálogo (decisión): un bloque `templates:` dentro de `output:`**, no un esquema aparte. `output.template`
  sigue siendo un id; los válidos pasan a ser `generic` (incorporada, siempre) más los ids de `output.templates`.
  Sin catálogo, nada cambia: `alejandria-magazine` y `paper-cientifico` cargan igual.
  ```yaml
  output:
    formats: [html, latex]
    template: generic              # generic | id del catálogo
    templates:
      - id: two-column             # [a-z0-9-], máx. 40; "generic" está reservado
        name: Dos columnas
        formats: [latex, pdf]      # solo los que usan plantilla (por defecto ambos); docx/html no usan
        preamble: export/two-column.tex     # bajo <proyecto>/export/
        files: [export/x.sty]      # opcional (.sty/.cls, máx. 8), viajan en el .zip
        license: Apache-2.0        # obligatoria si se incluye contenido
        source: Autoría propia ...  # procedencia, obligatoria si se incluye contenido
      - id: ieee-conference        # solo enlace: sin preamble, con official_url
        name: IEEE conference (plantilla oficial)
        official_url: https://...
  ```
- `platform/projects/output.py`: `TemplateEntry`, `GENERIC`, `OutputConfig.templates/available()/get()/default`,
  `parse_output(crudo, raiz)`. Valida **al cargar**: id mal formado, reservado o duplicado; claves desconocidas; formato que
  la plantilla no soporta; `output.template` fuera del catálogo, que apunta a una entrada solo-enlace o que no cubre los
  formatos `latex`/`pdf` que declara el proyecto; `official_url` no https; ruta de `preamble`/`files`. El contenido se
  **lee en la carga** y viaja ya en memoria: lo validado es exactamente lo que se compila y no hay lectura de disco ni TOCTOU
  al exportar. `loader.py` pasa `raiz` y convierte `OutputConfigError` en `TemplateError`.
- **Rutas seguras (no relativas al cwd):** la ruta debe ser `export/<fichero>` relativa al proyecto, sin `..`, `.`/vacíos,
  barra invertida, `:`, NUL ni absoluta; se resuelve contra `<raíz del proyecto>/export` (la raíz sale del cargador, no del
  cwd) y se exige que el destino resuelto quede **dentro** (cubre symlinks), extensión `.tex` (preámbulo) o `.sty/.cls`
  (ficheros), nombre plano `[A-Za-z0-9._-]`, tamaño ≤ 32 KB, UTF-8.
- `platform/projects/tex_safety.py` (nuevo): validación del contenido TeX (ver «Modelo de confianza»).
- `adapters/paper_latex.py`: `_PREAMBLE` se parte en `_PREAMBLE_HEAD` + `_PREAMBLE_TAIL` (concatenados dan **exactamente**
  la misma cadena). `build_latex_export(template=...)` acepta `"generic"` o una `TemplateEntry`; con una plantilla del
  catálogo el `.tex` lleva su preámbulo + la cola fija de la plataforma (`\DeclareUnicodeCharacter` y las macros `\citeas` y
  `\citeunv`, que el cuerpo necesita y la plantilla **no** puede omitir ni cambiar) y la marca de agua de borrador se añade
  igual. `LatexExport.template_files` (vacío para `generic`).
- `adapters/latex_package.py`: el zip incluye `template_files` tras las figuras, en orden alfabético y con nombre revalidado
  (no pueden pisar `main.tex` ni el `.bib`). Para `generic` no cambia ni un byte. `platform/latex_compile.py`: escribe esos
  ficheros en el directorio de trabajo del PDF (nombre plano y extensión revalidados).
- **Hash de versión:** `TemplateEntry.identity` es `generic` para la incorporada (el hash de T27.1 no se mueve) y
  `<id>@<sha256 del contenido>` para las del catálogo: cambiar el preámbulo cambia la versión aunque el id sea el mismo.
  El `MANIFEST.json` sigue declarando `template: <id>` y, solo para plantillas del catálogo, `template_license` y
  `template_source`.
- `routers/articles.py`: `_resolve_template` (`?template=<id>` en `paper.tex`, `paper.zip`, `paper.pdf`): id con forma
  `[a-z0-9-]{1,40}` y presente en el catálogo **ya cargado**; si no, **422** `unknown_template` con la lista de ids
  disponibles, sin eco del valor y sin tocar el filesystem; plantilla que no soporta el formato → 422
  `template_format_unsupported`. La regla de borradores (`_export_mode`) **no se duplica**: sigue siendo la única
  comprobación dentro de `_latex_export` (409 sin `?draft=true`). `GET /exports` añade `templates` (id, name, license, source,
  formats, default) y `official_templates` (solo enlace). `paper.bib`, `paper.csl.json` y `.docx` usan la del proyecto (el
  `.bib`/CSL no dependen de la plantilla).
- **`.docx`: la plantilla no aplica.** Se documentó en `docx_export.py`: usa siempre sus estilos básicos propios y `template`
  solo queda anotado en `docProps/custom.xml`. Se descartó aplicar estilos por plantilla: un `.docx` por revista es otro
  trabajo (SPEC-039 lo marca como límite de fidelidad).
- `backend/projects/paper-cientifico/template.yaml` + `export/two-column.tex`: ver «Licencias».
- Docs: README (fila del Publicador), SPEC-039 (nota T27.4), SPEC-044 (comentario del esquema). `data-retention.md` no cambia:
  nada se guarda. Frontend: sin cambios (selector = T27.7).

### Modelo de confianza (AC5)
- **Del artículo:** nada de su texto entra en el preámbulo; sigue pasando entero por `escape_latex` (test:
  `\write18`/`\input` en título, resumen y cuerpo salen inertes con una plantilla del catálogo).
- **De la plantilla:** es **dato del equipo**, versionado en el repo y revisado en PR (no la sube la persona usuaria ni la
  genera el modelo). Aun así es contenido que TeX **ejecuta** en el servidor, así que se valida al cargar y falla cerrada;
  el motor (ADR-0014: `-no-shell-escape`, `openin_any=p`, `openout_any=p`, entorno limpio, tiempos y tamaños) es la segunda
  línea, no la primera. No se da por buena una plantilla solo porque «es nuestra».
- **Qué rechaza `tex_safety.validar_tex`** (análisis léxico, no un intérprete de TeX): (1) cualquier comando cuyo nombre
  contenga `write`, `immediate`, `input`, `openin`, `openout`, `readline`, `catcode`, `csname`, `scantokens`, `shellescape`,
  `directlua`, `luaexec`, `latelua`, `includegraphics`, `graphicspath`, `verbatiminput`, `lstinput`, `bibliography`,
  `iffileexists`, los exactos `read/include/includeonly/closein/closeout/special/nocite/import/subfile/...` y todo `\pdf*` y
  `\lua*` (sin distinguir mayúsculas; cubre `\@@input`, `\InputIfFileExists`, `\newwrite`, `\closeout`...); (2) la notación
  `^^` (permite escribir `\write` sin escribirlo) y los caracteres de control/NUL; (3) `\usepackage`/`\RequirePackage`/
  `\documentclass`/`\LoadClass` que no se puedan analizar (macros, varias líneas) o que nombren algo fuera de la lista
  cerrada de clases y paquetes estándar de TeX Live de la imagen (o de los `.sty/.cls` que la propia plantilla aporta);
  (4) en el preámbulo, además: `\begin`/`\end`, comandos con `@`, no empezar por `\documentclass`, más de una clase, y no
  cargar natbib exactamente como `\usepackage[__NATBIB__]{natbib}`; (5) más de 32 KB. Los comentarios `%` se ignoran y
  un `\%` no abre comentario.
- **Límites reconocidos:** no demuestra que un preámbulo sea inocuo (p. ej. bucles infinitos de macros o consumo de memoria
  los acota solo el motor: tiempo y tamaño de ADR-0014). Ampliar la lista de paquetes es un cambio de código revisado a
  propósito.
- **Tests adversariales** (`tests/test_export_template_catalog.py`): 36 cargas maliciosas (`\write18`, `\immediate`,
  `\input /etc/passwd`, `../`, `\openin/\openout/\read`, `\catcode`, `\csname wri\string te18`, `\scantokens`, `\special`,
  `\directlua`, `\pdf*`, `\@@input`, `\includegraphics`, `\bibliography`, `\IMMEDIATE\WRITE18`, `^^77`, NUL, paquetes y
  clases no listados, `\usepackage` con macro o partido en líneas) rechazadas por la validación y, las 26 primeras, también
  extremo a extremo al cargar un proyecto; rutas `../`, absolutas, `C:/`, barra invertida, `//`, NUL, fuera de `export/`,
  extensión errónea; ficheros `.sty` hostiles o con nombre raro; nombres hostiles en `build_zip`; ids de `?template=` como
  `../../etc/passwd`, `mia/../generic`, 500 caracteres, NUL (422 y **cero** aperturas de fichero, comprobado interceptando
  `open`/`read_bytes`/`read_text`).

### Licencias
- **No se copia ninguna clase ni plantilla oficial de congreso o revista.** Se entrega el mecanismo y **una** plantilla de
  ejemplo, `two-column` (en `paper-cientifico`, `backend/projects/paper-cientifico/export/two-column.tex`): autoría propia,
  Apache-2.0 (la del repo), 18 líneas basadas solo en `article` + `twocolumn` y paquetes de TeX Live ya presentes en la
  imagen (`geometry`, `microtype`, `multicol`, `natbib`...). No es la plantilla de ningún evento.
- Para oficiales, el catálogo admite una entrada **solo-enlace** (`official_url`, sin `preamble`): se lista en
  `/exports` (`official_templates`) pero no se puede elegir ni se incluye nada. Como ejemplo se declara
  `ieee-conference` apuntando a la página de plantillas de IEEE (sin afirmar licencia). Quien necesite la oficial la
  descarga de su fuente y, si su licencia lo permite, la añade como plantilla propia (`files`).
- Mitiga el riesgo «Licencias de plantillas de congreso» de SPEC-039 §5.

### Definition of Done
- [x] **AC6** — *Given* el catálogo como dato del proyecto *When* se añade una plantilla *Then* basta con registrarla en
  `template.yaml` (más su fichero bajo `export/`) y se valida al cargar, sin tocar Python
  (`test_anadir_una_plantilla_es_declararla_en_el_yaml_sin_tocar_python`, `test_entradas_invalidas_fallan_al_cargar`,
  `test_ids_duplicados_fallan`, `test_template_debe_estar_en_el_catalogo`, `test_template_que_no_soporta_un_formato_declarado_falla`,
  `test_rutas_fuera_de_export_se_rechazan`). El catálogo **amplía** `output.template`: valores válidos = plantillas
  registradas; sin segundo esquema (`output.templates` vive en `output:` y lo valida el mismo `parse_output`).
- [x] **AC5 (exigido a todo lo nuevo)** — validación de contenido TeX y corpus adversarial (arriba); el texto del artículo
  sigue escapado con una plantilla del catálogo.
- [x] **No regresión de `generic`** — el `.tex` de `generic` (apa/ieee × final/borrador) es idéntico byte a byte a ficheros
  dorados generados con el código **anterior** al cambio (`tests/golden/`), y el `MANIFEST.json` y la lista de entradas del
  zip también; el zip sigue siendo determinista.
- [x] `/exports` lista las plantillas (id, nombre, licencia); `?template=` validado contra el catálogo (422); regla de
  borradores reutilizada, no duplicada (`test_la_regla_de_borradores_se_aplica_igual_con_plantilla`).

### Verificación
Ejecutada desde `backend/` con `DEBUG=true SECRET_KEY=ci-secret-not-for-prod`:
- `python -m pytest tests/test_export_template_catalog.py -q` → 133 passed, 1 skipped (symlink: sin permiso en Windows).
- Suite completa (`python -m pytest -q`, una sola pasada, sin `-x`) → 2664 passed, 40 skipped, 3 failed: `test_no_tracked_databases`
  (WinError 32, conocido y ajeno) y dos tests que fijaban el contrato anterior y se actualizaron tras la pasada:
  `test_exports_lists_formats_of_the_project` (`/exports` gana `templates` y `official_templates`) y
  `test_no_hay_forma_de_pedir_final_por_parametro_ni_cabecera` (`paper.tex`/`paper.pdf` ganan `?template`, que no decide
  final/borrador). Tras corregirlos se repitieron los tests afectados (`test_article_latex_export_api`, `test_export_draft_rule`,
  `test_export_template_catalog`, `test_latex_package_zip`, `test_paper_latex`, `test_docx_export`, `test_latex_compile`,
  `test_project_output_block`, `test_project_template`, `test_csl_bib_verified`, `test_article_pdf_api`) → 361 passed, 2 skipped.
- `python scripts/validate_specs.py` → `[OK] Specs SDD validas.`

### No verificado
- **No se compiló la plantilla de ejemplo con TeX real**: no hay `pdflatex` en esta máquina. Está construida solo con la
  clase `article` y paquetes que ya usa `generic` o que están en `texlive-latex-recommended/-extra` (`microtype`,
  `multicol`), pero su compilación en la imagen Docker queda por comprobar (junto a la verificación de `pdf` de ADR-0014).
  Un test comprueba que el `.tex` compuesto tiene un solo `\documentclass`, natbib resuelto y las macros de cita antes de
  `\begin{document}`.
- **El test del symlink se salta en Windows sin privilegios**; la defensa (comparar la ruta *resuelta* con `export/`) se
  ejercita igualmente con `..`, absolutas y demás, pero el caso symlink queda a la CI (Linux).
- La ruta de `.sty/.cls` propios de una plantilla se prueba en el zip y en la validación, no compilada.
- La lista de paquetes permitidos supone la imagen del backend de ADR-0014; no se contrastó contra un TeX Live real.
- Frontend sin tocar (T27.7): `npm run build` no aplica.

### Fuera de alcance
- Selector de plantilla en la UI y menú «Exportar» (T27.7).
- Estilos por plantilla en el `.docx`.
- Plantillas oficiales de revistas/congresos incluidas en el repo (licencias).
