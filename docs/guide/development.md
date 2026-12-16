# Desarrollo del repositorio

## Estructura de carpetas

El backend real vive en `backend/app/` (el `app/` de la raíz no es el código de la
aplicación).

```
.
├── dev-local.cmd               # Arranque unificado Windows (Qdrant + backend + frontend + docs)
├── docker-compose.yml          # Stack completo con Docker (Postgres, Qdrant, Ollama, Redis…)
├── CLAUDE.md                   # Arquitectura en una página y reglas del repo
│
├── backend/
│   ├── requirements.in / .txt  # Rangos y lock con hashes
│   ├── config.yaml             # Configuración de desarrollo (sin secretos)
│   ├── alembic/                # Migraciones del esquema
│   ├── projects/
│   │   ├── paper-cientifico/   # Primer caso de uso
│   │   └── publicaciones/
│   │       ├── template.yaml   # Agentes, capacidades, secuencia y bucles del proyecto
│   │       └── agents/*.agent.md  # Perfiles que se clonan a base de datos
│   ├── evals/
│   │   ├── agent_behavior/     # Harness EDD: datasets, métricas, gate de regresión
│   │   └── model_benchmark/    # Comparación de modelos foundation
│   ├── tests/                  # pytest (conftest.py protege la base de desarrollo)
│   └── app/
│       ├── main.py             # FastAPI app · lifespan · middlewares · routers
│       ├── core/               # config · database · security · rate_limit · stream_auth
│       ├── models/             # ORM SQLAlchemy y DTOs, un módulo por entidad
│       ├── platform/           # El builder, independiente de cualquier proyecto
│       │   ├── engine/         # GraphSpec → StateGraph · enrutado del bucle de revisión
│       │   ├── capabilities/   # registry · binding · rag · tools
│       │   ├── projects/       # Carga y validación de template.yaml
│       │   ├── llm.py          # Dispatcher único Anthropic / Ollama / OpenAI
│       │   ├── explainability.py  # Traza por paso (agent_run_steps)
│       │   ├── project_context.py · project_access.py  # Aislamiento por proyecto
│       │   ├── egress.py       # Única salida a destinos elegidos por usuario o modelo
│       │   └── bus.py          # Eventos SSE y señales entre workers (memoria o Redis)
│       ├── modules/            # agents · articles · ai · auth (dominio, aplicación, adapters)
│       │   └── agents/
│       │       ├── application/use_cases.py  # Orquestador del pipeline
│       │       └── adapters/   # investigador · redactor · revisor · formateador · publicador
│       ├── routers/            # auth · projects · agents · articles · flows · publications
│       │                       # ai · config · audit · notifications · checkpoints · health
│       └── shared/             # Siembra de agentes · cliente de Qdrant
│
├── frontend/
│   ├── index.html · index.public.html   # Dos builds de Vite: app y página pública
│   ├── ds/                   # Sistema de diseño: tokens, fuentes, guías y ejemplos visuales
│   └── src/
│       ├── main.jsx            # Registra el proyecto en el builder al arrancar
│       ├── platform/           # Builder: cliente HTTP, stores, Flow Designer, agentes, documentos
│       └── projects/
│           └── publicaciones/  # Artículos, ejecución, publicaciones, maquetación · catalog.jsx
│
├── docs/
│   ├── specs/ · adr/           # Fuente de verdad de la definición (SDD)
│   ├── governance/             # GOVERNANCE, retención de datos, protección de rama…
│   ├── bitacora/               # Una entrada por tarea resuelta
│   ├── onboarding/             # Contenido editable de la guía para colaboradores
│   ├── public/onboarding/      # Guía generada (agent-factory-por-dentro.html)
│   └── public/design-system/   # Referencia visual del sistema de diseño (copia sincronizada de tokens)
│
├── scripts/                    # validate_specs · run-task.sh · build_onboarding · sync_design_system_docs · migraciones RAG
├── .claude/                    # Agentes de desarrollo, comandos, skills y hooks
└── qdrant/ · storage/          # Binario de Qdrant y sus datos locales
```

`platform/` no conoce a ningún proyecto concreto: ni el backend nombra agentes en el
motor, ni el frontend importa de `projects/` desde `platform/` (hay tests que lo
comprueban).

## Tests y evaluación

Backend, desde `backend/`. Las variables son obligatorias: sin ellas la validación de
configuración aborta al importar.

```bash
DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q
python -m pytest tests/test_auth_rate_limit_lockout.py -v     # un archivo
python -m pytest -k lockout -v                                 # por nombre
```

- La suite no necesita red ni servicios: Qdrant, la base y los proveedores son
  dobles, y cada test fija su propia base SQLite temporal.
- `tests/conftest.py` **aborta la sesión** si la base efectiva apunta a
  `backend/data/` o no es SQLite: los fixtures borran tablas y vaciarían tu base de
  desarrollo. No debilites esa guarda.
- Hay tests estructurales que protegen reglas de arquitectura (capas del frontend,
  aislamiento por proyecto, egress, migraciones frente a modelos, retención de datos).

Frontend, desde `frontend/`: **las dos builds** deben pasar antes de una PR.

```bash
npm run build          # app principal
npm run build:public   # página pública de publicaciones
```

Evaluación del comportamiento de los agentes, desde `backend/`
([ADR-0006](../adr/0006-adopt-evaluation-driven-development.md)):

```bash
python -m evals.agent_behavior.runner --dataset redactor-smoke --mode replay
python -m evals.agent_behavior.gate          # gate de regresión contra thresholds.yaml
```

`replay` reproduce salidas grabadas y **no evalúa al modelo**; solo `live` lo hace. El
gate corre en CI en las PRs que tocan agentes, prompts, el dispatcher o el motor.

## Desarrollo asistido por agentes (Claude Code)

Además de los agentes *de producto* (el pipeline editorial), el repositorio
incluye **agentes de desarrollo** en `.claude/` para trabajar el backlog de
hardening de forma asistida.

Hay **dos** agentes de desarrollo, cada uno con su comando:

| Agente | Comando | Qué hace |
|--------|---------|----------|
| [`sdd-sync`](../../.claude/agents/sdd-sync.md) | `/sdd-sync [--apply]` | Reconcilia las épicas/tareas del GitHub Project con la **fuente de verdad** (specs/ADRs). |
| [`task-runner`](../../.claude/agents/task-runner.md) | `/resolve-task <#>` | Implementa **una** tarea del backlog de extremo a extremo. |

Las specs, además, **nacen y maduran** con la capa de autoría
[Spec Kit](https://github.com/github/spec-kit) adaptada a este repo
([ADR-0007](../adr/0007-adopt-spec-kit-authoring-layer.md)):
`/speckit-specify` (crear SPEC en Draft), `/speckit-clarify` (ambigüedades),
`/speckit-checklist` (calidad de requisitos) y `/speckit-analyze`
(consistencia SPEC↔ADR↔tareas). Detalle:
[docs/governance/speckit-authoring-aids.md](../governance/speckit-authoring-aids.md).

### Flujo de funcionamiento (de la spec al merge)

```
/speckit-specify → clarify → checklist → analyze   ← autoría (recomendado en DoR)
        ▼
docs/specs/SPEC-NNN (bloque sdd-sync)          ← fuente de verdad (definición)
        │  /sdd-sync --apply
        ▼
GitHub Project: épica + tareas (issues)        ← estado de ejecución
        │  /resolve-task <#>
        ▼
task-runner: rama feat/… → implementa → pytest/build
        │  bitácora (docs/bitacora) + push + PR a develop (Closes #N)
        ▼
CI (tests · build · specs · secretos) + review + branch protection
        ▼
Merge a develop  →  criterios de aceptación verificados
```

Los dos agentes cubren tramos distintos del ciclo SDD: `sdd-sync` lleva la
**definición** (specs) al backlog; `task-runner` lleva una tarea del backlog a
**código + PR**. El estado de ejecución (open/closed, progreso) vive siempre en
GitHub; los agentes no lo manipulan a mano.

### `sdd-sync` — del spec al backlog

[`.claude/agents/sdd-sync.md`](../../.claude/agents/sdd-sync.md) reconcilia el backlog
con las especificaciones, **sin tocar el estado de ejecución**:

1. Lee `docs/specs/SPEC-*.md` en estado `Ready`/`In progress`/`Done` y su bloque
   estructurado `sdd-sync` (sección 8 de la spec): épica + tareas con `id`
   estable, `sev`, `depends_on` y `acceptance`.
2. Empareja con los issues `epic`/`task` por un **marcador oculto** del cuerpo
   (no por título): así es idempotente y no duplica.
3. Calcula el diff y lo clasifica: **CREATE · UPDATE · ADOPT** (adopta issues del
   bootstrap añadiéndoles el marcador) **· DRIFT** (huérfanos) **· NO GESTIONADO**.
4. **Dry-run por defecto** (solo imprime el plan); aplica los cambios únicamente
   con `--apply`. Nunca cierra, borra ni reabre issues.

### `task-runner` — implementa una tarea

[`.claude/agents/task-runner.md`](../../.claude/agents/task-runner.md) resuelve una
tarea a partir de su número de issue:

1. **Lee la tarea** (`gh issue view <N>`): *Problema*, *Definition of Done* y
   *Dependencias* ("Bloqueada por: #X").
2. **Verifica dependencias**: si alguna está abierta, se detiene y avisa.
3. **Carga contexto**: spec/ADR referenciados y archivos implicados.
4. **Implementa** en una rama `feat|fix|sec|docs|chore/…` (nunca en `develop`).
5. **Verifica** (`pytest`, `npm run build`) como parte del DoD.
6. **Escribe la bitácora** datada en [`docs/bitacora/`](../bitacora/) (una
   entrada por ejecución exitosa).
7. **Sube la rama y abre la PR** a `develop` con `Closes #<N>`. No mergea la PR ni
   cierra el issue a mano (el `Closes` lo hace al mergear).
8. **Reporta** el cumplimiento de cada punto del DoD, la bitácora y el enlace de PR.

### Guardarraíles y CI (harness)

Refuerzan la gobernanza a dos niveles:

- **Guardarraíles de sesión** ([`.claude/hooks/`](../../.claude/hooks/), hooks
  `PreToolUse`): bloquean commit/push directo a ramas protegidas, force-push,
  `--no-verify`, `git add -f` de secretos y `rm -rf` catastrófico; piden
  confirmación en operaciones destructivas. Avisan **antes** de actuar.
- **CI** ([`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)): en cada PR a
  `develop` corre tests de backend, build de frontend, validación de specs
  ([`scripts/validate_specs.py`](../../scripts/validate_specs.py)), auditoría de
  dependencias (`pip-audit` y `npm audit`) y escaneo de secretos (gitleaks). El
  gate de evaluación de agentes ([`edd-gate.yml`](../../.github/workflows/edd-gate.yml))
  corre solo en las PRs que tocan agentes, prompts, el dispatcher o el motor.

### Usar los agentes desde la terminal

Dentro de una sesión de Claude Code (`claude` en la raíz del repo, o la extensión de
VS Code):

```text
/resolve-task 119        # implementa la tarea #119 (acepta varios números)
/sdd-sync                # plan de reconciliación specs → issues (dry-run)
/sdd-sync --apply        # aplica los cambios al GitHub Project
```

Sin sesión interactiva, desde Git Bash:

```bash
bash scripts/run-task.sh 119
bash scripts/run-task.sh 119 120 121
```

Requisitos: la CLI `claude` y `gh` autenticado con scopes `repo` y `project`
(`gh auth login --scopes project`). Si acabas de instalar `gh`, reinicia VS Code para
que la terminal lo encuentre.

> `/resolve-task` **se detiene si alguna dependencia sigue abierta**, aunque ya esté
> implementada: una tarea terminada cuyo issue no se ha cerrado bloquea a las que
> dependen de ella. Ciérrala por el flujo (PR con su bitácora y `Closes #N`) antes.

### Guía interactiva para colaboradores

[`docs/public/onboarding/agent-factory-por-dentro.html`](../public/onboarding/agent-factory-por-dentro.html)
es una página autocontenida (se abre directamente en el navegador, y la web de docs la
sirve en `/onboarding/agent-factory-por-dentro.html`) con:

- el proyecto y el pipeline de agentes;
- la arquitectura explorable, con un recorrido paso a paso de una ejecución;
- las **tareas abiertas en un Gantt sin fechas**, por olas de dependencias o por
  persona, con la ficha de cada tarea y su `/resolve-task N`;
- cómo ejecutar una tarea, añadir tareas o épicas y regenerar la propia página.

No se edita a mano: la genera [`scripts/build_onboarding.py`](../../scripts/build_onboarding.py).

```bash
python scripts/build_onboarding.py               # estado de los issues desde GitHub
python scripts/build_onboarding.py --sin-github  # usa la copia docs/onboarding/issues.json
```

Tareas, severidad, dependencias y criterios salen de las specs; número y estado de
cada issue, de GitHub; lo editorial (alcance, archivos, «ojo con», reparto) de
[`docs/onboarding/tareas.yaml`](../onboarding/tareas.yaml) y la arquitectura de
[`docs/onboarding/arquitectura.yaml`](../onboarding/arquitectura.yaml).
Regénerala tras `/sdd-sync --apply` o al mergear PRs que cierran tareas. Detalle en
[`docs/onboarding/README.md`](../onboarding/README.md).

### graphify (grafo de conocimiento del código)

Herramienta **de desarrollo** (no es funcionalidad del producto) que convierte el
backend en un grafo de conocimiento navegable: *god nodes*, comunidades y
relaciones entre archivos extraídas por AST. Útil para orientarse en el código y
para que Claude Code responda preguntas de arquitectura con un subgrafo acotado en
lugar de un grep completo. Skill de Claude Code: `/graphify`.

```bash
pip install -r requirements-dev.txt   # instala graphifyy (separado del runtime)

# Construir / actualizar el grafo del backend (solo AST, sin coste de API)
graphify update backend

# Consultar el grafo ya construido
graphify explain "call_llm()" --graph backend/graphify-out/graph.json
graphify path "UserModel" "ArticleModel" --graph backend/graphify-out/graph.json
```

El grafo se genera en `backend/graphify-out/` (`graph.json`, `graph.html`,
`GRAPH_REPORT.md`) y está **ignorado por git** — es un artefacto local por máquina.
Los hooks del guardián de graphify viven en `.claude/settings.local.json` (local,
no versionado) para no afectar a otras máquinas ni al CI. Opcionalmente,
`graphify hook install` añade un hook `post-commit` que reconstruye el grafo tras
cada commit. Web del proyecto: <https://graphify.net>.

## Spec-Driven Development (SDD)

El proyecto trabaja con **Spec-Driven Development**: la especificación va *antes*
que el código. Decisión y proceso en
[ADR-0002](../adr/0002-adopt-spec-driven-development.md).

### Flujo

```
Idea ─▶ Spec (docs/specs) ─▶ ADR si hay decisión arquitectónica
     ─▶ Bloque sdd-sync en la spec ─▶ /sdd-sync --apply ─▶ Épica + Tareas (GitHub Project)
     ─▶ /resolve-task <#> ─▶ Rama feat/… ─▶ PR contra develop
     ─▶ CI verde + revisión ─▶ Verificación de criterios de aceptación ─▶ Merge
```

La **fuente de verdad** de la definición es `docs/specs` + `docs/adr`; el
**estado de ejecución** vive en el GitHub Project. El agente
[`sdd-sync`](../../.claude/agents/sdd-sync.md) reconcilia una con otra (ver
[GOVERNANCE §7](../governance/GOVERNANCE.md)).

### Cómo añadir una especificación (y crear tareas nuevas)

1. **Crea la spec** con `/speckit-specify "descripción"` (o a mano desde
   [`docs/specs/TEMPLATE.md`](../specs/TEMPLATE.md)) como `SPEC-NNN-titulo.md`
   (ID incremental, no se reutiliza). Rellena problema, objetivos, **criterios de
   aceptación** (Given/When/Then) y el resto, y madúrala con `/speckit-clarify`,
   `/speckit-checklist` y `/speckit-analyze`.
2. **Declara épica y tareas** en el bloque `sdd-sync` (sección 8) con `id`
   estables, `sev`, `depends_on` y `acceptance`. Cambia el **Estado** a `Ready`.
3. **Regístrala** en el índice de [`docs/specs/README.md`](../specs/README.md) y,
   si hay decisión arquitectónica, añade el **ADR** correspondiente.
4. Abre la PR `docs/…` a `develop`. La CI valida el formato del bloque con
   [`scripts/validate_specs.py`](../../scripts/validate_specs.py).
5. Tras el merge, ejecuta **`/sdd-sync`** (revisa el plan) y **`/sdd-sync --apply`**
   para crear/actualizar la épica y las tareas en el GitHub Project. Luego
   **`/resolve-task <#>`** por cada tarea, en el orden que marcan sus dependencias.
6. Regenera la [guía para colaboradores](#guía-interactiva-para-colaboradores) para
   que las tareas nuevas aparezcan en ella.

> **Una tarea nueva en una épica que ya existe** no necesita spec nueva: añádela al
> bloque `sdd-sync` de su spec (y, si hace falta, su criterio en la sección 3), valida,
> PR y `/sdd-sync --apply`. **Nunca crees issues de épica o tarea a mano**: sin el
> marcador oculto que pone `/sdd-sync` quedan «no gestionados», y un duplicado bloquea
> la sincronización.

#### En un área existente vs. un área nueva

Las áreas registradas son: `area/security`, `area/infra`, `area/backend`,
`area/observability`, `area/governance`, `area/ux`, `area/evaluation`, `area/qa`.

- **Área existente (p. ej. Observabilidad `area/observability` E5, o UX/diseño
  `area/ux` E7 — ver [SPEC-003](../specs/SPEC-003-ux-design-system-accessibility.md)):**
  basta con los pasos de arriba; en el bloque `sdd-sync` pon el `epic.area`
  correspondiente y un `epic.id` de esa área o uno nuevo si abres otra épica.
- **Área nueva (la que no esté en la lista de arriba):** primero **da de alta el
  área** (es un cambio de gobernanza, no solo una spec). Tomando `area/<nueva>`:
  1. Añade la label `area/<nueva>` en [`scripts/seed_github_project.py`](../../scripts/seed_github_project.py) (lista `LABELS`)
     y créala en GitHub (`gh label create area/<nueva>`).
  2. Añádela al conjunto `ALLOWED_AREAS` de
     [`scripts/validate_specs.py`](../../scripts/validate_specs.py) para que la CI la acepte.
  3. Refléjala en [GOVERNANCE §7](../governance/GOVERNANCE.md) y en el
     [backlog](../backlog/).
  4. Ya puedes crear la spec con `epic.area: area/<nueva>` y un `epic.id` nuevo, y
     seguir el flujo normal (`/sdd-sync --apply` → `/resolve-task`).

### Documentación

| Documento | Contenido |
|-----------|-----------|
| [docs/specs/](../specs/) | Especificaciones + plantilla y ciclo de vida (Draft→Ready→Done). |
| [docs/adr/](../adr/) | Architecture Decision Records. |
| [docs/governance/GOVERNANCE.md](../governance/GOVERNANCE.md) | Roles, **Definition of Ready/Done**, política de revisión, fuente de verdad. |
| [CONTRIBUTING.md](../../CONTRIBUTING.md) | Flujo de contribución (SDD) y estándares. |
| [SECURITY.md](../../SECURITY.md) | Política y modelo de amenazas. |
| [docs/backlog/](../backlog/) | Épicas y tareas de hardening (overview). |
| [docs/bitacora/](../bitacora/) | Bitácora de tareas resueltas (una entrada por ejecución). |
| [docs/governance/data-retention.md](../governance/data-retention.md) | Qué se guarda y cuánto tiempo (`RETENTION_*`). |
| [docs/onboarding/](../onboarding/) | Guía interactiva para colaboradores y cómo regenerarla. |
| [frontend/ds/](../../frontend/ds/README.md) | Sistema de diseño: marca, fuentes, color, [tokens](../../frontend/ds/tokens.md), [accesibilidad](../../frontend/ds/ACCESSIBILITY.md) y ejemplos visuales (`preview/`, `ui_kits/`). Los valores reales están en [`colors_and_type.css`](../../frontend/ds/colors_and_type.css). |
| [docs/public/design-system/](../public/design-system/index.html) | **Referencia visual del sistema de diseño**: una página por secciones (color, tipografía, componentes, accesibilidad, tema oscuro…). La sirve la web de docs en `/design-system/`. Ver [docs/guide/design-system.md](design-system.md). |

### Backlog y GitHub Project

El **bootstrap inicial** del GitHub Project (jerárquico: campo `Epic`,
sub-issues épica→tareas, DoD y dependencias) se hace una sola vez:

```bash
# Bootstrap del Project con todo el backlog (requiere gh con scope project)
python scripts/seed_github_project.py

# Eliminar el Project y sus issues (destructivo)
python scripts/delete_github_project.py --yes
```

`seed_github_project.py` es un **script de un solo uso**, no un sync incremental
(y con `--force` recrea el Project de forma destructiva). A partir del bootstrap, las
épicas/tareas se mantienen al día desde las specs con **`/sdd-sync --apply`** (agente
[`sdd-sync`](../../.claude/agents/sdd-sync.md)).

El backlog vive hoy en **dos tableros** de GitHub Projects, ambos con un campo `Epic`:

| Tablero | Épicas |
|---|---|
| [Hardening & Platform Backlog](https://github.com/users/onpremialabs/projects/7) | E1–E12: bootstrap y hardening |
| [Roadmap: calidad, evaluación y vistas agénticas](https://github.com/users/onpremialabs/projects/8) | E13 y de E14 en adelante: selección de modelos, QA, evaluación con deepeval, portada, trazabilidad, entrada de referencia, fine-tune |

> `/sdd-sync --apply` decide el tablero por la épica del issue y rellena su campo
> `Epic`. La tabla que asigna épicas a tableros vive en
> [`.claude/agents/sdd-sync.md`](../../.claude/agents/sdd-sync.md) (paso 4.3); una épica
> nueva va al roadmap salvo que esa tabla diga otra cosa.

En cada tablero: **View ▸ Group by ▸ Epic**, o una vista **Roadmap**. Para
implementar una tarea: `/resolve-task <#>` o `bash scripts/run-task.sh <#issue>`.
