# Tarea #702 — Descargas .tex/.bib en la ficha del artículo (es/en) y endpoints de exportación

## 2026-12-01 07:20 — Completada ✅

- **Rama:** `feat/702-descargas-tex-bib`
- **PR:** ver PR de la rama → `develop`
- **Spec/ADR:** SPEC-044 (AC8, AC15; §4 «Parte B → API» y «Frontend»)
- **Dependencias:** #699 (renderizador `paper_latex.py`) y #700 (`ProjectPackage.output`), ambas cerradas.

### Dónde estaba el problema
El renderizador LaTeX (T32.4) y la configuración `output.formats` (T32.5) existían, pero ninguna
ruta ni pantalla permitía obtener el `.tex`/`.bib`.

### Qué se hizo y por qué
- `backend/app/routers/articles.py`:
  - `_load_viewable_article`: la regla de visibilidad de `GET /{id}/paper` extraída a una función,
    usada por el paper y por las nuevas rutas (mismas 404/403).
  - `GET /{id}/paper.tex` (`text/x-tex`) y `GET /{id}/paper.bib` (`application/x-bibtex`),
    adjuntos con `Content-Disposition`. Se generan bajo demanda con `build_latex_export`; no se
    guarda nada (sin tabla ni retención). Sin LLM ni red. Mismos metadatos, `asset_resolver` y texto
    (`article.body`) que el paper; las fuentes salen del último informe de la compuerta (el artículo
    no las guarda en otro sitio).
  - 404 con mensaje claro si el proyecto no declara `latex`; 422 si el artículo no tiene texto.
  - Nombre del `.tex` saneado a ASCII `[a-z0-9-]` desde el título (sin comillas, CR/LF ni `/`).
    El `.bib` se llama siempre `references.bib` porque el `.tex` contiene `\bibliography{references}`.
  - `GET /{id}/exports`: `{formats: ["tex","bib"]|[], figures: n}`. Es la vía mínima para que la UI
    sepa los formatos del proyecto (no había ninguna: el cliente no recibe `template.yaml`) y cuántas
    figuras quedan fuera. Se eligió sobre un campo en `ArticleResponse` por no tocar un DTO que se
    construye en muchos sitios.
- Frontend (`projects/alejandria-magazine/`): `articlesApi.exports/downloadExport` (axios con blob,
  así lleva Bearer y `X-Project-Id`), tarjeta «Descargas» en `ArticleDetailPage` con estados
  cargando / error con reintento, botones `.tex` y `.bib` solo si el proyecto los ofrece, y avisos.
  Cadenas `detail.*` en es/en. `platform/` no se toca.
- `README.md`: menciona las rutas.
- `backend/tests/test_article_latex_export_api.py`: 8 pruebas.

### Definition of Done
- [x] **AC8** — `.tex` y `.bib` generados sin LLM (test parchea `call_llm` para que falle) y descargables por la API; acceso como `/paper`, 404 sin `latex`, cabeceras y nombre saneado.
- [x] **AC15** — la ficha muestra las descargas según los formatos del proyecto, con i18n es/en; `npm run build` y `npm run build:public` pasan. (`.pdf` queda para la segunda entrega.)

### Verificación
- `python -m pytest -q tests/test_article_latex_export_api.py` → 8 passed.
- Suite backend completa en una sola corrida (`python -m pytest -q`, 12 min 33 s, con la junction a
  `frontend/node_modules`): **2369 passed, 38 skipped, 1 failed**. El fallo es
  `test_no_tracked_databases` (WinError 32 al borrar un `dev.db` temporal en Windows), ajeno a
  este cambio; sin errores. La ejecución original se hizo en dos tandas (1643 + 725) y dejó un
  tramo intermedio sin ejecutar; esta corrida lo cubre.
- `npm run build` y `npm run build:public` → OK.
- `python scripts/check_i18n.py`, `check_async_states.py`, `check_design_tokens.py` → OK.
- No se probó la UI en un navegador.

### Fuera de alcance / notas
- **Límite conocido:** si el artículo tiene figuras, el `.tex` las referencia como
  `figures/fig-<sha>.<ext>` y estas rutas no las entregan. Se avisa: cabecera
  `X-Latex-Figures-Omitted` en el `.tex`, campo `figures` en `/exports` y nota en la ficha. Un
  endpoint de figuras/zip queda para otra tarea.
- `.pdf` (T32.6) y UI de configuración, no incluidos.
