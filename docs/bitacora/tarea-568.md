# Tarea #568 — T27.1 Paquete .zip reproducible (main.tex, plantilla, references.bib y figuras) con hash de versión

## 2026-12-01 13:00 — Completada ✅

- **Rama:** `feat/568-zip-reproducible`
- **PR:** la abierta desde esta rama contra `develop` (`Closes #568`)
- **Spec/ADR:** SPEC-039 (AC1, AC3, AC5; Clarifications 2026-12-01), SPEC-044 (exportador LaTeX), ADR-0011, ADR-0014 (sin cambios)
- **Dependencias:** #699 (mergeada)

### Qué se hizo y por qué
- `backend/app/modules/agents/adapters/latex_package.py` (nuevo): `build_zip(export, version, template, draft)` y
  `version_hash(...)`. Empaqueta el `LatexExport` de SPEC-044 sin generar LaTeX propio. Entradas en orden fijo:
  `main.tex`, `<bib_name>.bib`, `MANIFEST.json`, `figures/*` (por nombre). Determinista: `date_time` 1980-01-01,
  permisos `0644` y `create_system` fijos, DEFLATE nivel 9, JSON canónico, sin fechas de generación.
- `backend/app/routers/articles.py`: `GET /articles/{id}/paper.zip` (`?draft=true` como consentimiento, igual que
  `paper.tex`). Reutiliza `_latex_export`, que ya llama a `_export_mode`/`decide_export_mode`: **no hay una segunda
  comprobación de la regla de borradores**. Un no-final sin `draft=true` da 409; con él sale `…-borrador.zip` con
  marca de agua. La cabecera `X-Export-Version` repite el hash. `/exports` añade `zip` a `formats`.
- Decisión sobre `output:`: **no se añade `zip` al esquema**. El zip es el mismo export de `latex` empaquetado, así
  que lo autoriza `output.formats: [latex]` (si el proyecto no declara `latex`, 404 como en `paper.tex`). Evita un
  segundo esquema y no obliga a migrar los `template.yaml`. Nota en SPEC-039 (Clarifications).
- Seguridad (AC5): `build_zip` valida cada nombre de figura con `fullmatch` contra una lista cerrada
  (`[A-Za-z0-9._-]`, `.png|.jpg`, sin separadores ni `..`) y exige que el `.tex` la referencie
  (`figures/<nombre>`); el nombre de la `.bib` igual. Si algo no cumple: `PackageError` -> 422, no se escribe.
  Un test parametrizado encontró que `re.match` con `$` aceptaba `fig.png\n`; se corrigió con `fullmatch`.
- Hash de versión: sha256 de `{título, resumen, cuerpo, autores, formato científico, plantilla}` en JSON canónico
  (no incluye el modo final/borrador: es la identidad del contenido). Va en `MANIFEST.json` (junto al sha256 de
  cada fichero), en la cabecera `X-Export-Version`.
- Tests existentes ajustados solo porque `/exports` ahora lista `zip` (`test_article_latex_export_api.py`,
  `test_article_pdf_api.py`, `test_export_draft_rule.py`).
- Datos y retención: los paquetes se generan bajo demanda y no se guardan; `data-retention.md` no cambia.
- Frontend: **no se toca** (el menú «Exportar» es T27.7); el endpoint queda listo para él.

### Definition of Done
- [~] **AC1** — `.zip` con `main.tex`, plantilla, `.bib` y `figures/` con las que el `.tex` referencia. **Parcial:**
  (a) la «plantilla» es el preámbulo `generic` incrustado en `main.tex` (no existe fichero de clase aparte) y se
  declara en `MANIFEST.json` (`template`); el catálogo es T27.4 (#571). (b) El `.bib` sale de la bibliografía
  del Formateador (SPEC-044), **no** filtrada a la «biblioteca verificada»: eso es T27.2 (#569). AC1 queda
  completo cuando #569 entre. En un borrador la `.bib` se llama `references-borrador.bib` (coherente con el
  `\bibliography{}` del `.tex` para que compile tal cual).
- [x] **AC3** — mismo contenido -> mismos bytes (`test_dos_exportaciones_identicas_dan_el_mismo_zip`,
  `test_bytes_estables_y_sin_marcas_de_tiempo`, orden de inserción irrelevante) y hash de versión en el paquete
  (`MANIFEST.json` y `X-Export-Version`).
- [x] **AC5** — el zip no abre vías nuevas: escape de LaTeX heredado de T32.4 (test con `\input`/`\write18` en
  el título dentro del zip), nombres de figura/`.bib` hostiles y zip-slip rechazados, ninguna entrada con `..`,
  `/`, `\` o `:`.
- Regla de borradores (AC4, ya de T27.5) aplicada al zip con la misma función: tests de 409, `-borrador`, marca.

### Verificación
- `cd backend && DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_latex_package_zip.py tests/test_article_latex_export_api.py tests/test_article_pdf_api.py tests/test_export_draft_rule.py tests/test_paper_latex.py` — 127 passed tras corregir `fullmatch`.
- Suite completa backend: 2481 passed, 39 skipped, 1 failed, 7 errors. El fallo es el conocido ajeno `test_no_tracked_databases` (WinError 32); los 7 errores (`test_language_selector`, `test_traceability_abstention`) son del entorno: el worktree no tiene `frontend/node_modules` (`Cannot find package 'vite'`), sin relación con este cambio.
- `python scripts/validate_specs.py` — OK.

### No verificado
- El zip no se abrió con `unzip` del sistema ni se compiló su contenido con TeX (no hay TeX local); la lectura
  se probó con `zipfile` de Python. Compilación de un zip real con figuras: pendiente en el entorno Docker.
- Sin botón en la UI (T27.7).
