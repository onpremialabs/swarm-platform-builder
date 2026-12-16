# Base documental RAG

La plataforma incluye una **biblioteca documental** por proyecto. Los agentes con `rag_enabled = true` buscan automáticamente en esta biblioteca cuando ejecutan: en su propio *bucket* y en la biblioteca compartida del proyecto (`__library__`).

### Subir documentos

Formatos admitidos: `.txt`, `.md`, `.pdf` (máx. 10 MB por archivo).

Desde la UI:
1. Accede a **Documentos** en el menú del proyecto (o sube una fuente desde el modal de ejecución del Flow Designer).
2. Arrastra o selecciona el archivo y haz clic en **Subir**.
3. El documento se divide en fragmentos (chunks), se vectoriza con el proveedor de embeddings (`EMBED_PROVIDER`) y se indexa en Qdrant.

Desde la API (el proyecto viaja en la cabecera `X-Project-Id`):

```bash
curl -X POST http://localhost:8000/api/v1/agents/rag/library/upload \
  -H "Authorization: Bearer <token>" \
  -H "X-Project-Id: <uuid-del-proyecto>" \
  -F "file=@mi-paper.pdf"
```

Si la dimensión de los vectores no coincide con la de la colección (por ejemplo, tras
cambiar de modelo de embeddings), la indexación **se corta con 409** en vez de guardar
vectores inservibles.

### Estructura interna

```
Qdrant
└── colección: p_<project_id>__<bucket>   # se deriva, nunca se recibe
    ├── punto UUID (chunk 1)
    │   ├── vector: [N floats]            # N = dimensión del modelo de embeddings activo
    │   └── payload: { doc_id, filename, agent_name, text, doc_title, doc_authors }
    ├── punto UUID (chunk 2)
    └── ...
```

El nombre de la colección lo compone **solo** `platform/project_context.py` a partir
del proyecto y del *bucket* del perfil (`rag_collection`). Así la biblioteca se
comparte dentro del proyecto y un perfil no puede apuntar al espacio de otro. Para
bases anteriores al aislamiento: `python scripts/migrate_rag_namespaces.py --apply`.

**Reindexado de la biblioteca (SPEC-034 AC17 / T22.16).** Los fragmentos indexados antes de que se etiquetara `section` siguen recuperando listas de referencias como evidencia. `python scripts/reindex_library.py` (simulacro, no escribe) y `--apply` les ponen la `section` sin crear, borrar ni re-embeber puntos: no cambia `doc_id`, DOI ni curacion, y no reescribe los mapas de citas de ejecuciones guardadas. Es idempotente y respeta el proyecto (`--project <uuid>` para uno solo). Si el troceado antiguo perdio el encabezado, solo se marca como bibliografia una cola final de 3 o mas fragmentos seguidos con aspecto de referencias; ante duda queda `other`.

## Parámetros de indexación

| Parámetro | Default | Descripción |
|---|---|---|
| `collection` | `rag_docs` | Colección Qdrant destino |
| `chunk_size` | `500` | Caracteres por fragmento |
| `chunk_overlap` | `50` | Solapamiento entre fragmentos |
