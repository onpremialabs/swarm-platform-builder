# Tarea #739 — Las citas [F#] llegan sin convertir al paper cuando la fuente no tiene autores/año estructurados

## 2026-12-09 — Completada ✅

- **Rama:** `fix/739-citas-sin-autores` (desde `origin/develop`)
- **PR:** pendiente de abrir (se enlaza en la descripción de la PR)
- **Spec/ADR:** SPEC-032 (compuerta de publicación, criterio `placeholders`)
- **Dependencias:** ninguna

### Dónde estaba el problema
- `backend/app/modules/agents/adapters/investigador.py`: `sources[].authors` salía de la ficha de
  biblioteca (`library_documents.authors`), vacía cuando el documento subido no traía metadatos
  embebidos; el autor y el año («Autor: Soto. Anio: 2024») solo estaban en el texto.
- `adapters/formateador.py::_build_references` descarta las fuentes con `missing_fields`, así que
  `refs_by_doc` quedaba vacío y `convert_citation_markers` dejaba `[F#]`. Nadie lo bloqueaba.

### Qué se hizo y por qué
- `adapters/doc_metadata.py`: `labeled_metadata` lee de forma determinista los campos rotulados
  («Autor(es)/Author(s): …», «Año/Anio/Year: AAAA»). `extract_doc_metadata` los usa para completar
  autores y devuelve además `year`.
- `platform/library_upload.py` y `routers/agents.py`: la subida a la biblioteca guarda el año
  extraído en la ficha (`register_uploaded_document(year=...)`).
- `investigador.py`: si la ficha (p. ej. una anterior a este cambio) no tiene autores o año, se
  leen de los fragmentos del propio documento antes de armar `state["sources"]`.
- `publication_gate/placeholders.py`: `check_placeholders` bloquea siempre cualquier `[F#]` /
  `[F1, F3]` que siga en el texto final (criterio `placeholders`, visible en la UI como bloqueante
  con su línea/columna). Se ignora dentro de código, como el resto de marcadores. No depende de
  `gate.placeholders` del proyecto.
- `tests/test_citation_map_wiring.py`: dos tests entregaban `[F1]` crudo al Publicador (o una
  fuente que APA no puede escribir) y su `gate_failed is False` dependía de eso; ahora la ficha
  lleva `doc_id` y autores legibles y se pasa por el Formateador.
- `tests/test_citas_fuente_sin_autores.py` (nuevo): fuente con y sin autores, extracción rotulada
  y bloqueo de la compuerta.

### Definition of Done
- [x] Autores y año llegan a `state["sources"]` (extracción determinista al subir y respaldo en el
  Investigador) — `doc_metadata.labeled_metadata`, `library_upload`, `investigador.py`.
- [x] Con `[F#]` sin resolver el paper no se presenta como listo: criterio `placeholders` FAILED y
  bloqueante — `placeholders.py`.
- [x] Test con una fuente sin autores y otra con autores — `test_citas_fuente_sin_autores.py`.

### Verificación
- `python -m pytest -q tests/test_citas_fuente_sin_autores.py tests/test_gate_placeholders.py tests/test_formateador_sin_perdida.py tests/test_investigador_verified_only.py tests/test_library_upload_doi.py tests/test_library_fulltext.py` → 138 passed.
- `python -m pytest -q tests/test_citation_map_wiring.py` → 10 passed.
- `python -m pytest -q` (suite completa, Windows) → 2759 passed, 40 skipped, 2 failed: los fallos conocidos de Windows `test_frontend_gate` (CRLF) y `test_no_tracked_databases` (WinError 32), en código que este cambio no toca.

### Fuera de alcance / notas
- Una fuente sin rótulos ni metadatos sigue sin autores: el paper queda bloqueado por la
  compuerta (ya no pasa en silencio); la persona puede editar autores/año en Documentos.
- Autores como «LeCun, Bengio, Hinton» (sin iniciales) siguen siendo ambiguos para APA y se dejan
  sin convertir por diseño (`citation_style.surnames`); ahora eso también bloquea.
- Sin frontend: la UI ya muestra los criterios bloqueantes de la compuerta.
- No se reprocesan fichas ya guardadas; el respaldo del Investigador las cubre al ejecutar.
