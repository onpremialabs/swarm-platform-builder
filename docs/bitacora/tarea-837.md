# Tarea #837 — Apellidos compuestos en las citas

- **Fecha:** 2026-12-13
- **Rama:** `fix/apellidos-compuestos`

## Qué pasaba
Una fuente de «Luis Alberto San Martín» se citaba como «(Martín, 2026)»: el apellido era la
última palabra del nombre. El `.bib` entregaba el nombre tal cual y BibTeX hacía lo mismo.

## Qué se hizo
- `platform/authors.py`: lista de partículas (san, de, la, van, von, der…) y `surname_start`.
- `platform/citation_style.py`: el apellido incluye sus partículas; «San Martín, Luis Alberto»
  se lee como un solo autor.
- `adapters/paper_latex.py`: el `.bib` entrega «Apellido, Nombre» cuando el apellido es compuesto.
- Tests en `backend/tests/test_apellidos_compuestos.py`.

## Límites
Dos apellidos sin partícula («García Márquez») siguen citándose por el último: no se distinguen
de un segundo nombre. Un nombre intermedio que coincida con una partícula («Nguyen Van Minh»)
se leerá como parte del apellido.
