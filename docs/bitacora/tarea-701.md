# Tarea #701 — T32.6 Compilación opcional a PDF en sandbox, sin shell-escape ni red, con límite de tiempo

## 2026-12-01 09:05 — Completada (verificación parcial: ver «Qué NO se verificó»)

- **Rama:** `feat/701-pdf-latex-sandbox`
- **PR:** ver PR de la rama → `develop` (`Closes #701`)
- **Spec/ADR:** SPEC-044 (AC13, AC12, AC15; §4 «Parte B», §5, §9 Q2) · **ADR-0014** (nuevo)
- **Dependencias:** #699 (T32.4) y #705 (T32.7), mergeadas.

### Dónde estaba el problema
SPEC-044 dejó el PDF para una segunda entrega: `pdf` era un formato «reservado» que fallaba al cargar
(`platform/projects/output.py`), no había motor TeX ni forma de compilar, y la Q2 (qué motor y dónde)
estaba abierta. La persona mantenedora la cerró: **TeX Live en la imagen Docker del backend, como
subproceso**; descartados contenedor aparte y tectonic.

### Qué se hizo y por qué
- `docs/adr/0014-motor-tex-compilacion-pdf.md` (+ índice en `docs/adr/README.md`): decisión,
  alternativas descartadas con motivo, consecuencias (~300 MB, sin Docker el PDF se desactiva) y
  modelo de amenaza. Estado Aceptado.
- `backend/app/platform/latex_compile.py` (nuevo, sin LLM): `compile_pdf(LatexExport)`. Directorio
  temporal propio borrado en `finally`; cadena `pdflatex → bibtex → pdflatex ×2` (bibtex se omite sin
  citas); `-no-shell-escape -halt-on-error -interaction=nonstopmode -no-parse-first-line`;
  `shell_escape=f`, `openin_any=p`, `openout_any=p`; entorno limpio (sin `os.environ`); lista de
  argumentos y `shell=False`; tiempo máximo de toda la cadena y tope de tamaño del directorio, con
  kill de **todo el árbol** (`killpg` / `taskkill /T`); figuras bajo `figures/` con lista blanca de
  nombres; como mucho 2 compilaciones simultáneas (503 si no hay hueco); motivo del fallo = líneas
  `!` del log con rutas sustituidas y sin el contexto `l.N` (que cita el texto del artículo).
  `engine_status()` detecta la ausencia de motor.
- `backend/app/platform/projects/output.py`: `pdf` es válido (sin formatos reservados). Test de #700
  `test_pdf_reservado_falla_al_cargar` sustituido por `test_pdf_es_valido_desde_t32_6`: ya no puede
  fallar al cargar porque la disponibilidad del motor se decide en ejecución, no en la configuración.
- `backend/app/routers/articles.py`: `GET /articles/{id}/paper.pdf` (`application/pdf`, nombre
  saneado, mismo control de acceso que `paper.tex`, 404 si no se declara `pdf`, 503 sin motor o
  saturado con `Retry-After`, 504 si agota el tiempo, 422 si TeX rechaza el documento; compilación en
  `asyncio.to_thread`); `/exports` añade `pdf: {available, reason}` y `pdf` en `formats` solo si hay
  motor. Bajo demanda, nada almacenado: sin tabla ni retención nueva.
- Frontend (`ArticleDetailPage.jsx`, `api/articles.js`, i18n es/en): botón «Descargar .pdf» con estado
  de carga («Compilando PDF…», `aria-busy`), aviso cuando el despliegue no tiene motor, y el motivo del
  servidor en el toast (el error de un blob se reabre como JSON).
- `backend/Dockerfile`: `texlive-latex-base`, `-recommended`, `-extra` (adjustbox) y
  `texlive-fonts-recommended`, con `--no-install-recommends`.
- `template.yaml` de alejandria-magazine: **`pdf` NO activado por defecto**; queda documentado cómo
  activarlo. Motivo: la compilación real no se ha verificado en la imagen; activarlo es decisión
  explícita del despliegue. Sin motor, declararlo no rompe nada.
- `docs/specs/SPEC-044-...md`: Clarifications 2026-12-01 (Q2 cerrada), ADR relacionado, AC13/§4/§5
  sin «segunda entrega» y §9 Q2 cerrada. `README.md`: nota del bloque `output:`.

### Definition of Done
- [x] **AC13** — con `pdf` y motor disponible corre en sandbox sin `shell-escape`, con entorno limpio y
  límite de tiempo (y sin red de TeX; la red es un supuesto documentado en el ADR, no una garantía del
  SO); si falla o excede el límite el `.tex` sigue descargable, el motivo se informa y no se devuelve ni
  se marca PDF (no se almacena nada). Cubierto con subproceso simulado, no con TeX real.
- [x] AC12 — `pdf` válido en `output.formats`; resto de validaciones intactas.
- [x] AC15 — la ficha ofrece `.pdf` según el proyecto y el motor, con i18n es/en y builds en verde.

### Verificación
- `python -m pytest -q tests/test_latex_compile.py tests/test_project_output_block.py tests/test_article_pdf_api.py tests/test_article_latex_export_api.py` → 49 passed, 1 skipped (`test_compilacion_real`, sin motor TeX).
- Suite backend completa (`DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q`, deseleccionado `test_no_tracked_databases`, fallo ajeno de Windows) → 2383 passed, 39 skipped. Un primer intento dio fallos espurios por lanzar dos ejecuciones de pytest a la vez sobre la misma BD SQLite; se repitió una sola.
- `npm run build` y `npm run build:public` → OK. `scripts/check_i18n.py` OK; `check_async_states.py` OK (tras
  añadir el comentario «mejor-esfuerzo» al `catch`); `check_design_tokens.py` OK; `tests/test_frontend_layers.py` incluido en la suite.

### Qué NO se verificó (honestidad)
- **La compilación real no se ha ejecutado**: en este entorno no hay `pdflatex`/`bibtex`. Los tests
  simulan el subproceso (argumentos exactos, entorno, timeout con kill, directorio borrado, fallo, motor
  ausente). `test_compilacion_real` está marcado `skipif` y se saltó.
- **El Dockerfile no se ha construido**: los nombres de paquete Debian, que cubran todos los paquetes
  LaTeX de la plantilla y el tamaño (~300 MB) son estimaciones.
- Kill del árbol en Linux (`killpg`) y semántica de `openin_any=p` no se han ejercitado con TeX real;
  `taskkill` en Windows tampoco.
- **Comprobación manual pendiente:** construir la imagen del backend, añadir `pdf` a
  `output.formats`, compilar un artículo real (con citas, tabla y figura) y un `.tex` hostil
  (`\input{/etc/passwd}`, `\write18`) y comprobar que falla con motivo; medir tiempo y memoria.

### Notas
- La spec en `develop` aún es el borrador previo a la rama `docs/spec-044-exportacion-latex`
  (Ready + Clarifications 2026-11-30): al fusionar ambas habrá un conflicto menor en la cabecera y en
  la sección Clarifications (se añade aquí una sesión 2026-12-01).
