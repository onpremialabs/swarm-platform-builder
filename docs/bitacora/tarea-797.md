# Tarea #797 (T33.6) — Compilador de diseño a proyecto, con creación atómica y traza

## 2026-12-11 06:30 — Completada

- **Rama:** `feat/797-compilador-diseno`
- **PR:** [#825](https://github.com/onpremialabs/swarm-platform-builder/pull/825) → `develop`
- **Spec/ADR:** [SPEC-045](../specs/SPEC-045-project-agent-harness-generator.md) · [ADR-0015](../adr/0015-generador-de-proyectos-catalogo-cerrado.md)
- **Dependencias:** #794, #795, #796 (cerradas)

### Dónde estaba el problema

Había catálogo, validador (#796) y sitio donde guardar la plantilla de un proyecto generado
(#795), pero nada que convirtiera un diseño en un proyecto ni que registrara cómo se generó.
Al escribir el compilador aparecieron dos huecos que habrían dejado controles o ediciones sin
efecto:

- Los agentes del equipo de papers (`adapters/investigador.py`, `redactor.py`, `revisor.py`,
  `formateador.py`) construyen su prompt en código y no leen el cuerpo de su perfil: editar sus
  instrucciones no cambiaba nada.
- El recuperador genérico (`adapters/generic.py`) seguía aunque la biblioteca no devolviera
  nada: el control `source_abstention` se habría declarado sin ejecutarse.

### Qué se hizo y por qué

- `platform/generator/compile.py` (nuevo): `compile_design` valida y traduce. Con arquetipos,
  la función y las capacidades salen del catálogo; con el equipo de papers, funciones, grafo,
  compuerta e investigación salen de la plantilla `paper-cientifico`.
- `platform/generator/creation.py` (nuevo): `record_proposal`, `edit_design` y
  `approve_design`. Aprobar crea proyecto, plantilla, perfiles y flujo en una transacción, con
  `rollback` ante cualquier fallo; un `UPDATE` condicionado al estado impide aprobar dos veces.
- `models/project_design.py` y migración `0020_project_designs` (nuevos): la traza.
- `platform/projects/profiles.py` (`with_project_instructions`) y los cuatro adaptadores del
  equipo que llaman al modelo: anteponen las instrucciones del proyecto generado. En un
  proyecto empaquetado el prompt no cambia.
- `adapters/generic.py`: un recuperador con `min_sources` se abstiene, sin llamar al modelo, si
  el material sale de menos documentos distintos.
- `platform/generator/validate.py`: un agente no puede llamarse como una clave del estado
  (`feedback`, `title`…): LangGraph no compila ese grafo.
- `platform/retention.py`, `core/config.py`, `config.yaml` y `data-retention.md`: ventana
  `RETENTION_PROJECT_DESIGNS_DAYS`.
- SPEC-045: se anotan las decisiones de compilación.

### Decisiones que la spec no fijaba

- Las propuestas inválidas no se guardan; una edición solo se guarda si el resultado es válido.
- La propuesta original del modelo no se modifica; `changes` guarda campo, antes, después,
  quién y cuándo.
- La traza de un proyecto existente no caduca. Los diseños sin proyecto, a los 90 días.
- Una «fuente suficiente» para el recuperador es un documento distinto con material devuelto
  por la búsqueda (que ya aplica el umbral de similitud global).
- Las plantillas de exportación con ficheros propios (`two-column`) no viajan al proyecto
  generado: una plantilla guardada no tiene ficheros. Quedan `generic` y los enlaces.
- El proyecto es de quien lo aprueba. Sus agentes se dan de alta como `is_builtin`.

### Definition of Done

- [x] **AC7** (parte de esta tarea) — el esquema cerrado rechaza campos extra y el compilador
  solo toma funciones del catálogo (test estructural). Que el diseñador produzca ese objeto es
  T33.7 (#798).
- [x] **AC13** (backend) — una propuesta sin aprobar no crea nada; aprobar crea todo en una
  transacción; con fallos inyectados en tres puntos no queda nada. El botón de aprobar es
  T33.7/T33.8.
- [x] **AC16** — petición, respuestas, propuesta, modelo, versión de catálogo, cambios,
  aprobador y fecha en `project_designs`.
- [x] **AC19** (parte de esta tarea) — el equipo compilado tiene las funciones, el bucle (80, 3,
  `stop`) y la compuerta de la plantilla; sin publicador no se compila; las instrucciones
  editadas llegan al prompt. Que el diseñador elija el equipo ante una necesidad de paper es
  T33.7.

### Verificación

- `python -m pytest tests/test_generator_compile.py -q` → 40 pasan.
- Suite completa (`python -m pytest -q`, Windows) → 3181 pasan, 39 omitidos, 2 fallan. Los 2
  fallan igual sobre `develop` sin estos cambios:
  `test_frontend_gate.py::test_la_logica_del_aviso_de_autoaprobacion_con_node` (la expresión
  regular de `gate.test.mjs` no casa con finales de línea CRLF) y
  `test_no_tracked_databases.py::test_a_fresh_dev_database_is_created_and_migrated`
  (`PermissionError` de Windows al borrar `dev.db`, todavía abierta).
- `alembic upgrade head`, `check` (sin diferencias), `downgrade -1` y `upgrade head` sobre una
  base SQLite vacía → correcto.
- `python scripts/validate_specs.py` → specs válidas.

### Fuera de alcance / notas

- No hay API ni interfaz: nada llama todavía a `creation.py`. El rol `admin` (AC18), el flag
  `PROJECT_GENERATOR_ENABLED` y las métricas llegan con la API (#798).
- Las instrucciones del publicador se guardan, pero no llama al modelo.
- Editar después el perfil de un agente en la interfaz cambia la fila de `agent_profiles`, no
  la plantilla guardada: las instrucciones que se ejecutan son las aprobadas. Conviene
  decidirlo en #799.
- No se ha probado con un modelo real, en el navegador ni contra Postgres.
