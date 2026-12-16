# El pipeline de Paper científico

## Cómo funciona la plataforma

La plataforma organiza el trabajo en **proyectos**. Cada proyecto tiene:

- Un **tipo de caso de uso** (`paper_cientifico`, `desarrollo`, `marketing`, `tiqueting`, `diseno`, `custom`)
- Un conjunto de **agentes** creados a partir de perfiles configurables (modelo LLM, temperatura, RAG, prompt template)
- Una **biblioteca documental** propia indexada en Qdrant para dotar a los agentes de contexto
- Un **diseñador de flujos visual** donde se conectan los agentes en el orden deseado

```
Plataforma
├── Proyecto A: Paper científico
│   ├── Agentes: investigador, redactor, revisor, formateador, publicador
│   └── Flujo: investigador → redactor → revisor → formateador → publicador
│
├── Proyecto B: Desarrollo de software
│   ├── Agentes: arquitecto, backend-dev, frontend-dev, qa-tester, code-reviewer
│   └── Flujo: arquitecto → backend-dev → qa-tester → code-reviewer
│
└── Proyecto C: Marketing
    ├── Agentes: estratega, copywriter, seo-specialist
    └── Flujo personalizado
```

### Ciclo de vida de una ejecución

1. El usuario crea un **artefacto** (artículo, ticket, tarea…) en su proyecto.
2. Selecciona una **secuencia de agentes** y lanza la ejecución.
3. La API resuelve y autoriza el **proyecto activo** (cabecera `X-Project-Id`); todo lo que la ejecución lee o escribe queda acotado a él.
4. El **motor** construye el `StateGraph` de LangGraph desde el `GraphSpec` del proyecto (`backend/projects/<slug>/template.yaml`: secuencia y bucles de revisión) y ejecuta cada nodo.
5. Cada agente recibe el estado acumulado y sus **capacidades** (RAG, LLM, formato…), lo enriquece y lo pasa al siguiente. Los modelos se llaman siempre por el dispatcher único `platform/llm.py`.
6. Cada paso deja una **traza** en `agent_run_steps` (modelo, fuentes RAG, tokens, latencia, decisión del revisor) que sirve `GET /api/v1/agents/{id}/explain`.
7. Los eventos se emiten en tiempo real vía **Server-Sent Events (SSE)**.
8. Al terminar, el artefacto se actualiza en la base de datos y queda disponible para revisión humana.

La forma del pipeline **es un dato**: añadir un agente o cambiar el bucle se hace en
`template.yaml`, no en Python, y la plantilla se valida al cargar (capacidad
inexistente, nodo no declarado o perfil que falta fallan al arrancar). El bloque
`output:` (`formats: [html, latex, docx]`, `template: generic`; SPEC-044 y SPEC-039) declara los formatos de
exportación del artículo y también se valida al cargar: `pdf` (compilación en sandbox con TeX Live
de la imagen Docker, ADR-0014) se ofrece solo si hay motor, `docx` (`GET /articles/{id}/paper.docx`, SPEC-039/T27.3) no necesita ninguno, y un formato, plantilla o clave desconocidos fallan al cargar, no al exportar. Sin bloque, solo HTML.

## Flujo de redacción de papers

```mermaid
flowchart TD
    START([Inicio]) --> INPUT["📝 Primera ejecución (modal)\nTítulo · Descripción (opcional)\nElegir documentos del RAG o subir uno nuevo"]
    INPUT --> INV

    subgraph INV_BLOCK["Etapa 1 — Investigación"]
        INV["🔍 Investigador"]
        RAG["RAG (Qdrant)\nbucket del agente + biblioteca compartida\nextrae título/autores de cada documento"]
        SYNTH["Síntesis LLM\nmodelo del agente con fuentes\ntope de 1024 tokens"]
        INV --> RAG --> SYNTH
    end

    INV --> RED["✍️ Redactor\nMarkdown · streaming · num_ctx 4096"]
    RED --> REV["🧐 Revisor\nscore 0-100 · coherencia"]

    REV -- "score < 80\n(máx. 3 iteraciones)" --> RED
    REV -- "no coherente" --> HITL{"⏸️ HITL — decisión del usuario\n¿Subir otra fuente o continuar?"}
    HITL -- "Subir documento" --> INV
    HITL -- "Continuar" --> FMT
    REV -- "aprobado y coherente" --> FMT["📐 Formateador\nAPA · IEEE · Vancouver · Chicago · Nature\ncitas + referencias deterministas"]

    FMT --> PUB["📢 Publicador\nGuarda en DB · maquetación tipo paper (paper_html)\nqueda pendiente de aprobación humana"]
    PUB --> END([Pendiente de aprobación])
```

> **Primera ejecución**: al lanzar el flujo, el usuario indica en el modal el
> **título**, una **descripción/enfoque** opcional y las **fuentes**: puede
> elegir documentos ya cargados en el RAG o subir uno nuevo. Esas fuentes son las
> que usa el Investigador (no hay scraping web).

### Paso a paso

| Paso | Agente | Modelo por defecto (Anthropic · Ollama) | Qué hace |
|---|---|---|---|
| 1 | **Investigador** | `claude-opus-5` · `gemma2:2b` (sin fuentes en Ollama: `llama3.2:1b`) | Busca contexto en **RAG (Qdrant)**: en su bucket **y en la biblioteca compartida** del proyecto (`__library__`), con re-ranking semántico; los `rag_doc_ids` elegidos en el modal tienen precedencia. Extrae **título y autores** de cada documento (metadatos PDF + heurística de primera página) para construir citas reales. Sintetiza el contexto con LLM (`timeout 600s`, `num_ctx 8192`, tope de **1024 tokens** de salida). **No realiza scraping web ni consulta APIs externas**; sus fuentes son las del RAG. |
| 2 | **Redactor** | `claude-sonnet-5` · `llama3.2:3b` | Recibe el contexto de investigación y genera un borrador académico estructurado en Markdown (Abstract, Introducción, Metodología, Resultados y Discusión), emitido token a token. Incorpora el feedback del Revisor en iteraciones sucesivas. `num_ctx 4096`, `keep_alive 0`. |
| 3 | **Revisor** | `claude-sonnet-5` · `llama3.2:1b` | Evalúa el borrador (score 0-100 + **coherencia**) y lista comentarios. Si `score < 80` y `loop_count < 3`, reenvía al Redactor. Si determina que la redacción **no es coherente**, dispara un **HITL** que pregunta al usuario: *subir otra fuente* (reejecuta la investigación con el nuevo documento) o *continuar* con el borrador actual. `num_ctx 4096`, `keep_alive 0`. |
| 4 | **Formateador** | `claude-haiku-4-5` · `llama3.2:3b` | Cambia únicamente las marcas de cita y construye la sección de Referencias según el estilo solicitado: **APA**, **IEEE**, **Vancouver**, **Chicago**, **Nature** o **ACL**. **Nunca elimina ni altera texto** (SPEC-044): si el borrador lleva marcadores `[F#]` convierte las citas en código, sin modelo, con el mismo número o autor-año que la bibliografía; si no los lleva, un modelo puede reescribir las citas trozo a trozo (`num_ctx 4096`, nunca un trozo recortado) y su salida solo se acepta si, sin las marcas de cita, es idéntica al original bloque a bloque. Una cita que no se puede resolver se deja como está y se avisa. Lo que haya tras la lista de referencias (un apéndice) se conserva. La traza lleva el camino usado y el recuento de cabeceras y párrafos antes y después (`formatter_report`). |
| 5 | **Publicador** | — (no usa LLM) | Escribe `formatted_text` (o `draft_text` si el formateador no se ejecutó) en la base de datos, evalúa la compuerta de publicación si el proyecto la declara y deja el artículo pendiente de aprobación; solo una persona lo publica. Además genera la **maquetación tipo paper** (HTML imprimible, una plantilla por formato de cita) y la guarda en `paper_html`, accesible en `GET /api/v1/articles/{id}/paper`. Si el proyecto declara `latex` en `output.formats`, el artículo también se descarga como `GET /api/v1/articles/{id}/paper.tex` y `paper.bib`, generados bajo demanda y sin LLM (SPEC-044); `GET /articles/{id}/exports` dice qué descargas ofrece y qué plantillas tiene el proyecto. **Plantillas (SPEC-039/T27.4):** `output.template` es `generic` o un id del catálogo `output.templates` del `template.yaml` (cada plantilla: `id`, `name`, `formats`, `preamble` bajo `<proyecto>/export/`, `files` opcionales `.sty`/`.cls`, `license`, `source`, o solo `official_url` para enlazar a la oficial); se valida al cargar, sin tocar Python, y `?template=<id>` en `paper.tex`/`paper.zip`/`paper.pdf` elige una (id desconocido: 422). El `.docx` no usa plantilla. |

> **Gestión de memoria** (Ollama): cada agente usa `keep_alive=0` para descargar el modelo de la RAM/VRAM al terminar, evitando conflictos de KV-cache entre agentes. `num_ctx` está fijado por agente para controlar el uso de RAM sin sacrificar calidad.
>
> **Modelo de cada paso**: los modelos de la tabla salen del bloque `models:` de cada `.agent.md`. Se resuelven con una cascada (ajustes de la ejecución → `.agent.md` → default del proveedor), así que el modelo elegido en el nodo del Flow Designer manda sobre el perfil. Ver [Elegir el modelo](#elegir-el-modelo-models-frente-a-model).

### Revisión, bucle automático y decisión humana (HITL)

```
Redactor ──► Revisor ──(score ≥ 80 y coherente)──► Formateador
    ▲           │
    │ score<80  │ no coherente
    │ y loops<3 ▼
    └──────  ⏸️ HITL — pregunta al usuario
                 ├─ Subir documento ─► vuelve al Investigador (nueva fuente)
                 └─ Continuar ───────► Formateador
```

- **Bucle automático**: el contador `loop_count` se incrementa solo cuando el
  Revisor rechaza por `score < 80`; reenvía al Redactor hasta 3 veces y luego
  avanza igualmente para no bloquear el pipeline.
- **HITL (human-in-the-loop)**: si el Revisor considera que la redacción **no es
  coherente** y hay un cliente escuchando (SSE), **pausa** y pregunta al usuario:
  - **Subir documento** → vuelve al **Investigador** para rehacer la investigación
    con la nueva fuente (hasta 3 reintentos; luego continúa automáticamente).
  - **Continuar** → sigue con el borrador actual hacia el Formateador.

  En modo headless (sin oyente) la decisión por defecto es **continuar**. El
  usuario responde vía `POST /api/v1/agents/{article_id}/decision`.

### Ejecutar el pipeline

**Desde la UI (primera ejecución):**

1. En el **Flow Designer**, pulsa **Ejecutar pipeline**.
2. Indica el **título**, una **descripción / enfoque** (opcional) y las **fuentes
   de información (RAG)**: elige documentos ya cargados o **sube uno nuevo**. En
   *Opciones avanzadas* puedes añadir palabras clave y una estructura.
3. Pulsa **Ejecutar pipeline**. Los eventos aparecen en tiempo real en el panel de
   ejecución; si el Revisor lanza un **HITL**, responde ahí (subir fuente / continuar).

> Para reejecutar sobre un artículo existente, ve a su detalle → **Reejecutar
> pipeline** y selecciona los agentes y el orden.

**Desde la API:**

```bash
curl -X POST http://localhost:8000/api/v1/agents/{article_id}/run \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "flow_sequence": ["investigador", "redactor", "revisor", "formateador", "publicador"]
  }'
```

**Cancelar un pipeline en ejecución:**

```bash
curl -X DELETE http://localhost:8000/api/v1/agents/{article_id}/run \
  -H "Authorization: Bearer <token>"
```

El artículo queda en estado `DRAFT` con el contenido parcial generado hasta el momento.

**Seguimiento SSE en tiempo real:**

`EventSource` no puede enviar la cabecera `Authorization`, así que el JWT no viaja en
la URL: primero se pide un ticket de un solo uso y con él se abre el stream.

```bash
curl -X POST http://localhost:8000/api/v1/agents/{article_id}/stream-ticket \
  -H "Authorization: Bearer <token>"          # → {"ticket": "..."}
```

```
GET /api/v1/agents/{article_id}/stream?ticket=<ticket>
```

Eventos emitidos: `agent_start`, `token`, `log`, `agent_end`, `agent_error`, `await_decision` (HITL), `done`, `done_error`, `cancelled`.

Cuando el Revisor lanza un HITL emite `await_decision` y **pausa**; el usuario
responde con:

```bash
curl -X POST http://localhost:8000/api/v1/agents/{article_id}/decision \
  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '{"decision": "add_source"}'   # o "continue"
```

### Flujos parciales soportados

```
# Solo redactar sin investigación previa:
redactor → revisor → formateador → publicador

# Solo revisar y reformatear un borrador existente:
revisor → formateador → publicador

# Publicar sin revisión (admin / redactor):
  → botón "Publicar borrador" en la UI (sin pipeline)
```

### Estado del artículo

```
DRAFT ──► IN_REVIEW ──► PUBLISHED
                    ──► REJECTED ──► DRAFT
DRAFT ──────────────────────────► PUBLISHED  (publicación directa admin/redactor)
```

| Estado | Descripción |
|---|---|
| `draft` | Borrador, editable por el autor. El pipeline puede ejecutarse en cualquier momento. |
| `in_review` | Enviado a revisión humana (submit). No editable hasta resolución. |
| `published` | Aprobado y publicado. Visible en Publicaciones. |
| `rejected` | Rechazado por el revisor humano. Vuelve a `draft` con comentario. |

### Estado compartido entre agentes (`AgentState`)

El orquestador (LangGraph `StateGraph`) pasa un estado tipado entre nodos. Cada
ejecución de agente se registra además en la tabla `agent_runs` para trazabilidad.

```python
class AgentState(TypedDict):
    article_id: UUID
    author_id: UUID
    title: str
    keywords: list[str]
    research_data: str        # Contexto sintetizado por el Investigador
    sources: list[dict]       # Fuentes reales (title, authors, year, url, doi)
    draft_text: str           # Borrador del Redactor
    feedback: list[str]       # Comentarios del Revisor (se acumulan)
    approval_score: float     # Puntuación del Revisor (0-100)
    formatted_text: str       # Texto del Formateador (citas + referencias)
    scientific_format: str    # apa | ieee | vancouver | chicago | nature
    published_url: str
    metadata: dict            # Metadatos de publicación (word_count, licencia…)
    flow_sequence: list[str]  # Nodos a ejecutar
    current_step_index: int
    loop_count: int           # Iteraciones del bucle Revisor → Redactor
    agent_settings: dict      # Overrides por agente (modelo, formato, rag_doc_ids…)
    context_description: str  # Enfoque del autor (Investigador + Redactor)
    article_outline: str      # Estructura/esquema impuesto al Redactor
```

## Asignar revisor a un artículo

El flujo de revisión humana complementa la revisión automática del agente Revisor:

1. El autor redacta el artículo y ejecuta el pipeline hasta que el texto le satisface.
2. El autor pulsa **Enviar a revisión** → el estado pasa a `in_review`.
3. El **admin** accede a **Artículos en revisión** y abre el artículo.
4. Desde el panel de administración, el admin puede:
   - **Aprobar** → el artículo pasa a `published` y aparece en Publicaciones.
   - **Rechazar** → el artículo vuelve a `draft` con un comentario de revisión visible para el autor.
5. El autor recibe una **notificación** en la plataforma con el resultado.

> Solo el rol `admin` puede aprobar o rechazar artículos. El agente Revisor realiza una revisión automática de calidad del borrador, pero la decisión editorial final siempre recae en un administrador humano.

## Roles y usuarios

| Rol | Permisos clave |
|---|---|
| **admin** | Gestión completa: usuarios, proyectos, agentes, aprobar/rechazar/publicar artículos directamente |
| **redactor** | Crear y editar artículos, ejecutar pipelines, **publicar borradores directamente** sin pasar por revisión |
| **lector** | Solo lectura del proyecto asignado |
| **publico** | Acceso únicamente al endpoint público de Publicaciones (sin autenticación) |

Al arrancar en modo desarrollo, se crean automáticamente los siguientes usuarios por defecto:

> **Requieren flag explícito** (SPEC-015/T1.6). El arranque solo los siembra con
> `DEBUG=true` **y** `ENABLE_DEV_SEED=true`; `dev-local.cmd` ya los pone. Con
> `DEBUG=false` el flag se fuerza a `False` aunque `config.yaml` lo active, así que
> un despliegue de producción nunca crea estas cuentas.
>
> Se **crean si faltan** y no se reescriben: si cambias la contraseña del admin,
> sobrevive al reinicio.

**Admin**:
- Email: `admin@admin`
- Contraseña: `admin123`

**Redactor de Pruebas**:
- Email: `redactor@example.com`
- Contraseña: `redactor123`

**Revisor Académico**:
- Email: `revisor@example.com`
- Contraseña: `revisor123`

> **Publicación directa**: los roles `admin` y `redactor` ven el botón **Publicar borrador** en el panel lateral del artículo. Este botón publica el artículo inmediatamente sin enviarlo a revisión humana.

## Customizar y crear agentes

Cada agente es un **perfil** almacenado en la base de datos. Los campos configurables son:

| Campo | Tipo | Descripción |
|---|---|---|
| `name` / `slug` | string | Identificador único en el proyecto (ej: `mi-revisor`) |
| `models` | mapa | **Modelo por proveedor** (ej: `{anthropic: claude-sonnet-5, ollama: llama3.2:3b}`). Es lo que hace que el agente funcione al cambiar de proveedor |
| `model` | string | Modelo único, **heredado**. Solo se usa si su *namespace* coincide con el proveedor activo |
| `temperature` | float | Creatividad de las respuestas. Se recorta al rango del proveedor activo: **Anthropic acepta 0-1** y rechaza más; OpenAI y Ollama llegan a 2 |
| `prompt_template` | texto | Instrucciones del sistema para el agente |
| `rag_enabled` | bool | Activa la búsqueda en la base documental |
| `rag_collection` | string | Colección Qdrant sobre la que busca |
| `rag_chunk_size` | int 100-4000 | Tamaño de fragmento al indexar documentos |
| `rag_chunk_overlap` | int 0-499 | Solapamiento entre fragmentos |
| `output_language` | string | Idioma de salida (ej: `spanish`, `english`) |
| `scientific_format` | enum | `apa` · `ieee` · `vancouver` · `none` |
| `target_word_count` | int | Extensión objetivo en palabras |

### Elegir el modelo: `models` frente a `model`

El modelo de un agente **depende del proveedor activo** (`LLM_PROVIDER`), así que un
valor único no vale para todos. La resolución sigue esta cascada
([SPEC-023](../specs/SPEC-023-claude-default-engine.md) AC3):

1. el `model` que se pase en los ajustes de esa ejecución;
2. `models[<proveedor>]` del `.agent.md`;
3. el `model` heredado, **solo si su namespace coincide** con el proveedor;
4. el modelo por defecto del proveedor.

Por eso un agente propio conviene que declare `models:` con al menos el proveedor
por defecto (`anthropic`):

```yaml
---
name: mi-agente
models:
  anthropic: claude-sonnet-5
  ollama: llama3.2:3b
temperature: 0.7
---
```

Sin el bloque `models:`, un agente cuyo `model:` sea un id de Ollama cae al modelo
por defecto del proveedor activo — lo correcto, pero no necesariamente el modelo que
quieres para ese agente. Lo que **no** ocurre es que se mande un id de Ollama a la
API de Claude: el paso 3 comprueba el namespace.

### La temperatura se resuelve como el modelo

Misma cascada, y por el mismo motivo: es un ajuste por agente que puede venir de
tres sitios.

1. la `temperature` de los ajustes de esa ejecución (donde el backend funde también
   la del perfil en base de datos, que es la que edita la interfaz);
2. la `temperature` del `.agent.md`;
3. nada — y entonces manda el default del proveedor.

Los valores por defecto están escalonados a propósito: el formateador en `0.1` y el
revisor en `0.2` porque tienen que ser consistentes, el redactor en `0.7` porque
tiene que escribir.

### Crear un agente nuevo desde la UI

1. Ve a **Agentes** dentro de tu proyecto.
2. Haz clic en **Nuevo agente**.
3. Rellena nombre (slug), descripción y elige el modelo LLM.
4. Guarda. El agente aparece disponible en el diseñador de flujos.

### Crear un agente desde la API

```bash
curl -X POST http://localhost:8000/api/v1/agents/claude-defs \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "project_id": "<uuid-del-proyecto>",
    "name": "mi-agente",
    "description": "Agente especializado en resúmenes ejecutivos",
    "model": "llama3.2:1b",
    "temperature": 0.5,
    "rag_enabled": true,
    "rag_collection": "rag_docs",
    "prompt_template": "Eres un experto en síntesis científica. Responde siempre en español.",
    "output_language": "spanish",
    "target_word_count": 800
  }'
```

### Editar un agente existente

```bash
curl -X PUT http://localhost:8000/api/v1/agents/claude-defs/<agent-uuid> \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "content": "{\"temperature\": 0.3, \"target_word_count\": 1200}"
  }'
```

> Los agentes integrados del sistema (investigador, redactor, revisor, etc.) no pueden borrarse, pero sí modificarse.
