# Onprem Agent Factory — v0.2.0

Plataforma para construir y orquestar agentes IA, sobre **FastAPI**, **LangGraph**, **Qdrant** y **React**.
Cada proyecto tiene sus propios agentes, su biblioteca documental (RAG) y su flujo de trabajo, que se
diseña visualmente.

El proyecto de sistema es **Paper científico**: cinco agentes (investigador → redactor → revisor →
formateador → publicador) escriben un manuscrito a partir de tus fuentes. Una persona lo aprueba y se
lee en la página pública de **Publicaciones**.

¿Quieres generar un paper? Sigue la [guía de usuario](docs/guide/paper-cientifico.md), de las fuentes al PDF.

## Arranque rápido

Necesitas Python 3.12, Node.js 20+, [Qdrant](https://qdrant.tech/) y un proveedor de modelos (clave de
Anthropic u [Ollama](https://ollama.com/)). El script de arranque instala las dependencias y levanta
Qdrant, backend y frontend.

```bash
# Windows (con qdrant.exe en ./qdrant/)
dev-local.cmd

# Linux / macOS (Qdrant con Docker; el flag crea las cuentas de prueba)
ENABLE_DEV_SEED=true ./dev-local.sh
```

Abre http://localhost:5173 y entra con `admin@admin` / `admin123`. Esas cuentas solo existen con
`DEBUG=true` y `ENABLE_DEV_SEED=true`.

`dev-local.cmd` usa Ollama salvo que definas `LLM_PROVIDER=anthropic` y `ANTHROPIC_API_KEY`; en Linux y
macOS el proveedor por defecto es Anthropic. Con Ollama, descarga antes los modelos:

```bash
ollama pull nomic-embed-text      # embeddings (obligatorio para RAG)
ollama pull gemma2:2b             # investigador
ollama pull llama3.2:3b           # redactor · formateador
ollama pull llama3.2:1b           # revisor
ollama pull qwen2.5:7b-instruct   # juez de citas
```

Con Docker: `docker compose up --build` (la API queda en `:8080`). Si tu instalación es anterior al
cambio de nombre, [migra los volúmenes antes](docs/guide/installation.md#actualizar-una-instalación-docker-anterior-al-cambio-de-nombre).

## Tests

```bash
# Desde backend/
DEBUG=true SECRET_KEY=ci-secret-not-for-prod python -m pytest -q

# Desde frontend/: las dos builds
npm run build
npm run build:public
```

## Documentación

| Quiero… | Dónde |
|---|---|
| Instalar paso a paso | [Instalación](docs/guide/installation.md) |
| Configurar proveedores y variables | [Configuración](docs/guide/configuration.md) |
| Entender el pipeline, los roles y los agentes | [El pipeline a fondo](docs/guide/pipeline.md) |
| Subir fuentes | [Base documental RAG](docs/guide/rag.md) |
| Usar la API | [Endpoints](docs/api/endpoints.md) · Swagger en `/docs` del backend |
| Desarrollar en este repo | [Desarrollo del repositorio](docs/guide/development.md) · [CONTRIBUTING](CONTRIBUTING.md) |
| Ver la arquitectura en una página | [CLAUDE.md](CLAUDE.md) |
| Incorporarme al proyecto | [Guía interactiva](docs/public/onboarding/agent-factory-por-dentro.html) |

El desarrollo sigue **Spec-Driven Development**: [especificaciones](docs/specs/),
[decisiones de arquitectura](docs/adr/) y [gobernanza](docs/governance/GOVERNANCE.md). Toda entrega va por
PR contra `develop`. La política de seguridad está en [SECURITY.md](SECURITY.md).

## Licencia

Consulta [LICENSE](LICENSE).
