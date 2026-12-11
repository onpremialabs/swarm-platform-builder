# Tarea #796 (T33.5) — Validador del diseño, nivel de riesgo y controles mínimos

## 2026-12-11 04:59 — Completada

- **Rama:** `feat/796-validador-diseno`
- **PR:** https://github.com/onpremialabs/swarm-platform-builder/pull/823 → `develop`
- **Spec/ADR:** [SPEC-045](../specs/SPEC-045-project-agent-harness-generator.md) · [ADR-0015](../adr/0015-generador-de-proyectos-catalogo-cerrado.md)
- **Dependencias:** #792 (cerrada)

### Qué se hizo y por qué

ADR-0015: el modelo elige y la plataforma construye. Antes de compilar nada hace falta
comprobar, sin LLM, que lo elegido se puede construir y que lleva sus controles.

En `backend/app/platform/generator/`:

- `design.py` (nuevo): esquema cerrado del diseño. Identificadores del catálogo, parámetros
  numéricos y texto; un campo de más lo invalida. El nivel de riesgo no forma parte de él.
- `risk.py` (nuevo): nivel `low`/`medium`/`high` a partir de tres respuestas sí/no. Se puede
  pedir un nivel superior, no uno inferior.
- `validate.py` (nuevo): `validate_design` devuelve todos los incumplimientos con código y
  motivo; `required_controls` dice qué controles no se pueden quitar y por qué;
  `add_mandatory_controls` añade los que falten.
- `minimums.py` (nuevo): los mínimos, en código.
- `catalog.py` y `catalog.yaml`: un catálogo que relaje los mínimos no carga; el equipo de
  papers declara en `control_agents` qué agentes sostienen cada control.

Fuera de ese directorio:

- `platform/projects/generated.py`: una plantilla guardada con más de 3 vueltas, o con una
  capacidad con salida a internet, no se puede guardar ni cargar.
- `routers/agents.py` (`_project_sources`): un proyecto generado sin compuerta no ofrece
  bases de literatura. Antes habría heredado OpenAlex y Crossref por defecto.
- SPEC-045: se anotan las reglas de riesgo y de composición.

### Decisiones que la spec no fijaba

- Salud, derechos o dinero → `high`; datos personales o publicación externa → `medium`.
- Un control obligatorio obliga a tener su arquetipo: si no, bastaría con omitir el revisor
  para librarse del bucle.
- Un solo revisor, y nada se escribe después de él.
- En el equipo de papers solo se puede quitar el formateador.

### Definition of Done

- [x] **AC8** — identificadores, reglas de flujo, de 1 a 6 agentes, límites de parámetros y
  controles obligatorios; un motivo por regla incumplida.
- [x] **AC10** (parte de esta tarea) — el validador exige la aprobación humana y acota las
  vueltas a 3; la plantilla guardada se comprueba contra los mínimos. La traza por paso, el
  RAG aislado y que solo una persona publique ya los cumple la plataforma. La prueba de
  extremo a extremo por la API llega con #797 y #798, que crean los proyectos.
- [x] **AC11** — riesgo por reglas, controles por nivel, se puede subir y no bajar. Pedir las
  respuestas a la persona es #798.
- [x] **AC19** (parte de esta tarea) — el equipo de papers se valida con sus cinco agentes,
  su bucle (80, 3) y su compuerta, sin arquetipos genéricos ni quitar el publicador. Que el
  diseñador lo proponga ante una necesidad de paper es #798; compilarlo, #797.

### Verificación

- `python -m pytest tests/test_generator_validate.py tests/test_generator_catalog.py tests/test_generated_project_resolution.py -q` → 148 pasan.
- Suite completa del backend: 3139 pasan, 39 se saltan, 2 fallan. Los dos son
  fallos conocidos en Windows y no tocan este cambio
  (`test_la_logica_del_aviso_de_autoaprobacion_con_node` y
  `test_a_fresh_dev_database_is_created_and_migrated`).
- `python scripts/validate_specs.py` → specs válidas.

### Fuera de alcance / notas

- No hay API ni interfaz: nada llama todavía a `validate_design` (#797–#799).
- La importación de bibliografía y la descarga de texto completo de la biblioteca siguen
  disponibles en cualquier proyecto: son acciones de una persona, no herramientas de un
  agente. Si AC10 debe cubrirlas, hay que decidirlo en #798.
- No se ha probado en el navegador ni con un modelo real: la tarea no usa ninguno.
