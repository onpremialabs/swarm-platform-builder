# Instalación local

## Requisitos previos

- Python 3.12+
- Node.js 20+
- [Qdrant](https://qdrant.tech/) binario o Docker
- Un proveedor de modelos: una **clave de Anthropic** (motor por defecto) o
  [Ollama](https://ollama.com/) en local
- Para el flujo de desarrollo: [GitHub CLI](https://cli.github.com/) autenticado y
  [Claude Code](https://claude.com/claude-code)

## 1. Clonar y preparar el backend

```bash
cd backend
python -m venv .venv

# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install --require-hashes -r requirements.txt
```

> Las dependencias van con lock y hashes: los rangos se editan en `requirements.in`
> y `requirements.txt` se recompila con `pip-compile` (ver `CLAUDE.md`). No edites
> `requirements.txt` a mano.

## 2. Configurar variables de entorno

Copia el archivo de ejemplo y edítalo:

```bash
cp .env.example .env.local
```

Variables mínimas para desarrollo (rutas relativas a `backend/`, que es desde donde
arranca el servidor):

```env
DATABASE_URL=sqlite+aiosqlite:///./data/dev.db
SECRET_KEY=<genera con: python -c "import secrets; print(secrets.token_hex(32))">
DEBUG=true
ENABLE_DEV_SEED=true            # crea admin@admin y los usuarios de prueba
ENABLE_DEV_ROLE_PROMOTION=true

QDRANT_URL=http://localhost:6333
```

Elige **un** proveedor de generación:

```env
# Anthropic — el motor por defecto del repositorio
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...     # nunca en config.yaml: ese fichero está versionado

# Ollama — en local, sin coste
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2:3b         # modelo de respaldo para agentes sin modelo propio

# OpenAI o compatible
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o-mini
# OPENAI_BASE_URL=               # vacío para OpenAI; rellenar para Azure / Groq / vLLM
```

Los **embeddings** del RAG van aparte, porque Anthropic no ofrece API de embeddings:
`EMBED_PROVIDER` (`ollama` u `openai`; vacío = Ollama salvo que generes con OpenAI) y
`OLLAMA_EMBED_MODEL=nomic-embed-text`. La dimensión del índice se deriva del modelo
activo; `RAG_VECTOR_SIZE` solo manda para modelos que la plataforma no conoce.

> Sin `ANTHROPIC_API_KEY` y con el proveedor por defecto, el pipeline falla en el
> primer agente que llama al modelo («ANTHROPIC_API_KEY no está configurada»). Para
> trabajar en local, `dev-local.cmd` ya fija `LLM_PROVIDER=ollama`.

## 3. Descargar modelos Ollama (si usas Ollama)

Estos son los modelos de Ollama que declaran los perfiles de los proyectos
(`backend/projects/*/agents/*.agent.md`):

```bash
ollama pull nomic-embed-text   # embeddings (obligatorio para RAG)
ollama pull gemma2:2b          # investigador
ollama pull llama3.2:3b        # redactor · formateador
ollama pull llama3.2:1b        # revisor
ollama pull qwen2.5:7b-instruct  # juez de citas (compuerta de publicación)
```

El modelo del agente **gana sobre `OLLAMA_MODEL`**. Antes de ejecutar el pipeline se
comprueba que los modelos resueltos estén descargados: si falta el de algún agente, no
se lanza y se dice cuál (no se sustituye por otro). Si solo falta el del juez, el
pipeline se ejecuta con un aviso y las citas quedan sin verificar
(`judge_unavailable`). El juez debe usar un modelo distinto del Redactor; se cambia en
`backend/projects/publicaciones/agents/citation_judge.agent.md`.

> El modelo de cada agente se puede cambiar en **Agentes** o en el nodo del Flow
> Designer; el del nodo manda sobre el perfil. **Modelos que razonan** (`qwen3.5`,
> `olmo-3`): la plataforma les pide `think: false`, porque con el `num_ctx` fijo del
> pipeline gastaban el contexto pensando y devolvían respuestas vacías. `qwen3.5`
> lo respeta; `olmo-3` no, y puede fallar con un error que lo explica.

## 4. Arrancar Qdrant

```bash
# Desde la raíz del proyecto (./storage se crea automáticamente aquí)
.\qdrant\qdrant.exe            # Windows
./qdrant/qdrant                # Linux / macOS
```

## 5. Arrancar el backend

```bash
cd backend
# Con las variables del .env.local exportadas manualmente, o usando dev-local.cmd
uvicorn app.main:app --reload --port 8000
```

## 6. Arrancar el frontend

```bash
cd frontend
npm install
npm run dev
```

## Arranque unificado (Windows)

Desde la raíz del proyecto, el script `dev-local.cmd` levanta Qdrant, el backend y el frontend en ventanas separadas (en Linux o macOS, `dev-local.sh`):

```bat
dev-local.cmd
```

`dev-local.sh` levanta Qdrant con Docker y **no** fija `ENABLE_DEV_SEED` ni
`LLM_PROVIDER`: expórtalos antes si los necesitas.

`dev-local.cmd` además fija para el backend `DATABASE_URL` (SQLite en `backend/data/dev.db`),
`DEBUG`, `ENABLE_DEV_SEED` y, **si no los tienes ya definidos**,
`LLM_PROVIDER=ollama` y `OLLAMA_MODEL`. Para usar Claude en local, define
`LLM_PROVIDER=anthropic` y `ANTHROPIC_API_KEY` en tu entorno antes de lanzarlo.

Con la siembra de desarrollo activa, entra con `admin@admin` / `admin123`.

## Documentación (VitePress)

La web de `docs/` **no** la levanta `dev-local`: necesita sus propias dependencias y
se arranca a mano cuando hace falta.

```bash
cd docs
npm install     # solo la primera vez
npm run dev     # http://localhost:5174
```

## Puertos por defecto

| Servicio | URL |
|---|---|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 (en Docker Compose, http://localhost:8080) |
| Swagger UI | http://localhost:8000/docs |
| Qdrant Dashboard | http://localhost:6333/dashboard |
| Ollama | http://localhost:11434 |

## Arranque con Docker Compose

```bash
docker compose up --build
```

Levanta Postgres, Qdrant, Ollama, Redis, backend y frontend.

## Esquema de base de datos

El arranque aplica las migraciones de Alembic (`upgrade head`). Para trabajar el
esquema a mano, desde `backend/`:

```bash
alembic current                            # revisión aplicada
alembic revision --autogenerate -m "..."   # nueva migración desde los modelos
alembic upgrade head
```

**Nunca cambies el esquema con SQL a mano**, y revisa siempre lo que genera
`--autogenerate`: hay un ciclo de claves foráneas `users` ↔ `projects` que no sabe
ordenar.

## Actualizar una instalación Docker anterior al cambio de nombre

El proyecto de Compose, sus volúmenes y la base PostgreSQL cambiaron de nombre. Arrancar sin
migrar crea un stack **vacío** (los datos antiguos siguen en los volúmenes anteriores). Con el
stack antiguo detenido (`docker compose -p <proyecto-antiguo> down`, sin `-v`), ejecuta una vez,
antes del primer `docker compose up`:

```bash
bash scripts/migrate_docker_names.sh            # muestra lo que haría
bash scripts/migrate_docker_names.sh --apply    # copia volúmenes y renombra la base
```
