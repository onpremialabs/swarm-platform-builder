# Endpoints

Documentación interactiva completa en **http://localhost:8000/docs**

Las rutas que leen o escriben datos de un proyecto (agentes, documentos, ejecuciones)
esperan la cabecera **`X-Project-Id`**; el frontend la añade sola.

## Autenticación
| Método | Ruta | Descripción |
|---|---|---|
| `POST` | `/api/v1/auth/register` | Registro de usuario |
| `POST` | `/api/v1/auth/login` | Login · devuelve JWT (con rate limit y bloqueo tras intentos fallidos) |
| `GET` | `/api/v1/auth/me` | Usuario autenticado actual |
| `GET` | `/api/v1/auth/users` | Listar usuarios (admin) |
| `PUT` | `/api/v1/auth/users/{id}/role` | Cambiar rol de usuario (admin) |
| `PUT` | `/api/v1/auth/users/{id}/project` | Asignar proyecto a usuario (admin) |
| `POST` | `/api/v1/auth/dev/promote-reviewer` | Autopromoción de rol (solo con `ENABLE_DEV_ROLE_PROMOTION`) |

## Proyectos
| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/v1/projects` | Listar proyectos visibles al usuario |
| `POST` | `/api/v1/projects` | Crear proyecto |
| `GET` | `/api/v1/projects/{id}` | Detalle de proyecto |
| `DELETE` | `/api/v1/projects/{id}` | Eliminar proyecto (admin) |
| `GET` | `/api/v1/projects/access/{user_id}` | Proyectos a los que tiene acceso un usuario |
| `POST` / `DELETE` | `/api/v1/projects/access/{user_id}/{project_id}` | Conceder o retirar acceso a un proyecto |

## Artículos
| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/v1/articles` | Listar artículos |
| `POST` | `/api/v1/articles` | Crear borrador |
| `GET` | `/api/v1/articles/{id}` | Obtener artículo |
| `PUT` | `/api/v1/articles/{id}` | Actualizar artículo |
| `POST` | `/api/v1/articles/{id}/submit` | Enviar a revisión |
| `POST` | `/api/v1/articles/{id}/approve` | Aprobar (admin) |
| `POST` | `/api/v1/articles/{id}/reject` | Rechazar (admin) |
| `POST` | `/api/v1/articles/{id}/publish` | **Publicar directamente** (admin / redactor) |
| `GET` | `/api/v1/articles/brief/catalog` | Catálogo de la ficha del proyecto activo: tipos de estudio y sus guías de reporte aplicables; `enabled: false` si el proyecto no declara `reporting_guides` |
| `GET` | `/api/v1/articles/{id}/brief` | Ficha del estudio (`{"brief": null}` si no hay) |
| `PUT` | `/api/v1/articles/{id}/brief` | Guarda (sustituye) la ficha: `question`, `study_type`, `reporting_guide` obligatorios; `hypothesis`, `target_venue` opcionales. Autor o admin; 409 si está publicado. Los ítems de la guía (`guide_items`) los calcula el servidor |
| `GET` | `/api/v1/articles/{id}/results` | Log de resultados: `items` (`item_key` `T1…`/`M1…`, `kind`, `label`, `content`, `content_sha256`, origen), `counts` y `limits` |
| `POST` | `/api/v1/articles/{id}/results` | Sube el log (CSV, JSON o Markdown con tablas; multipart `file`). Sustituye al anterior. Autor o admin; 409 si está publicado |
| `DELETE` | `/api/v1/articles/{id}/results` | Quita el log de resultados |

Todas llevan `X-Project-Id` (un artículo de otro proyecto responde 404). `GET /articles/{id}` incluye `study_brief`.

**Ficha (SPEC-033)**: errores 422 con `detail: {code, message}`: `brief_question_required`,
`brief_study_type_required`, `brief_reporting_guide_required`, `brief_study_type_unknown`,
`brief_guide_unknown`, `brief_guide_not_applicable`, `brief_*_too_long`, `brief_unsupported` (proyecto sin
catálogo). **`POST /agents/{id}/run` responde 422 `brief_required`** si el proyecto declara
`reporting_guides` y el artículo no tiene ficha (una reanudación `resume=true` no la exige; Publicaciones, que
no declara guías, tampoco). La ficha y el tipo de paper (`paper_type`, SPEC-046) son independientes: la ficha
dice *qué estudio es* (tipo de estudio y guía) y el tipo de paper *qué se redacta*; el lanzamiento valida
primero el tipo (`paper_run.resolve`) y después la ficha.

**Log de resultados**: `T1, T2…` para tablas y `M1, M2…` para métricas, en orden de aparición; el mismo fichero
da los mismos identificadores y huellas (SHA-256 del contenido canónico). Formatos: CSV (una tabla), JSON
(`{"tables":[{name,columns,rows}],"metrics":[{name,value,unit}]}`, objeto plano de escalares = métricas, lista
de objetos = tabla) y Markdown (tablas con tuberías y viñetas `- nombre: valor [unidad]`). Límites: 2 MB, 50
tablas, 200 métricas, 5 000 celdas por tabla, 50 000 en total, 500 caracteres por celda. Errores:
`results_format_unsupported` (415), `results_too_large` (413), `results_unreadable` (400/422), `results_empty`,
`results_too_many_items`, `results_too_many_cells`, `results_table_too_large`, `results_cell_too_long` (422).

## Agentes
| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/v1/agents/definitions` | Agentes integrados del sistema |
| `GET` | `/api/v1/agents/claude-defs?project_id=` | Perfiles de agentes del proyecto |
| `POST` | `/api/v1/agents/claude-defs` | Crear agente personalizado |
| `PUT` | `/api/v1/agents/claude-defs/{id}` | Editar agente |
| `DELETE` | `/api/v1/agents/claude-defs/{id}` | Eliminar agente (no integrados) |
| `GET` | `/api/v1/agents/models` | Modelos LLM disponibles en Ollama |
| `GET` | `/api/v1/agents/tools` | Catálogo de herramientas de los agentes |
| `POST` | `/api/v1/agents/{article_id}/run` | Lanzar pipeline |
| `DELETE` | `/api/v1/agents/{article_id}/run` | **Cancelar pipeline en ejecución** |
| `POST` | `/api/v1/agents/{article_id}/decision` | Responder a una pausa humana (HITL) |
| `GET` | `/api/v1/agents/{article_id}/runs` | Historial de ejecuciones |
| `GET` | `/api/v1/agents/{article_id}/explain` | Traza por paso: modelo, fuentes, tokens, latencia y decisión del revisor |
| `POST` | `/api/v1/agents/{article_id}/stream-ticket` | Ticket de un solo uso para abrir el SSE |
| `GET` | `/api/v1/agents/{article_id}/stream?ticket=` | Stream SSE en tiempo real |

## RAG / Biblioteca
| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/v1/agents/rag/collections` | Documentos RAG del proyecto activo en el almacén local |
| `GET` | `/api/v1/agents/rag/library` | Listar documentos indexados |
| `POST` | `/api/v1/agents/rag/library/upload` | Subir documento a la biblioteca del proyecto |
| `POST` | `/api/v1/agents/rag/backfill-metadata` | Completar título y autores de documentos ya indexados |
| `DELETE` | `/api/v1/agents/rag/library/{collection}/{doc_id}` | Eliminar documento |
| `POST` | `/api/v1/agents/{agent}/rag/upload` | Subir documento al bucket de un agente |
| `GET` / `DELETE` | `/api/v1/agents/{agent}/rag/documents[/{doc_id}]` | Listar o borrar documentos de un agente |

## Flujos
| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/v1/flows` | Listar flujos guardados |
| `POST` | `/api/v1/flows` | Guardar nuevo flujo |
| `PUT` | `/api/v1/flows/{id}` | Actualizar flujo |
| `DELETE` | `/api/v1/flows/{id}` | Eliminar flujo |

## Publicaciones (acceso público)
| Método | Ruta | Descripción | Auth |
|---|---|---|---|
| `GET` | `/api/v1/publications` | Artículos publicados para el slideshow | No |

## Operación y administración
| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/health` · `/health/ready` | Vida y preparación (base de datos, Qdrant, proveedor) |
| `GET` | `/metrics` | Métricas Prometheus. Sin autenticación ni proyecto: es para el recolector, no para vistas de producto |
| `GET` / `PUT` | `/api/v1/config` | Leer `config.yaml` (usuario autenticado) y editarlo (admin) |
| `GET` | `/api/v1/config/llm-status` | Proveedor activo y si cada uno está configurado, sin exponer claves |
| `GET` | `/api/v1/audit` | Registro de acciones sensibles (admin) |
| `GET` | `/api/v1/notifications` · `POST /{id}/read` | Notificaciones del usuario |
| `POST` | `/api/v1/checkpoints` · `GET /latest` | Autoguardado de los flujos del Flow Designer |

## AI / LLM

| Método | Ruta | Auth | Descripción |
|---|---|:---:|---|
| `GET` | `/api/v1/ai/models` | ✓ | Listar modelos disponibles |
| `POST` | `/api/v1/ai/assist` | ✓ | Asistencia IA sobre texto |
| `POST` | `/api/v1/ai/format` | ✓ | Formatear texto científico |
