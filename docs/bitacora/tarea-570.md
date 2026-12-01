# Tarea #570 — T27.3 Exportador .docx con estructura IMRaD y estilo de citas

## 2026-12-01 14:45 — Completada ✅

- **Rama:** `feat/570-exportador-docx`
- **PR:** la abierta desde esta rama contra `develop` (`Closes #570`)
- **Spec/ADR:** SPEC-039 (AC2, AC3, AC4, AC5; Clarifications 2026-12-01, notas de T27.1/T27.2), SPEC-044 (`LatexExport`, `output:`), SPEC-020 (cadena de suministro), SPEC-032 / ADR-0011 (verificadas, falla cerrada)
- **Dependencias:** ninguna

### Dónde estaba el problema
El manuscrito solo salía en `.tex`/`.bib`/`.pdf`/`.zip`/CSL JSON (`routers/articles.py`). Un equipo que necesita
Word tenía que rehacer el texto a mano. No había exportador `.docx` ni un valor `docx` en `output.formats`.

### Qué se hizo y por qué
- **Decisión de dependencia (registrada): NO se añade `python-docx`.** El OOXML se genera a mano con `zipfile` en
  `backend/app/modules/agents/adapters/docx_export.py`. Motivos: (1) no toca `requirements.in`/lock con hashes ni
  `pip-audit` (SPEC-020); (2) `python-docx` arrastra `lxml` (extensión nativa) y no garantiza bytes estables; a mano
  controlamos orden de partes, fechas y compresión, lo que exige AC3; (3) el subconjunto que necesitamos
  (títulos, párrafos, runs, tabla simple, cabecera) es pequeño. Coste: no se prueba contra Word aquí (ver «No verificado»).
- `docx_export.py` (nuevo): `build_docx(export, title, authors, abstract, body_markdown, scientific_format, date,
  version, template, draft)`. Reutiliza la gramática inline y la resolución de citas del exportador LaTeX
  (`_Ctx`, `_next_cite`, `_citation_keys`, `_split_row`), sin segunda implementación.
  - **Estructura (AC2):** `Title`, autores (nombre, afiliación, email), fecha, resumen (`Heading 1` «Resumen»/«Abstract» según
    el estilo, igual que el `.tex`) y cuerpo con las cabeceras Markdown como estilos `Heading 1..` de Word (`#`/`##` =
    sección, `###` = subsección, igual que el `.tex`; se quita la numeración manual). La lista de referencias es la que
    imprimió el Formateador en el estilo de cita elegido, una entrada por párrafo con sangría francesa (`Reference`).
  - **Citas y verificadas (T27.2):** las citas se conservan literales; una cita a una referencia no verificada lleva
    «[sin verificar]» (superíndice, negrita) y la entrada correspondiente de la lista también (si la lista tiene una entrada
    por referencia; si no, nota final con las claves). No se inventa ninguna entrada.
  - **Determinismo (AC3):** orden fijo de partes, fechas `1980-01-01` en el zip y en `docProps`, permisos y sistema
    creador fijos, DEFLATE nivel 9, sin ids aleatorios ni fecha de generación. El hash de versión es el de
    `latex_package.version_hash` y va en `docProps/custom.xml` (`ExportVersionSha256`, `ExportMode`) y en `X-Export-Version`.
  - **Seguridad (AC5):** todo texto pasa por `xml_text`, que **descarta** lo que XML 1.0 no admite (NUL, controles,
    sustitutos sueltos, U+FFFE/U+FFFF) y escapa `& < > " '` (`]]>` queda `]]&gt;`). Nada del artículo entra en nombres de
    etiqueta, atributos ni rutas del zip (partes constantes; las figuras ni se escriben).
  - **Borrador (AC4):** banner `DraftBanner` al inicio, cabecera «BORRADOR» en cada página (`header1.xml`) y
    palabra clave del documento.
- `paper_latex.py`: `LatexExport.all_refs` (n → fuente, verificadas o no), para que el `.docx` resuelva las citas con las
  mismas referencias que el `.tex`. Cambio aditivo.
- `routers/articles.py`: `GET /articles/{id}/paper.docx` (misma regla `_export_mode`: 409 sin `?draft=true`, sufijo
  `-borrador`; cabeceras `X-Export-Version`, `X-Export-Omitted-References`, `X-Docx-Figures-Omitted`); `_export_version`
  (una sola identidad de versión para `.zip` y `.docx`; el `.zip` la usa ahora); `/exports` lista `docx` y funciona en un
  proyecto que declara `docx` sin `latex`.
- **`output.formats`: `docx` es un valor nuevo** (`platform/projects/output.py`, `FORMATOS_SOPORTADOS`), validado al cargar
  con el mismo esquema. A diferencia de `zip`/CSL (derivados de `latex`), el `.docx` no depende de LaTeX ni de motor TeX, así
  que un proyecto puede ofrecerlo solo; derivarlo de `latex` lo habría hecho depender de algo que no usa.
  `backend/projects/alejandria-magazine/template.yaml` pasa a `formats: [html, latex, docx]` (Python puro, sin motor, misma
  regla de borradores). README y SPEC-039/SPEC-044 actualizados.
- Tests: `tests/test_docx_export.py` (nuevo), `test_project_output_block.py` (docx válido, `odt` como desconocido, Alejandría
  declara docx), `test_article_latex_export_api.py` (`/exports` incluye `docx`).
- `data-retention.md` no cambia: se genera bajo demanda, no se guarda nada. Frontend: sin cambios (menú «Exportar» es T27.7).

### Definition of Done
- [x] **AC2** — el `.docx` conserva la estructura IMRaD como estilos Heading de Word, las citas literales y la lista de
  referencias en el estilo del artículo (`test_conserva_la_estructura_imrad…`, `test_citas_literales_y_lista…`,
  `test_estilo_autor_anio…`, tablas/listas, no verificadas).
- [x] **AC3** — mismos bytes para el mismo contenido (`test_dos_exportaciones_identicas…`,
  `test_endpoint_repetido_mismos_bytes…`, `test_zip_sin_marcas_de_tiempo…`); el hash de versión está en `docProps/custom.xml`
  y en `X-Export-Version`, y coincide con el del `.zip`.
- [x] **AC4 (heredado de T27.5)** — mismo 409/`?draft=true`, banner, cabecera y `-borrador`.
- [x] **AC5 (exigido a todo exportador nuevo)** — corpus adversarial parametrizado (inyección de etiquetas WordprocessingML,
  `]]>`, NUL y controles, entidades/DOCTYPE, U+FFFE, rutas `../`) en título, autores, resumen, cuerpo, cabeceras, tablas,
  listas, enlaces, figuras y referencias: cada parte es XML bien formado, las etiquetas son solo las que emite el módulo, el
  esqueleto no cambia con texto hostil y el zip no gana partes.

### Verificación
- `cd backend && DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest tests/test_docx_export.py tests/test_project_output_block.py -q` → 46 passed.
- Suite completa (`python -m pytest -q`, una sola pasada) → 2532 passed, 39 skipped, 2 failed: `test_no_tracked_databases`
  (WinError 32, conocido y ajeno) y `test_exports_lists_formats_of_the_project`, que esperaba `/exports` sin `docx`; se
  corrigió el valor esperado tras la pasada y se re-ejecutó junto a los tests de exportación afectados
  (`test_article_latex_export_api`, `test_docx_export`, `test_project_output_block`, `test_article_pdf_api`,
  `test_export_draft_rule`, `test_latex_package_zip`, `test_csl_bib_verified`) → 152 passed.
- `python scripts/validate_specs.py` → `[OK] Specs SDD validas.`
- Cada parte del `.docx` se parsea con `xml.etree`; el zip pasa `testzip()`.

### No verificado
- **No se abrió en Word ni en LibreOffice**: no hay ninguno instalado en esta máquina. La validez del OOXML (relaciones,
  estilos, cabecera) se comprobó solo como zip + XML bien formado. **Abrir un `.docx` real en Word antes de dar la tarea por
  buena para usuarios finales.** `python-docx` tampoco está instalado, así que no hay lector alternativo.

### Fuera de alcance / límites de fidelidad
- **Figuras: fuera** (marcador `[Figura: texto alternativo]`, `X-Docx-Figures-Omitted`); el `.zip` sí las lleva. Incrustarlas
  exige leer dimensiones y relaciones por imagen.
- Listas como párrafos con viñeta/número en texto (sin `numbering.xml`); enlaces como texto + URL (no hipervínculos);
  tablas con bordes simples sin anchos ni celdas combinadas; sin tabla de contenido ni numeración de secciones; ecuaciones
  como texto; sin plantillas por revista (T27.4).
- Si el cuerpo no trae sección de referencias pero hay referencias verificadas, el `.docx` no genera una lista propia (el
  Formateador siempre la imprime).
