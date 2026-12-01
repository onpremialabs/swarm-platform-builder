# Tarea #569 — T27.2 Exportación CSL JSON y .bib desde la biblioteca verificada

## 2026-12-01 14:30 — Completada ✅

- **Rama:** `feat/569-bib-biblioteca-verificada`
- **PR:** la abierta desde esta rama contra `develop` (`Closes #569`)
- **Spec/ADR:** SPEC-039 (AC1, AC4, AC5; Clarifications 2026-12-01 y nota de T27.1), SPEC-044 (exportador), SPEC-032 / ADR-0011 (compuerta, falla cerrada)
- **Dependencias:** #699 (cerrada)

### Qué se hizo y por qué
- **Definición adoptada de «biblioteca verificada»** (no se inventa un concepto): las fuentes del informe de la compuerta
  (`PublicationGateReportModel.sources`, enriquecidas) que `reference_existence` (SPEC-032 AC3/AC4) **resolvió** contra
  Crossref/OpenAlex/DataCite. El criterio solo guarda como evidencia las que NO pasaron (`index` entre las fuentes
  citables), así que verificada = citable cuyo índice no está en esa evidencia. Decisiones conservadoras: informe sin el
  criterio, o criterio no pasado que no dice cuáles -> ninguna se da por verificada; una fuente que comparte URL con una
  no verificada (la deduplicación del Formateador) también se omite. No se usa `citation_support` (eso valida que la cita
  respalde la afirmación, no que la referencia exista) ni el mapa `[F#]`.
- `adapters/paper_latex.py`: `build_latex_export(..., unverified_indexes=)` filtra **antes** de renderizar. `LatexExport`
  gana `references` (lista `(n, fuente)` verificada = **fuente única** de .bib y CSL), `omitted` y `draft`. Las claves
  `ref<n>` conservan su número (no se renumera), así que siguen coincidiendo con el `.tex`. Una cita del texto a una
  referencia omitida se emite como `\citeunv{claves verificadas}{literal}`: el texto se conserva, no se inventa entrada,
  el PDF lleva la marca «[sin verificar]», el `\nocite`/`\bibliography` solo listan verificadas y el `.bib` abre con un
  comentario con las claves omitidas (también un comentario al final del `.tex`). `unverified_indexes=None` es solo
  renderizado (sin filtro); el router lo pasa siempre.
- `adapters/csl_json.py` (nuevo): `references_to_csl(references, draft)`. Determinista (orden por n, claves ordenadas, sin
  fechas), `id` = clave BibTeX. Un nombre solo se parte en `family/given` si lo que sigue a la coma son iniciales; si no,
  `literal` (el resolver a veces deja listas de apellidos). En borrador cada item lleva `note: "BORRADOR ..."`.
- `routers/articles.py`: `_unverified_indexes(report)`; `GET /articles/{id}/paper.csl.json` (misma regla de borradores
  `_export_mode`, `?draft=true`, 409 sin él; cabecera `X-Export-Omitted-References`); `paper.bib` y `paper.csl.json` salen
  del mismo `_latex_export`; `/exports` añade `csl`.
- `adapters/latex_package.py`: el `.zip` incluye `<bib_name>.csl.json` (tras `MANIFEST.json`, así que el orden de las tres
  primeras entradas no cambia) y el manifiesto añade `csl_json` y `omitted_references`. Sigue determinista.
- `output.formats`: **no se toca el esquema**. `csl` se deriva de `latex`, igual que `zip` (T27.1): no hay segundo
  esquema ni migración de `template.yaml`.
- Docs: nota en SPEC-039 (Clarifications) con la definición. `data-retention.md` no cambia (todo bajo demanda, no se guarda).
- Frontend: **fuera** (el menú «Exportar» es T27.7); los endpoints quedan listos.

### Definition of Done
- [x] **AC1** — el `.bib` (y el CSL JSON, y por tanto el `.zip`) solo contiene referencias de la biblioteca verificada;
  `main.tex`, `references.bib` y figuras ya estaban (T27.1) y el `.tex` lo sigue generando el exportador de SPEC-044.
  Tests: `test_el_bib_solo_trae_las_verificadas_y_las_claves_no_se_mueven`,
  `test_toda_clave_del_tex_existe_en_el_bib_y_la_omitida_se_marca`, `test_bib_csl_y_zip_salen_del_mismo_camino`,
  `test_unverified_indexes_del_informe`. Limitación de «plantilla elegida»: sigue siendo el preámbulo `generic` (T27.4).
- [x] **AC4 (heredado)** — CSL JSON pasa por la misma regla: `test_csl_sigue_la_regla_de_borradores_y_es_determinista`.
- [x] **AC5** — referencias hostiles: `test_bibtex_hostil_queda_inerte`, `test_csl_hostil_es_json_valido_y_no_inventa_estructura`,
  `test_export_completo_con_fuente_hostil_no_filtra_comandos`.

### Verificación
- `cd backend && DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q` -> suite completa hasta
  `test_no_tracked_databases`: 1755 passed, 39 skipped, 1 failed (`test_a_fresh_dev_database_is_created_and_migrated`,
  WinError 32, conocido y ajeno). Los ficheros posteriores en orden alfabético se corrieron aparte: 760 passed.
- Tests ajustados porque el contenido del `.zip` y `/exports` cambia: `test_article_latex_export_api.py` (el informe falso
  trae ahora `reference_existence: passed`; `formats` incluye `csl`), `test_article_pdf_api.py`, `test_export_draft_rule.py`,
  `test_latex_package_zip.py` (el zip lleva `references.csl.json`).
- Nuevo: `tests/test_csl_bib_verified.py` (14 tests).

### No verificado / limitaciones
- No se compiló el `.tex` con un motor TeX real (la macro `\citeunv` no se ha probado con `pdflatex`); `bibtex` real tampoco
  se ejecutó sobre el `.bib`. Se comprobó estructura y balance de llaves por tests.
- No se validó el CSL JSON contra el esquema oficial ni con un procesador citeproc.
- La verificación de existencia es la del último informe de la compuerta; si las fuentes cambian sin reevaluar, manda el informe
  (el modo `draft` ya cubre un informe obsoleto).
- Sin frontend (T27.7).
