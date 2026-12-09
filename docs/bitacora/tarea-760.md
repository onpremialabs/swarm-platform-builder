# Tarea #760 — La subida a la biblioteca parte «Apellido, Nombre; Apellido, Nombre» en nombres sueltos

## 2026-12-09 — Completada

- **Rama:** `fix/760-autores-punto-y-coma` (desde `origin/develop`)
- **PR:** ver la PR que cierra #760
- **Spec/ADR:** — (alineado con el contrato de autores de la PR #762 / #759: «;» separa autores)
- **Dependencias:** ninguna

### Dónde estaba el problema
`backend/app/platform/library_upload.py`, `split_authors`, partía la cadena de autores por
`;`, `,`, «and» e «y» a la vez, así que «Freeman, Scott; Eddy, Sarah L.» daba
`['Freeman','Scott','Eddy','Sarah L.']`. La extracción (`doc_metadata.labeled_metadata`) entregaba
la cadena intacta; el corte estaba en la ficha.

### Qué se hizo
- `split_authors`: si la cadena contiene «;», ese es el único separador y cada autor conserva su
  «Apellido, Nombre». Sin «;» el comportamiento no cambia (comas, «and», «y»). Es el mismo contrato
  que fija #762; no se reimplementó `platform/authors.py` para no solapar con esa PR (archivos
  distintos, sin conflicto).
- `tests/test_autores_subida_punto_y_coma_760.py`: la línea del issue (directa y de extremo a
  extremo por `extract_doc_metadata`) y la no regresión de solo comas.

### Definition of Done
- [x] Con «;» cada autor conserva «Apellido, Nombre»; con solo comas se mantiene el comportamiento.
- [x] Test con la línea del issue.

### Verificación
`cd backend && DEBUG=true SECRET_KEY=ci-secret-not-for-prod .venv/Scripts/python -m pytest -q tests/test_autores_subida_punto_y_coma_760.py tests/test_library_upload_doi.py tests/test_citas_fuente_sin_autores.py tests/test_library_fulltext.py` -> 37 passed.

### Notas
Limitación conocida: «Apellido, Nombre» separado solo por comas sigue siendo ambiguo.
