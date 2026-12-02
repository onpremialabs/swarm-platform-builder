# Tarea #641 — T20.16: V09 clase «aportada por el autor» con severidad configurable

## 2026-12-02 09:50 — Completada ✅

- **Rama:** `feat/641-v09-author-supplied`
- **PR:** ver enlace en la PR (`Closes #641`) → `develop`
- **Spec/ADR:** SPEC-032 AC17, ADR-0013 (decisión 4)
- **Dependencias:** #435 (cerrada)

### Dónde estaba el problema
`reference_resolver.check_reference_existence` resolvía toda fuente citable por DOI o por título y
autores; una fuente declarada «aportada por el autor» (SPEC-034/T22.13, sin DOI) se buscaba en
Crossref/OpenAlex y quedaba `not_verified`, sin clase propia, sin severidad configurable, sin
estructura mínima propia ni etiqueta en Referencias.

### Qué se hizo y por qué
- `platform/publication_gate/references.py`: `is_author_supplied` (clase `author_provided` +
  fecha de la declaración + sin DOI: un DOI declarado nunca pasa a la clase) y estructura mínima
  (autores, año, título/nombre, tipo de documento) en `missing_fields`.
- `reference_resolver.py`: `ResolverConfig.author_supplied` (`block` por defecto); la clase no
  consulta ningún servicio y deja evidencia `status: author_supplied`, `severity`,
  `retraction_checked: false`. `block` -> `not_verified` (bloquea, como hoy); `warn` no bloquea.
- `config.py`: `gate.references.author_supplied` validado al cargar la plantilla (`block|warn`).
- `explain.py`: el informe lista una a una (`author_supplied`) y dice `retraction_unchecked`;
  el resumen de retractaciones añade `no_identifier` solo si hay fuentes de la clase.
- `formateador.py`: Referencias etiqueta «documento aportado por el autor, sin identificador».
- Tipo de documento: `library_documents.document_type` (migración Alembic `0016`, relleno `other`
  para lo ya declarado); `library.declare_author_provided(document_type=...)` y endpoint lo
  registran; `investigador.py` lo pasa en `sources` junto con `author_provided_by`.
- `projects/alejandria-magazine/template.yaml`: `author_supplied: warn` (ADR-0013).
- `frontend/.../gate.js`: líneas del informe para la clase. SPEC-032 AC17: nota de implementación.

### Definition of Done
- [x] Sin consulta a Crossref/OpenAlex/DataCite por la clase — test con `fetch` espía sin llamadas.
- [x] Estado `author_supplied` con severidad `block` (defecto) / `warn` — tests de ambos modos.
- [x] `warn`: lista una a una, etiqueta en Referencias, retractación no comprobada — explain + formateador.
- [x] Estructura mínima autores/año/título/tipo — test parametrizado.
- [x] DOI declarado que no resuelve bloquea en ambos casos; solo una persona declara la clase.
- [x] Proyecto sin `author_supplied` se comporta como antes — suite previa en verde.
- [x] Valor validado al cargar la plantilla (`parse_gate`).

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q` (backend/) → ver PR (resultado final indicado en el reporte).
- `tests/test_gate_author_supplied.py` (15) y `test_author_provided_sources.py` → verdes.
- `python scripts/validate_specs.py` → OK. `npm run build` (frontend) → OK.

### Fuera de alcance / notas
- La UI no ofrece aún elegir el tipo de documento al declarar (el API acepta `document_type`,
  `other` por defecto). Los `.bib`/CSL solo incluyen referencias resueltas, por lo que la clase no
  entra ahí.
- Con `block` y proyecto sin declarar, la clase ya no se busca por título (antes podía resolverse
  por esa vía); se decidió así porque AC17 prohíbe la consulta.
