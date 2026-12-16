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
