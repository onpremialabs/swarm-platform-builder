# Stack tecnológico

| Capa | Tecnología |
|---|---|
| Backend API | Python 3.12 · FastAPI · Uvicorn |
| Orquestación de agentes | LangGraph (`StateGraph`) construido desde un `GraphSpec` declarado en `template.yaml` |
| Base de datos | SQLite (dev) · PostgreSQL (prod) · SQLAlchemy async · migraciones con Alembic |
| Vector DB / RAG | Qdrant · una colección por proyecto (`p_<proyecto>__<bucket>`) |
| LLM por defecto | **Anthropic (Claude)** — [SPEC-023](../specs/SPEC-023-claude-default-engine.md) / [ADR-0009](../adr/0009-claude-default-agentic-engine.md) |
| LLM local | Ollama (`llama3.2`, `gemma2`, `qwen3.5`, …) |
| LLM compatible | OpenAI API / Azure / Groq / vLLM / LM Studio |
| Embeddings | Proveedor independiente del de generación (`EMBED_PROVIDER`): Ollama `nomic-embed-text` u OpenAI |
| Frontend | React 18 · Vite · Zustand · React Flow (`@xyflow/react`) |
| Auth | JWT HS256 · bcrypt · rate limit y bloqueo de login |
| Tiempo real | Server-Sent Events con ticket de un solo uso · bus en memoria o Redis (`REDIS_ENABLED`) |
| Observabilidad | Traza por paso en `agent_run_steps` · Prometheus (`/metrics`) · OpenTelemetry opcional |
| Evaluación | Harness EDD propio (`backend/evals/`) con gate de regresión en CI |

