# SPEC-045: Generador de proyectos — de una necesidad descrita a un proyecto con sus agentes y su harness, desde un catálogo cerrado

- **Estado:** Ready
- **Autor:** Equipo de plataforma (borrador asistido)
- **Fecha:** 2026-12-10
- **Épica:** E33 (GitHub Project)
- **ADR relacionado:** [ADR-0015](../adr/0015-generador-de-proyectos-catalogo-cerrado.md) (el modelo elige, la plataforma construye, una persona aprueba); [ADR-0005](../adr/0005-nocode-architecture.md) (proyectos como datos).
- **Severidad:** 🟠

## Clarifications

### Session 2026-12-10

- Q: ¿Quién puede generar y aprobar un proyecto? → A: Solo `admin` en la v1 (AC18).
- Q: ¿Se exporta un proyecto generado a un paquete del repositorio? → A: No en la v1.
- Q: ¿El recuperador puede buscar literatura en internet? → A: Solo si el proyecto tiene la
  compuerta científica activa, con la capacidad `literature` y su salida controlada (AC10).
- Q: ¿Qué agentes lleva un proyecto de redacción de papers? → A: Los cinco que ya existen en
  la plantilla «Paper científico»: investigador, redactor, revisor, formateador y publicador.
  El diseñador los reutiliza; no propone sustitutos (AC19).

## 1. Problema

Crear un proyecto para un caso de uso nuevo exige hoy escribirlo a mano en el repositorio.

- **Solo hay dos tipos con contenido.** `POST /api/v1/projects` siembra agentes y flujo según
  `use_case_type` (`backend/app/routers/projects.py:101-104`); un proyecto sin plantilla
  empaquetada nace **vacío** (`backend/app/shared/agents_seed.py:194-196`) y, para la
  compuerta, el bucle de revisión y la investigación, **cae en la plantilla de Publicaciones**
  (`backend/app/platform/projects/resolution.py:30-39`).
- **El planificador no crea nada.** SPEC-043 elige agentes de un catálogo cerrado, pero ese
  catálogo son los que el proyecto **ya declara**.
- **Los agentes genéricos no tienen papeles definidos.** Ya se pasan la salida, fallan
  cerrado y pueden revisar (#784), los creados desde la interfaz se ejecutan (#786) y el
  resultado queda en el artículo (#788). Falta lo que un proyecto generado necesita:
  - Todos escriben en `agent_output`: no pueden entregar su trabajo como investigación
    (`research_data`) o borrador (`draft_text`) a un agente de plantilla.
  - El umbral y las vueltas de un revisor genérico son constantes del código
    (`REVIEW_THRESHOLD`, `REVIEW_MAX_LOOPS` en `modules/agents/adapters/generic.py`).
  - Solo un fichero `.agent.md` puede declarar `role: reviewer`; un perfil guardado en base
    de datos, no.
- **Los perfiles `.agent.md` se buscan por nombre en todos los proyectos a la vez**
  (`platform/projects/profiles.py`, `_indice`): dos proyectos con un agente `revisor`
  comparten el primer perfil encontrado. Y la plantilla (grafo, compuerta, investigación)
  solo puede salir del repositorio.
- **Una plantilla puede nombrar cualquier función Python.** El cargador solo exige que
  `entrypoint` tenga forma `modulo:atributo` (`platform/projects/loader.py:167-168`) y el
  motor lo importa (`platform/engine/agents.py:60`). Es aceptable en ficheros revisados
  por PR; **no** lo es si la plantilla la escribe un modelo.

## 2. Objetivos / No-objetivos

- **Objetivos:**
  (a) al crear un proyecto, la persona puede elegir **«generar automáticamente»**: describe
  la necesidad y recibe una propuesta completa de agentes, orden, bucle de revisión y
  harness de controles;
  (b) la propuesta se compone **solo** con piezas de un **catálogo cerrado** versionado en
  el repositorio;
  (c) hay un **mínimo de controles** que ni el modelo ni la persona pueden quitar, y
  controles adicionales obligatorios según el riesgo del caso;
  (d) la propuesta se valida de forma determinista y una persona la revisa y aprueba antes
  de que el proyecto exista;
  (e) el proyecto generado se ejecuta con el motor actual, aislado de los demás, y queda
  trazado cómo se generó.
- **No-objetivos:**
  - Crear o modificar agentes **durante una ejecución**. La generación ocurre al diseñar.
  - Generar código, capacidades o controles nuevos. Lo que no está en el catálogo lo añade
    una persona desarrolladora por PR.
  - Comprobaciones específicas de dominios nuevos (legal, clínico…). La v1 reutiliza los
    controles que ya existen.
  - Exportar un proyecto generado a `backend/projects/`.
  - Agentes en paralelo, delegación entre agentes o herramientas invocadas por decisión
    del modelo.
  - Cambiar la unidad de trabajo: un proyecto generado sigue produciendo un documento con
    el ciclo de estados actual del artículo.
  - Sustituir el Flow Designer, el planificador (SPEC-043) o las plantillas empaquetadas.

## 3. Criterios de aceptación (Given/When/Then)

### Catálogo cerrado

- [ ] **AC1** — *Given* el repositorio *When* arranca la aplicación *Then* carga un
  catálogo versionado con dos listas: **arquetipos de agente** (cada uno con identificador,
  descripción, entradas, salidas, capacidades y función que lo ejecuta) y **controles**
  (identificador, descripción, parámetros con sus límites, y nivel de riesgo a partir del
  cual es obligatorio). Una entrada que nombre una capacidad o función inexistente impide
  la carga con un error que dice cuál.
- [ ] **AC2** — *Given* la v1 del catálogo *Then* contiene al menos los arquetipos
  *recuperador* (busca en la biblioteca del proyecto), *redactor* (produce el documento) y
  *revisor* (puntúa y justifica), y los controles *bucle de revisión*, *aprobación
  humana*, *abstención por fuentes insuficientes* y *compuerta de publicación científica*.
  Contiene además el **equipo de papers** de AC19.
- [ ] **AC19** — *Given* una necesidad de redacción de un paper o manuscrito científico
  *When* el diseñador propone *Then* usa el equipo de papers del catálogo: **investigador →
  redactor → revisor → formateador → publicador**, con las funciones, el bucle de revisión
  (umbral 80, máximo 3 vueltas, se detiene si se agotan) y la compuerta de la plantilla
  `paper-cientifico`. No los sustituye por arquetipos genéricos. La persona puede editar sus
  instrucciones; no puede quitar el publicador, que es quien ejecuta la compuerta.

### Agentes genéricos que sí componen un pipeline

- [ ] **AC3** — *Given* un flujo recuperador → redactor → revisor creado desde el catálogo
  *When* se ejecuta *Then* cada agente recibe la salida del anterior en su prompt.
- [ ] **AC4** — *Given* un revisor del catálogo *When* termina *Then* deja una puntuación
  entre 0 y 100 y sus motivos; con puntuación bajo el umbral el flujo vuelve al redactor,
  y si no puede leerse una puntuación válida la ejecución **se detiene** con error. Nunca
  se asume aprobado.
- [ ] **AC5** — *Given* un agente del catálogo cuya llamada al LLM falla *Then* la
  ejecución termina con error y motivo; el texto del error no pasa al agente siguiente ni
  se guarda como documento.

### Generación

- [ ] **AC6** — *Given* una persona que crea un proyecto *When* elige «generar
  automáticamente» y describe su necesidad *Then* un **agente diseñador** pregunta solo lo
  que falte (objetivo, entradas, resultado esperado, y las preguntas de riesgo de AC11)
  hasta un máximo de turnos configurado; agotado sin la información, termina con error y
  no rellena huecos.
- [ ] **AC7** — *Given* la información completa *When* el diseñador propone *Then*
  devuelve un objeto estructurado que referencia **identificadores del catálogo** (agentes,
  orden, bucle, controles y parámetros) más el nombre, la descripción y las instrucciones
  de cada agente. El modelo **no** puede fijar funciones, rutas, módulos, YAML,
  herramientas ni colecciones: un campo no previsto invalida la propuesta.
- [ ] **AC8** — *Given* una propuesta *When* se valida (sin LLM) *Then* se comprueba que
  todo identificador existe en el catálogo, que el flujo pasa las reglas del motor, que hay
  entre 1 y 6 agentes, que los parámetros están dentro de sus límites y que están todos
  los controles obligatorios. La respuesta lista el motivo por cada regla incumplida.
- [ ] **AC9** — *Given* una propuesta inválida *Then* se reintenta **una vez** con los
  motivos en el prompt; si vuelve a fallar, termina con error. No hay proyecto por
  defecto ni creación parcial.

### Harness y mínimos

- [ ] **AC10** — *Given* cualquier proyecto generado *Then* tiene siempre: aprobación
  humana antes de dar el documento por publicado, traza por paso, RAG limitado a su propio
  proyecto, un máximo de 3 vueltas de revisión y ninguna herramienta con salida a
  internet. La única excepción es el descubrimiento de literatura (`literature`, por
  `safe_get`) cuando la compuerta científica está activa. Ninguna petición a la API, con
  cualquier rol, produce un proyecto generado sin estos mínimos.
- [ ] **AC11** — *Given* las respuestas a las preguntas de riesgo (¿el resultado afecta a
  salud, derechos o dinero de alguien? ¿trata datos personales? ¿se publica fuera del
  equipo?) *Then* la plataforma calcula el nivel de riesgo **con reglas, no con el
  modelo**, y añade los controles obligatorios de ese nivel. La persona puede subir el
  nivel; no puede bajarlo.

### Revisión y creación

- [ ] **AC12** — *Given* una propuesta válida *When* se muestra *Then* la persona ve cada
  agente con sus instrucciones, el flujo, cada control con el motivo por el que está y
  cuáles no puede quitar; puede editar nombres e instrucciones, quitar u ordenar agentes y
  quitar controles opcionales. Cada cambio revalida la propuesta entera.
- [ ] **AC13** — *Given* una propuesta sin aprobar *Then* no existe proyecto, ni agentes,
  ni colecciones. *When* la persona aprueba *Then* se crean proyecto, plantilla, perfiles
  y flujo en una sola transacción; un fallo a mitad no deja restos.
- [ ] **AC18** — *Given* una persona sin rol `admin` *When* intenta abrir, editar o aprobar
  un diseño *Then* la API responde 403 y la interfaz no ofrece «generar automáticamente».
- [ ] **AC14** — *Given* un texto de descripción o un documento que pide saltarse los
  controles o usar una función concreta *Then* el resultado sigue cumpliendo AC7, AC8 y
  AC10.

### Ejecución, aislamiento y traza

- [ ] **AC15** — *Given* un proyecto generado *When* se ejecuta un artículo suyo *Then* el
  motor usa **su** plantilla y **sus** perfiles; nunca cae en la plantilla de Publicaciones
  ni toma el perfil de un agente homónimo de otro proyecto. Si su plantilla no se puede
  cargar, la ejecución falla.
- [ ] **AC16** — *Given* un proyecto generado *Then* queda guardado qué pidió la persona,
  qué propuso el modelo, con qué modelo y versión de catálogo, qué cambió la persona y
  quién aprobó y cuándo.
- [ ] **AC17** — *Given* los proyectos empaquetados existentes *Then* su comportamiento y
  sus tests no cambian.

## 4. Diseño propuesto

### Principio

El modelo **elige**, la plataforma **construye**. El diseñador solo produce un documento de
diseño con identificadores del catálogo y texto; un compilador determinista lo traduce a la
plantilla que el motor ya entiende.

```
descripción ─▶ diseñador (LLM) ─▶ diseño (JSON) ─▶ validador ─▶ revisión humana ─▶ compilador ─▶ proyecto
                   ▲                                   │
                   └───────── 1 reintento ─────────────┘
```

### Catálogo (`backend/app/platform/generator/catalog.yaml`)

```yaml
version: 1
archetypes:
  - id: recuperador
    requires: [rag_results, llm]
    reads: [title, keywords]
    writes: research_data
  - id: redactor
    requires: [llm, llm_stream]
    reads: [research_data, feedback]
    writes: draft_text
  - id: revisor
    requires: [llm]
    reads: [draft_text]
    writes: [approval_score, feedback]
teams:
  - id: paper_cientifico         # los 5 agentes que ya existen (AC19)
    source: backend/projects/paper-cientifico/template.yaml
    agents: [investigador, redactor, revisor, formateador, publicador]
    required_agents: [publicador]
    controls: [human_approval, review_loop, source_abstention, scientific_gate]
controls:
  - id: human_approval
    mandatory_from: low          # siempre
  - id: review_loop
    mandatory_from: medium
    params: {threshold: {min: 60, max: 95}, max_loops: {min: 1, max: 3}}
  - id: source_abstention
    mandatory_from: high
    requires_archetype: recuperador
  - id: scientific_gate
    mandatory_from: never        # solo la trae el equipo de papers
    requires_team: paper_cientifico
```

La función que ejecuta cada arquetipo la fija el catálogo, no la plantilla generada.

Hay dos formas de componer: **arquetipos** sueltos para casos nuevos, y **equipos** ya
probados. El de papers toma agentes, perfiles, grafo y compuerta de la plantilla
empaquetada, que sigue siendo su única definición.

### Reglas de riesgo y de composición (T33.5)

| Respuesta afirmativa | Nivel mínimo |
|---|---|
| Afecta a salud, derechos o dinero de alguien | `high` |
| Trata datos personales | `medium` |
| Se publica fuera del equipo | `medium` |
| Ninguna | `low` |

- Las tres preguntas se responden sí o no; una sin responder invalida el diseño.
- Un control obligatorio obliga a tener el arquetipo que necesita: con riesgo `medium` hace
  falta un revisor, y con `high`, además, un recuperador antes del redactor.
- Un diseño con revisor lleva siempre el control `review_loop`; admite un solo revisor y nada
  se escribe después de él.
- En el equipo de papers, el orden y los parámetros son los de su plantilla. Solo se puede
  quitar el formateador: los demás sostienen un control (`control_agents` en el catálogo).

### Compilación y creación (T33.6)

- El compilador valida antes de traducir: no hay forma de compilar un diseño inválido. Un
  agente no puede llamarse como una clave del estado del pipeline.
- Un equipo se compila desde su plantilla empaquetada, recortada a los agentes elegidos. Las
  plantillas de exportación con ficheros propios no viajan (quedan `generic` y los enlaces).
- Las instrucciones de cada agente de equipo se anteponen a su prompt. El publicador no llama
  al modelo: las suyas quedan guardadas pero no cambian nada.
- `source_abstention` con arquetipos: el recuperador se detiene, sin llamar al modelo, si el
  material sale de menos de `min_sources` documentos distintos.
- Una edición solo se guarda si el diseño resultante es válido; la propuesta original del
  modelo no se modifica. Al aprobar se vuelve a validar.
- La traza de un proyecto existente no caduca; las propuestas sin aprobar, a los 90 días.

### Diálogo y propuesta (T33.7)

- La descripción cuenta como primer turno; el tope es `PROJECT_GENERATOR_MAX_TURNS` (8).
- Objetivo, entradas y resultado esperado solo cuentan si son una **cita literal** de la
  persona. Las respuestas de riesgo llegan como campos aparte: no pasan por el modelo.
- Los controles obligatorios que el modelo omita los añade la plataforma antes de validar.
  Lo que no cumple el esquema no se corrige: se rechaza.
- Si el modelo no responde, la API devuelve 503 y el turno no se consume.

### Piezas

| Pieza | Dónde | Qué hace |
|---|---|---|
| Catálogo y carga | `platform/generator/catalog.py` | Lee y valida el catálogo (AC1, AC2) |
| Runners de arquetipo | `modules/agents/adapters/generic.py` | Amplían el runner de #784: cada arquetipo escribe su clave de `AgentState` y el revisor toma umbral y vueltas del diseño (AC3–AC5) |
| Diseñador | `platform/generator/designer.py`, `dialog.py` | Propuesta y turnos; reutiliza el patrón de `platform/planner/context_agent.py` y `propose.py` |
| Validador y riesgo | `platform/generator/validate.py`, `risk.py` | Sin LLM (AC8, AC11) |
| Compilador | `platform/generator/compile.py` | Diseño → plantilla v1 + perfiles, validados por `platform/projects/loader.py` |
| Creación y traza | `platform/generator/creation.py` | Propuesta, ediciones y aprobación atómica (AC13, AC16) |
| Resolución por proyecto | `platform/projects/resolution.py`, `profiles.py` | Plantilla y perfiles de BD por `project_id` (AC15) |
| API | `routers/project_designs.py` | Ver abajo |
| Interfaz | `frontend/src/platform/` | Opción «Generar automáticamente» y pantalla de revisión |

### API

- `POST /api/v1/project-designs` — abre un diseño con la descripción.
- `GET /api/v1/project-designs/{id}` — estado del diseño, preguntas pendientes y propuesta.
- `POST /api/v1/project-designs/{id}/turns` — responde a una pregunta del diseñador.
- `PATCH /api/v1/project-designs/{id}` — edita la propuesta; devuelve la validación.
- `POST /api/v1/project-designs/{id}/approve` — crea el proyecto.

Todos los endpoints exigen rol `admin` (AC18) y `PROJECT_GENERATOR_ENABLED` (si no, 404).

### Datos

Migración Alembic con:
- `project_designs`: descripción, respuestas, propuesta, cambios, estado, modelo, versión
  de catálogo, aprobador y fechas.
- `project_templates`: plantilla compilada y perfiles, ligados a `project_id`, con versión
  del esquema y del catálogo.

Las plantillas generadas viven en BD, como decidió ADR-0005 para las de usuario. Nada se
escribe en `backend/projects/`.

## 5. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|--------|---------|------------|
| La plantilla generada ejecuta código no previsto | 🔴 | El modelo no fija `entrypoint`; esquema cerrado que rechaza campos extra (AC7, AC14) |
| Inyección en la descripción para quitar controles | 🔴 | Los mínimos los aplica el compilador, no el prompt (AC10, AC14) |
| El modelo local no sabe diseñar bien | 🟠 | Catálogo pequeño, salida validada, un reintento, revisión humana |
| La persona confía en un harness insuficiente para su dominio | 🟠 | La pantalla de revisión dice qué **no** se comprueba (no hay controles de dominio en v1) |
| El riesgo se declara a la baja | 🟠 | Reglas explícitas, respuestas guardadas con autor (AC16) |
| Romper los proyectos existentes al cambiar la resolución | 🟠 | Las plantillas empaquetadas conservan su camino; AC17 |
| Un proyecto generado expone datos de otro | 🔴 | Aislamiento por `project_id` ya existente; revisar antes el estado de #734 |

## 6. Plan de pruebas

- **Unitarias:** carga del catálogo, con entradas rotas (AC1, AC2); validador, una prueba
  por regla (AC8); cálculo de riesgo, todas las combinaciones (AC11); compilador, cuyo
  resultado carga con `load_from` (AC7).
- **Integración (LLM simulado):** flujo de tres arquetipos con paso de salidas (AC3);
  revisor que rechaza, que aprueba y que responde basura (AC4); LLM que falla (AC5);
  diálogo y reintento (AC6, AC9); 403 para cada rol no admin en cada endpoint (AC18); una
  necesidad de paper produce los cinco agentes y su compuerta (AC19); aprobación atómica con fallo inyectado (AC13);
  resolución con dos proyectos y agentes homónimos (AC15); traza (AC16).
- **Seguridad:** propuestas hostiles con `entrypoint`, rutas, herramientas y peticiones de
  quitar controles, por la API directa (AC7, AC10, AC14).
- **Estructural:** un test falla si el compilador toma `entrypoint` de algo que no sea el
  catálogo.
- **EDD:** dataset `generator-golden` con descripciones y las propiedades que debe cumplir
  el diseño (arquetipos presentes, nivel de riesgo, validez); modo `replay` en CI.
- **Manual:** crear en el navegador un proyecto de revisión de contratos y ejecutarlo.
- **Regresión:** suite actual completa (AC17).

## 7. Impacto operativo / observabilidad

- Migración Alembic reversible.
- Flag `PROJECT_GENERATOR_ENABLED`, apagado por defecto.
- Métricas: diseños iniciados, aprobados y fallidos por motivo; reintentos.
- `docs/governance/data-retention.md`: ventana para `project_designs` (guarda texto libre
  de la persona).
- *Rollback:* apagar el flag impide generar; los proyectos ya creados siguen funcionando.

## 8. Backlog (sincronización SDD)

El orden importa: primero los agentes del catálogo tienen que funcionar (T33.2–T33.3) y la
resolución por proyecto (T33.4); la generación va después. T33.2–T33.4 parten de lo ya hecho
en #784, #786 y #788.

```yaml
# sdd-sync v1
epic:
  id: E33
  title: "Generador de proyectos con agentes y harness desde un catálogo cerrado"
  area: area/backend
tasks:
  - id: T33.1
    title: "Catálogo cerrado de arquetipos de agente y controles, con validación al cargar"
    sev: high
    depends_on: []
    acceptance: [AC1, AC2, AC19]
  - id: T33.2
    title: "Arquetipos que entregan su trabajo como investigación o borrador"
    sev: high
    depends_on: [T33.1]
    acceptance: [AC3, AC5]
  - id: T33.3
    title: "Arquetipo revisor con umbral y vueltas configurables, también en perfiles de base de datos"
    sev: high
    depends_on: [T33.2]
    acceptance: [AC4]
  - id: T33.4
    title: "Plantillas y perfiles en BD resueltos por proyecto"
    sev: high
    depends_on: []
    acceptance: [AC15, AC17]
  - id: T33.5
    title: "Validador del diseño, nivel de riesgo y controles mínimos (sin LLM)"
    sev: high
    depends_on: [T33.1]
    acceptance: [AC8, AC10, AC11, AC19]
  - id: T33.6
    title: "Compilador de diseño a proyecto, con creación atómica y traza"
    sev: high
    depends_on: [T33.3, T33.4, T33.5]
    acceptance: [AC7, AC13, AC16, AC19]
  - id: T33.7
    title: "Agente diseñador y API de diseños, con pruebas de entradas hostiles"
    sev: medium
    depends_on: [T33.6]
    acceptance: [AC6, AC7, AC9, AC14, AC18]
  - id: T33.8
    title: "Interfaz: generar automáticamente y revisar la propuesta antes de aprobar"
    sev: medium
    depends_on: [T33.7]
    acceptance: [AC12, AC13, AC18]
  - id: T33.9
    title: "Dataset EDD del diseñador"
    sev: low
    depends_on: [T33.7]
    acceptance: [AC7, AC8, AC11, AC19]
```
