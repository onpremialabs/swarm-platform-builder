# Tarea #765 — Un autor único «Apellido, Nombre» se parte en dos autores

## 2026-12-09 16:40 — Completada ✅

- **Rama:** `fix/765-autor-unico-apellido-nombre` (desde `origin/develop`)
- **PR:** ver la PR de la rama → `develop`
- **Spec/ADR:** contrato de autores #759/#762 (`backend/app/platform/authors.py`)
- **Dependencias:** ninguna abierta

### Dónde estaba el problema
`split_authors` (`backend/app/platform/library_upload.py`): sin «;» partía por comas, así que
`Autores: Prince, Michael.` daba `['Prince','Michael']` y el paper citaba «Prince & Michael».

### Contrato decidido
Cadena **sin «;»** con **exactamente una coma** y sin conjunción (`and`/`y`) = **un** autor
«Apellido, Nombre». Es lo más simple y seguro: es la forma que el propio contrato de #759 usa para
un autor, y no exige que quien sube el documento aprenda un «;» final. Se mantiene todo lo demás:
con «;» manda el «;»; con dos o más comas, o con conjunción, el reparto antiguo; listas intactas.
**Coste asumido:** la forma antigua «Smith, Lee» (dos apellidos) ahora es un autor; para dos autores
se escribe «Smith; Lee» o «Smith and Lee». «Smith, Lee;» fuerza un autor explícitamente.

### Qué se hizo
- `library_upload.py`: `_es_apellido_nombre` y rama nueva en `split_authors`.
- `authors.py`: docstring del contrato actualizado.
- `backend/tests/test_autor_unico_apellido_nombre_765.py`: `Prince, Michael.` (directo y por
  `extract_doc_metadata`), forma antigua «Smith, Lee», y el contrato previo intacto.

### Definition of Done
- [x] Contrato para un único autor decidido y documentado (arriba y en `authors.py`).
- [x] La subida con un solo autor produce un único autor.
- [x] Test con `Autores: Prince, Michael.` y con la forma antigua «Smith, Lee».

### Verificación
- `python -m pytest -q tests/test_autor*.py tests/test_library_upload*.py` → 27 passed, 2 skipped.
- Tests `test_library*` ya pasaban antes (82 passed en la tanda ampliada).

### Fuera de alcance
#766 (citas repetidas) y #767 (babel) son tareas separadas. No se ejecutó la suite completa.
