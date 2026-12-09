# Tarea #761 — Con fuentes verificadas por DOI quedan marcadores [F1] y [F1, F2] sin resolver

## 2026-12-09 16:05 — Completada ✅

- **Rama:** `fix/761-citas-agrupadas-doi` (desde `origin/develop`)
- **PR:** pendiente de número (ver la PR que cierra #761)
- **Spec/ADR:** SPEC-044 parte A (conversión determinista de citas)
- **Dependencias:** ninguna (relacionada con #759/#762 y #760/#763, sin solaparse en archivos)

### Causa real (demostrada)
Reproducido construyendo el estado como el pipeline: tres fuentes con DOI, `authors` como las deja
el Investigador (`", ".join(["Apellido, Nombre", ...])`) y `citation_map` con los mismos `doc_id`.
Con estilo `apa` sale exactamente `unresolved=['F1','F2']` y `[F1]`/`[F1, F2]` intactos; con `ieee`
todo se convierte.

- **No es** un `doc_id` distinto entre `citation_map` y `sources`: `_build_references` indexa
  `refs_by_doc` con `str(doc_id)` y el mapa guarda `str(doc_id)`; los tres resuelven (hay test).
- **Sí es** que `citation_style.surnames()` da por ambigua (`None`) una cadena como
  «Prince, Michael» (dos tokens de una palabra, sin iniciales) -> `_render_group` devuelve `None`
  para la referencia -> el grupo entero se dejaba sin convertir y se informaban todos sus ids. Un solo
  id ilegible arrastraba a los demás (`[F1, F2]` por culpa de F1). Solo afecta a estilos autor-año
  (apa, chicago, acl); los numerados no necesitan autor.

### Qué se hizo
- `platform/citation_style.py`:
  - `surnames()`: con «;» como separador de autores (contrato de #759), cada parte «Apellido, Nombre»
    aporta lo anterior a la primera coma como apellido (antes se pasaba por el análisis de comas y
    se daba por ambiguo).
  - `convert_citation_markers`: una cita agrupada convierte los ids resolubles y deja el marcador
    solo de los que no (`(Freeman & Eddy, 2014) [F1]`); `unresolved` lista solo esos.
- `tests/test_citas_agrupadas_761.py` (nuevo): coincidencia de `doc_id` con DOI, conversión APA de
  tres fuentes con `[F1]`, `[F1, F2]`, `[F3]`, agrupada parcial (autor ilegible) y marcador desconocido.
- `tests/test_formateador_sin_perdida.py`: el test de «fuente fuera de la bibliografía» fijaba el
  comportamiento antiguo (grupo entero intacto); ahora espera `[1] [F2]` y `unresolved == ["F2"]`.

### Definition of Done
- [x] Reproducir con tres fuentes con DOI y localizar por qué no se resuelven — causa arriba.
- [x] Una cita agrupada convierte los ids resolubles y señala solo los que no — `convert_citation_markers`.
- [x] Test con fuentes con DOI y marcadores agrupados — `test_citas_agrupadas_761.py`.

### Verificación
- `python -m pytest -q tests/test_citas_agrupadas_761.py tests/test_formateador_sin_perdida.py` -> 56 passed.
- Tests de citas/formateador/referencias/autores/bib (250) -> 249 passed + el 1 actualizado arriba.
- Suite completa (`pytest -q -x`, Windows): 1185 passed, 30 skipped y parada en el fallo conocido de Windows `test_frontend_gate` (node/CRLF), ajeno a este cambio; el resto de la suite no se completó en esta máquina (se cubre en la CI de la PR).

### Fuera de alcance / notas
- Un autor suelto «Apellido, Nombre» **sin «;»** (un solo autor) sigue siendo ambiguo frente a
  «Smith, Lee» (dos apellidos, formato antiguo) y no se convierte en autor-año: queda señalado en
  `unresolved` sin arrastrar al resto del grupo. Resolverlo del todo exige el contrato de autores de
  #759/#762 con un separador explícito también para un único autor; no se toca aquí para no pisar esa PR.
- Los datos ya guardados con autores unidos por «, » no se reescriben.
