# Tarea #517 — T21.2 Catálogo de guías de reporte en template.yaml con validación al cargar

## 2026-12-17 11:45 — Completada ✅

- **Rama:** `feat/517-catalogo-guias-reporte`
- **PR:** ver PR de la rama → `develop` (`Closes #517`)
- **Spec/ADR:** SPEC-033 (AC2), SPEC-039 (origen del bloque `reporting_guides`)
- **Dependencias:** ninguna

### Dónde estaba el problema
`reporting_guides` ya existía en `template.yaml` (SPEC-039) y se validaba al cargar, pero
sin noción de «tipo de estudio» elegible: `study_type` era texto libre, así que no se podía
ofrecer «solo las guías aplicables» ni asociar ítems a un artículo.

### Qué se hizo y por qué
- `backend/app/platform/projects/guides.py`: `ReportingGuide.study_types` (ids elegibles,
  obligatorio, minúsculas, sin repetidos) y rechazo de secciones repetidas, ambos al cargar
  (`TemplateError`). Nuevas funciones puras `study_type_options`, `guides_for_study_type`,
  `items_of` y dataclass `GuideItem` (`ref = "<guía>:<sección>"`).
- `backend/projects/paper-cientifico/template.yaml`: `study_types` en CONSORT (`rct`), PRISMA
  (`systematic_review`) y STROBE (`observational`).
- `backend/tests/test_paper_cientifico_template.py`: tests de filtrado, ítems y validación.
- `docs/specs/SPEC-033-...md`: la spec decía `gate.reporting_guides`; el bloque vive en la raíz
  del YAML. Se corrige el texto en vez de mover un bloque ya usado por el generador.

### Definition of Done
- [x] AC2 — catálogo como dato del proyecto; el tipo de estudio filtra las guías
  (`guides_for_study_type`) y los ítems asociados se obtienen con `items_of`.

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q tests/test_paper_cientifico_template.py tests/test_project_paper_types.py tests/test_project_template.py tests/test_generator*.py` → 358 passed.
- `python scripts/validate_specs.py` → OK.
- Suite completa NO ejecutada (se delega a la CI).

### Notas / límites
- Decisión: «ítems» = los grupos (secciones) de la guía, no los ítems numerados oficiales: el
  test existente prohíbe transcribirlos (fuente = guía oficial; contenido pendiente de revisión
  por una persona del dominio). Si T21.6 necesita ítems finos, habrá que decidirlo allí.
- No hay persistencia ni API: guardar la guía/ítems elegidos en el artículo es T21.1/T21.3
  (modelo/migración de otro agente). Aquí solo catálogo, validación y helpers.
- Los ids `rct`/`systematic_review`/`observational` son decisión mía; sin revisión de dominio.
