# Tarea #766 — Citas repetidas en el cuerpo y doble cita en la lista de Metodología

## 2026-12-09 16:40 — Completada ✅

- **Rama:** `fix/766-citas-repetidas` (desde `origin/develop`)
- **PR:** ver la PR con `Closes #766` en `develop`
- **Spec/ADR:** — (SPEC-044, comprobación de no pérdida del Formateador)
- **Dependencias:** ninguna

### Dónde estaba el problema
`convert_citation_markers` convertía cada `[F#]` por separado: «[F2] y [F2]» salía como
«(Freeman et al., 2014) y (Freeman et al., 2014)» y «**[F1] Título [F1]**» con la cita antes y
después del título.

### Qué se hizo y por qué
- `backend/app/platform/manuscript.py`: `collapse_repeated_markers` (pura). Colapsa un marcador
  repetido contiguo (separado por espacio, «,», «;», «&», «y», «and», «e») y, en una línea de
  lista/negrita que abre con un marcador, quita el idéntico que cierra el título. Solo toca
  marcadores iguales entre sí.
- `citation_style.convert_citation_markers` la aplica antes de convertir.
- `manuscript._normalize` (la que usa `is_lossless`) la aplica a ambos textos antes de retirar
  marcas: si no, quitar «y [F2]» dejaría la «y» como palabra perdida y el Formateador descartaría
  el resultado.
- `backend/tests/test_citas_repetidas_766.py`.

### Definition of Done
- [x] Marcadores idénticos contiguos («[F2] y [F2]», «[F2], [F2]») se colapsan en uno al convertir.
- [x] Test con esas formas y con la doble cita del título; el resto del texto no se altera y
  `is_lossless` sigue pasando.

### Verificación
- `python -m pytest -q tests/test_citas_repetidas_766.py tests/test_formateador_sin_perdida.py tests/test_citas_agrupadas_761.py` → 62 passed.
- `python -m pytest -q` sobre los tests de citas/redactor/manuscrito → 63 passed.

### Notas
- Una cita repetida a mitad de línea separada por texto («[F1] el estudio [F1]») no se toca.
- Las citas de un autor único («Apellido, Nombre») dependen de #765 (PR #768); los tests usan dos autores.
