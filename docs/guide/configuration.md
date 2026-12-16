# Configuración

La plataforma carga la configuración con la siguiente prioridad (de mayor a menor):

1. **Variables de entorno**
2. **`config.yaml`** (en la raíz o en `backend/`)
3. **Defaults** en `backend/app/core/config.py`

### Variables principales

Los defaults de la tabla son los del código (`config.py`); `config.yaml` puede
cambiarlos (por ejemplo, fija la base SQLite de desarrollo y `mistral:7b` como modelo
de Ollama por defecto).

| Variable | Default | Descripción |
|---|---|---|
| `SECRET_KEY` | — | **Obligatorio en producción.** Clave para firmar JWT. Generar con `secrets.token_hex(32)` |
| `DATABASE_URL` | `postgresql+asyncpg://postgres:password@localhost:5432/agent_factory` | URL de base de datos. En local: `sqlite+aiosqlite:///./data/dev.db` |
| `DEBUG` | `false` | Modo debug |
| `ALLOWED_ORIGINS` | `localhost` y `127.0.0.1` en `:5173` y `:5174` | Orígenes CORS permitidos (coma-separados) |
| `LLM_PROVIDER` | `anthropic` | Proveedor de generación: `anthropic`, `ollama` u `openai` |
| `ANTHROPIC_API_KEY` | — | Clave de Anthropic. Solo por entorno: nunca en `config.yaml` |
| `ANTHROPIC_MODEL` | `claude-opus-5` | Modelo de Claude por defecto |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | URL de Ollama |
| `OLLAMA_MODEL` | `llama3.2:1b` | Modelo de Ollama por defecto |
| `OPENAI_API_KEY` | — | API key de OpenAI (si `LLM_PROVIDER=openai`) |
| `OPENAI_MODEL` | `gpt-4o-mini` | Modelo OpenAI por defecto |
| `OPENAI_BASE_URL` | — | Override para Azure / Groq / vLLM |
| `LLM_MAX_RETRIES` | `3` | Reintentos ante errores transitorios del proveedor (0 los desactiva) |
| `EMBED_PROVIDER` | vacío | Proveedor de embeddings: `ollama` u `openai`. Vacío = OpenAI si generas con OpenAI, Ollama en otro caso |
| `OLLAMA_EMBED_MODEL` | `nomic-embed-text` | Modelo de embeddings de Ollama |
| `QDRANT_URL` | `http://localhost:6333` | URL de Qdrant |
| `QDRANT_COLLECTION` | `rag_docs` | *Bucket* RAG por defecto; la colección real se deriva por proyecto |
| `RAG_VECTOR_SIZE` | `768` | Dimensión solo para modelos de embeddings que la plataforma no conoce |
| `AGENT_ENGINE` | `adapters` | `capabilities` inyecta a cada agente sus capacidades; `adapters` usa sus imports. Dan el mismo resultado |
| `REDIS_ENABLED` | `false` | Bus de eventos en Redis, necesario con varios workers |
| `OTEL_ENABLED` | `false` | Exporta spans de OpenTelemetry (`OTEL_EXPORTER_OTLP_ENDPOINT`) |
| `RETENTION_*` | 30–365 días | Ventanas de retención por tabla. Ver [data-retention.md](../governance/data-retention.md) |
| `ENABLE_DEV_ROLE_PROMOTION` | `false` | Permite auto-promoción de rol (solo dev) |
| `ENABLE_DEV_SEED` | `false` | Siembra usuarios de demo y contenido de ejemplo. Forzado a `false` si `DEBUG=false` |
| `DEV_ADMIN_PASSWORD` | `admin123` | Contraseña del admin sembrado (solo con `ENABLE_DEV_SEED`) |
