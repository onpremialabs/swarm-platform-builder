# Tarea #852 — T34.1: bloque paper_types en la plantilla, con validación al cargar

## 2026-12-13 14:47 — Completada (AC12 solo en su parte de plantilla)

- **Rama:** `feat/852-paper-types-plantilla`
- **PR:** contra `develop`, con `Closes #852`
- **Spec/ADR:** SPEC-046 (AC1, AC3, AC12); épica #851
- **Dependencias:** ninguna

### Dónde estaba el problema
`backend/app/platform/projects/loader.py` no conocía los tipos de paper: la única estructura
declarable era `gate.structure`, así que el proyecto «Paper científico» solo podía producir IMRaD.

### Qué se hizo y por qué
- `backend/app/platform/projects/paper_types.py` (nuevo): dataclasses y `parse_paper_types`. Sigue
  el patrón de `output.py`/`guides.py`: un bloque roto es un error al cargar, no a mitad de la
  ejecución. Las claves desconocidas se rechazan.
- `loader.py`: `ProjectPackage.paper_types` (`None` sin bloque) y `min_sources_for(tipo)`, que da
  el mínimo del tipo y, si no lo declara, `research.min_sources`. Solo recibe un identificador.
- `backend/projects/paper-cientifico/template.yaml`: declara `empirical` (por defecto),
  `design_proposal` y `system_description`. Ningún agente los lee todavía.
- SPEC-046 §4: se anota la forma del bloque.
- `backend/tests/test_project_paper_types.py` (nuevo).

Decisiones que la spec no fijaba:
- El bloque exige `gate.structure` con títulos: de ahí salen las secciones del tipo por defecto.
- Un título (sin acentos ni mayúsculas) no puede pertenecer a dos secciones de un tipo, declaradas
  o prohibidas; cuenta como sección repetida.
- `forbidden_sections` es obligatorio, pero admite `[]`.
- Cada sección `literature` necesita una sub-pregunta con `{titulo}`; las demás no admiten.
- `origin: bibliography` para la lista de referencias, que no escribe el Redactor.
- El nombre del tipo es un solo texto, como el de las plantillas de exportación.

### Definition of Done
- [x] AC1 — se carga y valida cada campo; faltas, repeticiones, tipo por defecto inexistente o con
  secciones son `TemplateError`.
- [x] AC3 — el grafo, la compuerta y `research` de «Paper científico» son iguales con y sin el
  bloque (hay test); Publicaciones no se toca. El caso de artículos y clientes de la API se vuelve a
  comprobar cuando exista el tipo en la ejecución (T34.2, T34.3).
- [ ] AC12 — **parcial**: la plantilla declara `min_sources` por tipo y `min_sources_for` lo
  resuelve. El Investigador **todavía usa siempre `research.min_sources`**: el tipo no llega a la
  ejecución hasta T34.2 (#853) y el consumo es de T34.3 (#854).

### Verificación
- `DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -X utf8 -m pytest -q` (backend/) → 3323 pasan, 39 saltados, 7 fallos y 7 errores. Los 14 se repiten idénticos en un worktree limpio de `origin/develop` (8949147): son tests de frontend (worktree sin `node_modules`, CRLF de `gate.test.mjs`) y de la base de desarrollo en Windows; ninguno toca este cambio. Los tests nuevos y los de plantilla (128 en 4 archivos) pasan
- `python scripts/validate_specs.py` → specs válidas
- `python -m evals.agent_behavior.gate` → ninguna métrica bajo su umbral (replay: no evalúa al modelo)
- Frontend sin cambios: no se ejecutó `npm run build`. Sin prueba manual ni en `live`.

### Fuera de alcance / notas
- Sin migración, API, estado del pipeline, prompts de agentes ni interfaz (T34.2 en adelante).
- Las instrucciones, sub-preguntas y criterios de los dos tipos nuevos están **pendientes de
  revisión por una persona**; T34.6 los afina con sus datasets.
