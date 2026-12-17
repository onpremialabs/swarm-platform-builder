"""Agents router: run and monitor agent orchestrations, manage agent prompts."""
import asyncio
import json
import logging
import re
import uuid
import yaml
from uuid import UUID
from pathlib import Path
from typing import Dict, Any, Optional

# Slugs that are always protected and cannot be deleted
_PROTECTED_SLUGS: frozenset[str] = frozenset({
    'investigador', 'redactor', 'revisor', 'formateador', 'publicador', 'orquestador',
    'arquitecto', 'backend-dev', 'frontend-dev', 'qa-tester', 'devops', 'code-reviewer',
    'estratega', 'copywriter', 'social-media', 'seo-specialist', 'analista',
    'clasificador', 'agente-soporte', 'escalador', 'resolutor', 'qa-calidad',
    'art-director', 'ui-designer', 'ux-researcher', 'revisor-visual', 'motion-designer',
})

import httpx

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Request, UploadFile, File, Form, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ArticleModel, ArticleStatus, AgentRunModel, AgentRunRequest,
    AgentRunListResponse, AgentRunDetailResponse,
    AgentProfileModel, AgentProfileResponse,
    AgentRunStepModel, AgentRunStepResponse, ArticleExplainResponse, SearchLogModel,
)
from app.core.database import get_session
from app.platform.bus import get_bus
from app.platform.audit import AuditAction, record_audit
from app.routers.auth import get_current_user, require_redactor
from app.core.config import settings
from app.modules.agents.adapters.generic import review_settings
from app.modules.agents.domain import pipeline_templates
from app.platform.generator import get_catalog
from app.platform.projects import generated
from app.platform.projects.resolution import slug_for_project
from app.platform import paper_run, proposal_tables, study_brief
from app.platform.flow_validation import blocking, relax_dependencies, validate_sequence
from app.core.stream_auth import issue_ticket, consume_ticket
from app.modules.agents.application.use_cases import (
    Orchestrator, active_tasks, publish_event,
    submit_user_decision,
)
from app.platform.capabilities.rag import (
    extract_text, chunk_text_sections, ensure_collection, upsert_chunks,
    list_documents, delete_document, get_rag_backend, backfill_doc_metadata,
    EmbeddingDimensionMismatch, embed_vector_size,
)
from app.modules.agents.adapters.doc_metadata import extract_doc_metadata
from app.platform.project_access import (
    get_optional_project_context, get_project_context, load_project_context,
    usuario_actual,
)
from app.platform.project_context import ProjectContext, bucket_of
from app.platform.projects.profiles import agents_dir as project_agents_dir
from app.platform import explainability, model_preflight
from app.platform import library, library_discovery, library_fulltext, library_import, library_upload
from app.platform.generator.minimums import literature_allowed
from app.core.rate_limit import literature_search_limiter
from app.platform.capabilities.literature.models import LiteratureQueryError, UnknownSourceError
from app.models.library_document import CurationStatus
from app.platform.library import SEARCH_RECORD_FIELDS, SEARCH_RECORD_VERSION, search_record

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])

logger = logging.getLogger(__name__)


def get_claude_agents_dir() -> Path:
    """Directorio de perfiles del proyecto empaquetado (T8.4).

    Antes probaba `app/agents` y `../app/agents` según el directorio de trabajo.
    """
    return project_agents_dir()


def get_agent_profile_id(filepath: Path) -> str:
    filename = filepath.name
    if filename.endswith(".agent.md"):
        return filename[:-len(".agent.md")]
    return filepath.stem


def read_agent_profile(filepath: Path) -> dict[str, Any]:
    profile_id = get_agent_profile_id(filepath)
    with open(filepath, "r", encoding="utf-8") as file:
        raw = file.read()

    frontmatter: dict[str, Any] = {}
    content = raw
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) >= 3:
            try:
                frontmatter = yaml.safe_load(parts[1]) or {}
            except Exception:
                frontmatter = {}
            content = parts[2]

    return {
        "id": profile_id,
        "name": profile_id.replace("-", " ").title(),
        "frontmatter": frontmatter,
        "content": content.lstrip(),
    }


def resolve_agent_rag_settings(
    agent_name: str,
    settings: Any,
    overrides: dict[str, Any] | None = None,
    project: ProjectContext | None = None,
) -> dict[str, Any]:
    """Ajustes RAG de un agente, con la colección **resuelta dentro del proyecto**.

    `rag_collection` es un campo que escribe la persona usuaria en el editor de
    agentes. Antes se usaba tal cual como nombre de colección de Qdrant, así que
    bastaba con teclear la del proyecto vecino para leer sus documentos. Ahora es
    un *bucket* y el proyecto compone el nombre real (SPEC-013 / T8.5 / AC6).
    """
    collection = settings.QDRANT_COLLECTION
    chunk_size = 500
    chunk_overlap = 50

    agents_dir = get_claude_agents_dir()
    profile_path = agents_dir / f"{agent_name}.agent.md"
    if profile_path.exists():
        profile = read_agent_profile(profile_path)
        frontmatter = profile["frontmatter"]
        collection = frontmatter.get("rag_collection", collection)
        chunk_size = int(frontmatter.get("rag_chunk_size", chunk_size) or chunk_size)
        chunk_overlap = int(frontmatter.get("rag_chunk_overlap", chunk_overlap) or chunk_overlap)

    if overrides:
        if overrides.get("rag_collection"):
            collection = str(overrides["rag_collection"]).strip()
        if overrides.get("rag_chunk_size") is not None:
            chunk_size = int(overrides["rag_chunk_size"])
        if overrides.get("rag_chunk_overlap") is not None:
            chunk_overlap = int(overrides["rag_chunk_overlap"])

    chunk_size = max(100, min(chunk_size, 4000))
    chunk_overlap = max(0, min(chunk_overlap, max(chunk_size - 1, 0)))

    return {
        "collection": project.collection(collection) if project else collection,
        "bucket": collection,
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
    }


@router.get("/definitions")
async def get_agent_definitions(token_data=Depends(get_current_user)):
    """Get static descriptions of standard system agents."""
    return {
        "investigador": { "id": "investigador", "name": "Investigador", "description": "Busca contexto en Qdrant RAG y APIs científicas." },
        "redactor": { "id": "redactor", "name": "Redactor", "description": "Genera borrador académico en Markdown usando Ollama." },
        "revisor": { "id": "revisor", "name": "Revisor", "description": "Evalúa el borrador con un score 0-100 y genera feedback." },
        "formateador": { "id": "formateador", "name": "Formateador", "description": "Reformatea citas en APA, IEEE o Vancouver." },
        "publicador": { "id": "publicador", "name": "Publicador", "description": "Guarda el artículo final en DB y lo marca como PUBLISHED." }
    }


@router.get("/claude-defs", response_model=list[AgentProfileResponse])
async def get_claude_agent_definitions(
    project_id: UUID,
    session: AsyncSession = Depends(get_session),
    token_data=Depends(get_current_user),
):
    """Return all agent profiles for a given project."""
    result = await session.execute(
        select(AgentProfileModel)
        .where(AgentProfileModel.project_id == project_id)
        .order_by(AgentProfileModel.is_builtin.desc(), AgentProfileModel.created_at)
    )
    return result.scalars().all()


@router.get("/rag/collections")
async def get_rag_collections_overview(
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
):
    """Documentos RAG del **proyecto activo** en el almacén local (sin Qdrant).

    Recorría todo el almacén y devolvía las colecciones de todos los proyectos:
    cualquier sesión autenticada veía los nombres de fichero de los demás. Ahora
    solo se listan las colecciones del proyecto (SPEC-013 / T8.5 / AC6).
    """
    from app.platform.capabilities.rag import _local_rag_root, _load_local_document

    rag_root = _local_rag_root()
    collections: dict[str, dict[str, Any]] = {}

    for collection_dir in sorted(rag_root.iterdir()):
        if not collection_dir.is_dir():
            continue
        if not project.owns_collection(collection_dir.name):
            continue
        collection_name = bucket_of(collection_dir.name)

        for doc_path in sorted(collection_dir.glob("*.json")):
            data = _load_local_document(doc_path)
            if not data:
                continue
            agent_name = data.get("agent_name", "unknown")
            doc_entry = {
                "doc_id": data.get("doc_id", doc_path.stem),
                "filename": data.get("filename", doc_path.stem),
                "agent_name": agent_name,
                "chunks": len(data.get("chunks", [])),
            }

            bucket = collections.setdefault(collection_name, {
                "name": collection_name,
                "agents": {},
                "total_documents": 0,
                "total_chunks": 0,
            })
            agent_bucket = bucket["agents"].setdefault(agent_name, {
                "id": agent_name,
                "name": agent_name.replace("-", " ").title(),
                "rag_enabled": True,
                "documents": [],
            })
            agent_bucket["documents"].append(doc_entry)
            bucket["total_documents"] += 1
            bucket["total_chunks"] += doc_entry["chunks"]

    # Convert agents dict to list for each collection
    result = []
    for col in collections.values():
        col["agents"] = list(col["agents"].values())
        result.append(col)

    return {
        "collections": sorted(result, key=lambda item: item["name"]),
        "storage_backend": "local",
    }


@router.get("/rag/library")
async def get_rag_library(
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
):
    """Documentos del **proyecto activo** en Qdrant (o en el respaldo local).

    Igual que `/rag/collections`: antes recorría todas las colecciones de la
    instancia (SPEC-013 / T8.5 / AC6).
    """
    from app.core.config import settings
    from app.platform.capabilities.rag import list_library_documents

    docs = await list_library_documents(settings.QDRANT_URL, settings.QDRANT_API_KEY)

    # Group by collection
    collections: dict[str, dict[str, Any]] = {}
    for doc in docs:
        if not project.owns_collection(doc["collection"]):
            continue
        col_name = bucket_of(doc["collection"])
        bucket = collections.setdefault(col_name, {
            "name": col_name,
            "documents": [],
            "total_chunks": 0,
        })
        bucket["documents"].append({
            "doc_id": doc["doc_id"],
            "filename": doc["filename"],
            "agent_name": doc.get("agent_name", ""),
            "chunks": doc["chunks"],
        })
        bucket["total_chunks"] += doc["chunks"]

    result = sorted(collections.values(), key=lambda c: c["name"])
    backend = await get_rag_backend(settings.QDRANT_URL, settings.QDRANT_API_KEY)
    return {"collections": result, "storage_backend": backend}


@router.post("/rag/library/upload")
async def upload_to_rag_library(
    file: UploadFile = File(...),
    collection: str | None = Form(None),
    chunk_size: int | None = Form(None),
    chunk_overlap: int | None = Form(None),
    document_id: UUID | None = Form(None),
    token_data=Depends(require_redactor),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Sube un documento a la biblioteca compartida **del proyecto activo**.

    «Compartida» significa compartida entre los agentes del proyecto, no entre
    proyectos: antes era una sola biblioteca global y el bucket `__library__` se
    leía desde cualquier pipeline (SPEC-013 / T8.5 / AC6).
    """
    from app.core.config import settings

    from app.platform.uploads import validate_upload

    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Archivo demasiado grande (máx. 10 MB)")

    # Extension + real content (magic bytes), before any parsing or indexing.
    validate_upload(file.filename, raw, {".txt", ".md", ".pdf", ".docx"})

    # T22.10: subir el PDF de una ficha existente («solo resumen») la pasa a full_text.
    existente = None
    if document_id is not None:
        existente = await library.get_document(session, project.project_id, document_id)
        if existente is None:
            raise HTTPException(status_code=404, detail="Documento no encontrado")

    text = extract_text(file.filename, raw)
    if not text.strip():
        raise HTTPException(status_code=422, detail="No se pudo extraer texto del archivo")

    col = project.collection(collection or settings.QDRANT_COLLECTION)
    c_size = max(100, min(int(chunk_size or settings.RAG_CHUNK_SIZE if hasattr(settings, "RAG_CHUNK_SIZE") else 500), 4000))
    c_overlap = max(0, min(int(chunk_overlap or 50), 499))

    doc_id = str(uuid.uuid4())
    metadata = extract_doc_metadata(file.filename, raw, text)
    chunks, sections = chunk_text_sections(text, chunk_size=c_size, overlap=c_overlap)

    await ensure_collection(settings.QDRANT_URL, col, embed_vector_size(), settings.QDRANT_API_KEY)
    # Una dimensión que no cuadra es configuración, no un fallo del servicio: 409
    # con el motivo, en vez de un 500 con traza o —peor— un 200 sobre ruido.
    try:
        count = await upsert_chunks(
            qdrant_url=settings.QDRANT_URL,
            collection=col,
            doc_id=doc_id,
            agent_name="__library__",
            filename=file.filename,
            chunks=chunks,
            ollama_base_url=settings.OLLAMA_BASE_URL,
            embedding_model=settings.OLLAMA_EMBED_MODEL,
            vector_size=embed_vector_size(),
            api_key=settings.QDRANT_API_KEY,
            doc_title=metadata.get("title", ""),
            doc_authors=metadata.get("authors", ""),
            sections=sections,
        )
    except EmbeddingDimensionMismatch as error:
        raise HTTPException(status_code=409, detail=str(error))

    if count <= 0:
        raise HTTPException(status_code=502, detail="No se pudo indexar el documento")

    if existente is not None:
        existente = await library.set_text_status(
            session, project.project_id, existente.id, "full_text", doc_id=doc_id)
        return {
            "status": "indexed", "doc_id": doc_id, "filename": file.filename,
            "collection": bucket_of(col), "chunks": count,
            "title": metadata.get("title", ""), "authors": metadata.get("authors", ""),
            "library_document": library_upload.document_view(existente),
            "doi_resolution": "existing_record", "doi_resolution_detail": "",
        }

    # Ficha de biblioteca (SPEC-034 / T22.4 / AC4): se intenta resolver el DOI; si no
    # resuelve queda «sin verificar» y no podrá citarse hasta que el autor lo aporte.
    ficha = await library_upload.register_uploaded_document(
        session, project.project_id, doc_id=doc_id, filename=file.filename,
        title=metadata.get("title", ""), authors=metadata.get("authors", ""),
        year=metadata.get("year"), added_by=UUID(token_data["user_id"]),
    )

    return {
        "status": "indexed",
        "doc_id": doc_id,
        "filename": file.filename,
        "collection": bucket_of(col),
        "chunks": count,
        "title": metadata.get("title", ""),
        "authors": metadata.get("authors", ""),
        "library_document": library_upload.document_view(ficha["document"]),
        "doi_resolution": ficha["resolution"],
        "doi_resolution_detail": ficha["detail"],
    }


@router.get("/rag/library/records")
async def list_library_records(
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Fichas de biblioteca del proyecto activo, con su estado de verificación (AC4)."""
    docs = await library.list_documents(session, project.project_id)
    return {"documents": [library_upload.document_view(d) for d in docs]}


class LibraryRecordUpdate(BaseModel):
    title: str | None = None
    authors: str | list[str] | None = None
    year: int | None = None
    journal: str | None = None
    doi: str | None = None


@router.patch("/rag/library/records/{document_id}")
async def update_library_record(
    document_id: UUID,
    payload: LibraryRecordUpdate,
    token_data=Depends(require_redactor),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Edita los metadatos de una ficha; un DOI aportado queda registrado con quién y cuándo."""
    cambios = payload.model_dump(exclude_unset=True)
    try:
        doc = await library_upload.update_metadata(
            session, project.project_id, document_id, cambios, user_id=UUID(token_data["user_id"]),
        )
    except library.DuplicateDocumentError:
        raise HTTPException(status_code=409, detail="Ese DOI ya está en la biblioteca del proyecto")
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    if doc is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return library_upload.document_view(doc)


class AuthorProvidedDeclaration(BaseModel):
    declared: bool = True
    #: Tipo de documento (AC17); solo se usa al declarar.
    document_type: str = "other"


@router.post("/rag/library/records/{document_id}/author-provided")
async def declare_library_record_author_provided(
    document_id: UUID,
    payload: AuthorProvidedDeclaration,
    token_data=Depends(require_redactor),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Declara (o revierte) un documento «aportado por el autor» (SPEC-034 / T22.13 / AC14).

    Lo hace una persona autenticada; queda registrado quién y cuándo. Un documento con DOI
    declarado no puede declararse así (409).
    """
    try:
        if payload.declared:
            doc = await library.declare_author_provided(
                session, project.project_id, document_id,
                declared_by=UUID(token_data["user_id"]),
                document_type=payload.document_type,
            )
        else:
            doc = await library.revoke_author_provided(session, project.project_id, document_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error))
    if doc is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return library_upload.document_view(doc)


class LibraryCuration(BaseModel):
    status: str
    must_cite: bool = False


@router.post("/rag/library/records/{document_id}/curation")
async def curate_library_record(
    document_id: UUID,
    payload: LibraryCuration,
    token_data=Depends(require_redactor),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Acepta, descarta o marca «imprescindible» un candidato (SPEC-034 / T22.8 / AC3)."""
    if payload.status not in {s.value for s in CurationStatus}:
        raise HTTPException(status_code=422, detail="Estado de curación no válido")
    if payload.status == CurationStatus.ACCEPTED.value:
        # T22.10 / AC11: al aceptar se intenta el PDF de acceso abierto; si falla, se acepta
        # igualmente como «solo resumen».
        res = await library_fulltext.accept_with_fulltext(
            session, project, document_id, must_cite=payload.must_cite)
        if res is None:
            raise HTTPException(status_code=404, detail="Documento no encontrado")
        return {**library_upload.document_view(res["document"]),
                "fulltext": res["fulltext"], "fulltext_detail": res["detail"]}
    doc = await library.set_curation(
        session, project.project_id, document_id, payload.status, must_cite=payload.must_cite,
    )
    if doc is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return library_upload.document_view(doc)


class LibraryImport(BaseModel):
    bibtex: str | None = None
    dois: str | None = None


@router.post("/rag/library/import")
async def import_library_records(
    payload: LibraryImport,
    token_data=Depends(require_redactor),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Importa referencias desde BibTeX o una lista de DOI (SPEC-034 / T22.8 / AC9).

    Cada entrada se verifica con el resolver de la compuerta; las que no resuelven se
    importan **sin verificar** (no citables). Devuelve el resultado de cada entrada.
    """
    if bool(payload.bibtex and payload.bibtex.strip()) == bool(payload.dois and payload.dois.strip()):
        raise HTTPException(status_code=422, detail="Envía BibTeX o una lista de DOI, no ambos ni ninguno")
    if max(len(payload.bibtex or ""), len(payload.dois or "")) > 1_000_000:
        raise HTTPException(status_code=413, detail="Entrada demasiado grande")
    user_id = UUID(token_data["user_id"])
    if payload.bibtex and payload.bibtex.strip():
        resultados = await library_import.import_bibtex(
            session, project.project_id, payload.bibtex, added_by=user_id)
    else:
        resultados = await library_import.import_dois(
            session, project.project_id, payload.dois, added_by=user_id)
    if not resultados:
        raise HTTPException(status_code=422, detail="No se encontró ninguna entrada ni DOI válidos")
    return {"results": resultados,
            "imported": sum(1 for r in resultados if r["status"] == library_import.IMPORTED)}


class LibrarySearch(BaseModel):
    query: str
    sources: list[str] | None = None


async def _project_sources(session: AsyncSession, project: ProjectContext) -> list[str]:
    """Bases de `research.sources` del proyecto (por defecto OpenAlex y Crossref).

    Un proyecto generado sin compuerta no tiene ninguna: no sale a internet (SPEC-045/AC10).
    """
    slug = await slug_for_project(session, project.project_id)
    package = pipeline_templates.package(slug)
    return list(package.research.sources) if literature_allowed(package) else []


@router.get("/rag/library/search/config")
async def library_search_config(
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Si el descubrimiento está activo y qué bases ofrece el proyecto (T22.11)."""
    activo = library_discovery.is_enabled()
    return {"enabled": activo, "sources": await _project_sources(session, project),
            "message": None if activo else library_discovery.DISABLED_MESSAGE}


@router.post("/rag/library/search")
async def search_library_literature(
    payload: LibrarySearch,
    token_data=Depends(require_redactor),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Busca literatura, verifica y guarda candidatos nuevos (SPEC-034 / T22.11 / AC12).

    La consulta es de la persona autora (no texto del manuscrito). Solo se guardan los
    verificados cuyo DOI no está ya en la biblioteca del proyecto en ningún estado.
    """
    if not library_discovery.is_enabled():
        return await library_discovery.discover_and_store(
            session, project.project_id, payload.query, [])
    permitidas = await _project_sources(session, project)
    pedidas = [s.strip().lower() for s in (payload.sources or permitidas)]
    fuera = [s for s in pedidas if s not in permitidas]
    if fuera or not pedidas:
        raise HTTPException(
            status_code=422,
            detail=f"Bases no activas en este proyecto: {', '.join(fuera) or '(ninguna)'}")
    retry_after = literature_search_limiter.check_and_record(
        token_data["user_id"], settings.LITERATURE_SEARCH_RATELIMIT_MAX,
        settings.LITERATURE_SEARCH_RATELIMIT_WINDOW_SECONDS)
    if retry_after is not None:
        raise HTTPException(
            status_code=429, detail="Demasiadas búsquedas. Inténtalo de nuevo más tarde.",
            headers={"Retry-After": str(int(retry_after) + 1)})
    try:
        return await library_discovery.discover_and_store(
            session, project.project_id, payload.query, list(dict.fromkeys(pedidas)),
            user_id=UUID(token_data["user_id"]))
    except (LiteratureQueryError, UnknownSourceError) as error:
        raise HTTPException(status_code=422, detail=str(error))
    except Exception:
        logger.exception("library search failed")
        raise HTTPException(status_code=502, detail="La búsqueda falló; no se guardó ningún candidato.")


@router.post("/rag/backfill-metadata")
async def backfill_rag_metadata(
    collection: str | None = None,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
):
    """Re-derive title/authors for existing documents that were ingested before
    metadata extraction existed (text heuristic only; re-upload for PDF metadata).

    Reescribe payloads, así que la colección se resuelve dentro del proyecto: sin
    eso, `?collection=` de otro proyecto permitía tocar sus documentos.
    """
    from app.core.config import settings
    col = project.collection(collection or settings.QDRANT_COLLECTION)
    updated = await backfill_doc_metadata(settings.QDRANT_URL, col, settings.QDRANT_API_KEY)
    return {"collection": bucket_of(col), "updated": len(updated), "documents": updated}


@router.delete("/rag/library/{collection}/{doc_id}")
async def delete_from_rag_library(
    collection: str,
    doc_id: str,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
):
    """Borra un documento de la biblioteca del **proyecto activo**.

    El nombre de la ruta es el *bucket*; la colección real la compone el proyecto.
    Antes se pasaba tal cual a Qdrant, así que un `DELETE` con la colección del
    vecino borraba sus documentos (SPEC-013 / T8.5 / AC6).
    """
    from app.core.config import settings
    import re as _re

    # Sanitize path parameters to prevent traversal / injection
    if not _re.match(r"^[a-zA-Z0-9_\-]+$", collection):
        raise HTTPException(status_code=422, detail="Invalid collection name")
    if not _re.match(r"^[a-zA-Z0-9_\-]+$", doc_id):
        raise HTTPException(status_code=422, detail="Invalid doc_id")

    ok = await delete_document(
        settings.QDRANT_URL, project.collection(collection), doc_id, settings.QDRANT_API_KEY
    )
    if not ok:
        raise HTTPException(status_code=500, detail="No se pudo eliminar el documento")
    return {"status": "deleted", "doc_id": doc_id}


@router.get("/tools")
async def list_available_tools(_token=Depends(get_current_user)):
    """Return the catalog of available tools for agent tool calling."""
    from app.platform.capabilities.tools import TOOL_CATALOG
    return {"tools": TOOL_CATALOG}


def _check_agent_kind(kind: dict) -> None:
    """422 si el arquetipo no está en el catálogo o los límites de revisión se salen."""
    archetype = kind.get("archetype") or ""
    if archetype and archetype not in get_catalog().archetypes:
        raise HTTPException(status_code=422, detail=f"Arquetipo desconocido: {archetype!r}")
    try:
        review_settings(kind)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.put("/claude-defs/{agent_id}", response_model=AgentProfileResponse)
async def update_claude_agent_definition(
    agent_id: UUID,
    payload: dict,
    session: AsyncSession = Depends(get_session),
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
):
    """Update an agent profile by its UUID, **dentro del proyecto activo**.

    Buscaba solo por id, sin comprobar a qué proyecto pertenece: con el
    identificador de un perfil ajeno se podía reescribir su prompt, su modelo o su
    `rag_collection` (SPEC-013 / T8.5 / AC6). El 404 en vez de 403 es deliberado:
    un 403 confirmaría que ese identificador existe.
    """
    result = await session.execute(
        select(AgentProfileModel).where(
            AgentProfileModel.id == agent_id,
            AgentProfileModel.project_id == project.project_id,
        )
    )
    agent = result.scalars().first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")

    content = payload.get("content", "")

    # Detect JSON params vs markdown content
    is_json = False
    params = {}
    try:
        if content.strip().startswith("{") and content.strip().endswith("}"):
            params = json.loads(content)
            is_json = True
    except Exception:
        pass

    if is_json:
        _check_agent_kind({
            key: params.get(key, getattr(agent, key))
            for key in ("archetype", "review_threshold", "review_max_loops")
        })
        for key in ("archetype", "review_threshold", "review_max_loops", "model", "temperature", "rag_enabled", "rag_collection",
                    "rag_chunk_size", "rag_chunk_overlap", "rag_doc_ids",
                    "graph_rag_enabled", "semantic_search_enabled",
                    "tools_enabled", "tools", "prompt_template",
                    "scientific_format", "output_language", "target_word_count"):
            if key in params:
                setattr(agent, key, params[key])
    else:
        agent.content = content

    await session.commit()
    await session.refresh(agent)
    return agent


@router.post("/claude-defs", response_model=AgentProfileResponse, status_code=201)
async def create_claude_agent_definition(
    payload: dict,
    session: AsyncSession = Depends(get_session),
    token_data=Depends(get_current_user),
):
    """Create a new custom agent profile in the given project."""
    project_id_raw = payload.get("project_id")
    if not project_id_raw:
        raise HTTPException(status_code=422, detail="project_id is required")
    try:
        project_id = UUID(str(project_id_raw))
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid project_id")

    slug = payload.get("name", "").strip().lower()
    if not slug or not re.match(r"^[a-z0-9_-]+$", slug):
        raise HTTPException(status_code=422, detail="name must be lowercase alphanumeric/hyphens/underscores")

    # Check duplicate slug within project
    existing = await session.execute(
        select(AgentProfileModel).where(
            AgentProfileModel.project_id == project_id,
            AgentProfileModel.slug == slug,
        )
    )
    if existing.scalars().first():
        raise HTTPException(status_code=409, detail=f"Agent '{slug}' already exists in this project")

    kind = {
        "archetype": payload.get("archetype") or "",
        "review_threshold": payload.get("review_threshold"),
        "review_max_loops": payload.get("review_max_loops"),
    }
    _check_agent_kind(kind)

    description = payload.get("description", f"Agente personalizado: {slug}")
    body = f"# {slug.capitalize()}\n\n## Rol\n{description}\n\n## Dominio\nDefinido por el usuario.\n\n## Salida esperada\nDefinida por el usuario.\n"

    agent = AgentProfileModel(
        project_id=project_id,
        slug=slug,
        name=slug.replace("-", " ").title(),
        content=body,
        model=payload.get("model", "llama3.2:1b"),
        temperature=float(payload.get("temperature", 0.7)),
        rag_enabled=bool(payload.get("rag_enabled", False)),
        rag_collection=payload.get("rag_collection", "rag_docs"),
        rag_chunk_size=max(100, min(int(payload.get("rag_chunk_size", 500)), 4000)),
        rag_chunk_overlap=max(0, min(int(payload.get("rag_chunk_overlap", 50)), 499)),
        prompt_template=payload.get("prompt_template", ""),
        is_builtin=False,
        **kind,
    )
    session.add(agent)
    await session.commit()
    await session.refresh(agent)
    return agent


@router.delete("/claude-defs/{agent_id}", status_code=204)
async def delete_claude_agent_definition(
    agent_id: UUID,
    session: AsyncSession = Depends(get_session),
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
):
    """Delete a custom agent profile. Built-in agents cannot be deleted.

    Mismo motivo que en la edición: sin el filtro por proyecto, el id de un perfil
    ajeno bastaba para borrarlo.
    """
    result = await session.execute(
        select(AgentProfileModel).where(
            AgentProfileModel.id == agent_id,
            AgentProfileModel.project_id == project.project_id,
        )
    )
    agent = result.scalars().first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    if agent.slug in _PROTECTED_SLUGS:
        raise HTTPException(status_code=403, detail="Built-in agents cannot be deleted")
    await session.delete(agent)
    await session.commit()


@router.get("/models")
async def get_available_models(token_data=Depends(get_current_user)):
    """List models available for the configured LLM provider."""
    from app.core.config import settings
    if settings.LLM_PROVIDER.lower() == "openai":
        if settings.OPENAI_API_KEY:
            try:
                from openai import AsyncOpenAI
                client_kwargs: dict = {"api_key": settings.OPENAI_API_KEY}
                if settings.OPENAI_BASE_URL:
                    client_kwargs["base_url"] = settings.OPENAI_BASE_URL
                client = AsyncOpenAI(**client_kwargs)
                resp = await client.models.list()
                await client.close()
                names = sorted(m.id for m in resp.data)
                return {"provider": "openai", "models": names}
            except Exception:
                pass
        return {
            "provider": "openai",
            "models": ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-3.5-turbo"],
        }

    # Ollama
    try:
        async with httpx.AsyncClient(base_url=settings.OLLAMA_BASE_URL, timeout=5.0) as client:
            resp = await client.get("/api/tags")
            if resp.status_code == 200:
                models = [m["name"] for m in resp.json().get("models", [])]
                return {"provider": "ollama", "models": models or ["llama3.2:1b"]}
    except Exception:
        pass
    return {"provider": "ollama", "models": ["llama3.2:1b", "llama3.1", "mistral", "gemma2", "phi3"]}


@router.post("/{agent_name}/rag/upload")
async def upload_rag_document(
    agent_name: str,
    file: UploadFile = File(...),
    rag_collection: str | None = Form(None),
    rag_chunk_size: int | None = Form(None),
    rag_chunk_overlap: int | None = Form(None),
    token_data=Depends(require_redactor),
    project: ProjectContext = Depends(get_project_context),
):
    """Indexa un fichero en el bucket RAG de un agente **del proyecto activo**."""
    from app.core.config import settings

    from app.platform.uploads import validate_upload

    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:  # 10 MB guard
        raise HTTPException(status_code=413, detail="File too large (max 10 MB)")

    # Extension + real content (magic bytes), before any parsing or indexing.
    validate_upload(file.filename, raw, {".txt", ".md", ".pdf", ".docx"})

    text = extract_text(file.filename, raw)
    if not text.strip():
        raise HTTPException(status_code=422, detail="Could not extract text from file")

    doc_id = str(uuid.uuid4())
    metadata = extract_doc_metadata(file.filename, raw, text)

    rag_settings = resolve_agent_rag_settings(agent_name, settings, {
        "rag_collection": rag_collection,
        "rag_chunk_size": rag_chunk_size,
        "rag_chunk_overlap": rag_chunk_overlap,
    }, project=project)
    chunks, sections = chunk_text_sections(
        text, chunk_size=rag_settings["chunk_size"], overlap=rag_settings["chunk_overlap"])
    collection = rag_settings["collection"]

    await ensure_collection(settings.QDRANT_URL, collection, embed_vector_size(), settings.QDRANT_API_KEY)

    try:
        count = await upsert_chunks(
            qdrant_url=settings.QDRANT_URL,
            collection=collection,
            doc_id=doc_id,
            agent_name=agent_name,
            filename=file.filename,
            chunks=chunks,
            ollama_base_url=settings.OLLAMA_BASE_URL,
            embedding_model=settings.OLLAMA_EMBED_MODEL,
            vector_size=embed_vector_size(),
            api_key=settings.QDRANT_API_KEY,
            doc_title=metadata.get("title", ""),
            doc_authors=metadata.get("authors", ""),
            sections=sections,
        )
    except EmbeddingDimensionMismatch as error:
        raise HTTPException(status_code=409, detail=str(error))

    if count <= 0:
        raise HTTPException(status_code=502, detail="No se pudo indexar el documento en Qdrant")

    logger.info(
        "Ingested '%s' — title=%r authors=%r",
        file.filename, metadata.get("title", ""), metadata.get("authors", ""),
    )
    return {
        "status": "indexed",
        "doc_id": doc_id,
        "filename": file.filename,
        "chunks": count,
        "collection": rag_settings["bucket"],
        "chunk_size": rag_settings["chunk_size"],
        "chunk_overlap": rag_settings["chunk_overlap"],
        "title": metadata.get("title", ""),
        "authors": metadata.get("authors", ""),
    }


@router.get("/{agent_name}/rag/documents")
async def list_rag_documents(
    agent_name: str,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
):
    """Documentos RAG del agente **dentro del proyecto activo**."""
    from app.core.config import settings

    rag_settings = resolve_agent_rag_settings(agent_name, settings, project=project)
    collection = rag_settings["collection"]
    backend = await get_rag_backend(settings.QDRANT_URL, settings.QDRANT_API_KEY)

    docs = await list_documents(settings.QDRANT_URL, collection, agent_name, settings.QDRANT_API_KEY)
    return {
        "documents": docs,
        "collection": rag_settings["bucket"],
        "chunk_size": rag_settings["chunk_size"],
        "chunk_overlap": rag_settings["chunk_overlap"],
        "storage_backend": backend,
    }


@router.delete("/{agent_name}/rag/documents/{doc_id}")
async def delete_rag_document(
    agent_name: str,
    doc_id: str,
    request: Request,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    project: ProjectContext = Depends(get_project_context),
):
    """Borra los puntos de un documento RAG **del proyecto activo**."""
    from app.core.config import settings

    rag_settings = resolve_agent_rag_settings(agent_name, settings, project=project)
    collection = rag_settings["collection"]

    ok = await delete_document(settings.QDRANT_URL, collection, doc_id, settings.QDRANT_API_KEY)
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to delete document from the configured RAG store")

    # El borrado ya ocurrió en Qdrant y no es reversible desde aquí, así que la
    # auditoría se persiste por su cuenta: sin commit propio, un fallo posterior de
    # la petición dejaría el documento borrado y sin rastro de quién lo hizo.
    await record_audit(
        session,
        action=AuditAction.RAG_DOCUMENT_DELETED,
        actor=token_data,
        target_type="rag_document",
        target_id=doc_id,
        request=request,
        commit=True,
        detail={"agent": agent_name, "collection": collection},
    )
    return {"status": "deleted", "doc_id": doc_id}


async def _comprobar_modelos(session, project, secuencia, agent_settings, modelos_plan=None):
    """Modelos Ollama de la ejecución que se va a lanzar (#732), sin tocar `agent_settings`.

    Repite la precedencia del lanzamiento: plan > lo que manda el cliente > perfil en BD.
    """
    from app.platform.planner import launch as plan_launch

    ajustes = {k: dict(v) for k, v in (agent_settings or {}).items()}
    plan_launch.apply_plan_models(ajustes, modelos_plan or {})
    res = await session.execute(select(AgentProfileModel).where(
        AgentProfileModel.slug.in_(list(secuencia)),
        AgentProfileModel.project_id == project.project_id,
    ))
    for perfil in res.scalars().all():
        if perfil.model:
            ajustes.setdefault(perfil.slug, {}).setdefault("model", perfil.model)

    paquete = pipeline_templates.package(await slug_for_project(session, project.project_id))
    gate = paquete.gate
    juez = bool(
        "publicador" in secuencia and gate is not None and gate.citation_judge
        and gate.citation_support_min_overlap is not None
    )
    with generated.scope(paquete.slug):
        return await model_preflight.check_models(
            secuencia, ajustes, agents=paquete.agents, judge=juez)


async def _resolver_plan_a_lanzar(
    session, article, project, req, token_data, resume, x_project_id, paper,
):
    """Plan aprobado a ejecutar y avisos del lanzamiento (SPEC-043 / T31.5, AC7).

    Fija `req.flow_sequence` a la del plan: lo que mande el cliente se ignora con aviso en el
    log y en la traza del plan. Al **lanzar** (no al reanudar, que continúa algo ya autorizado)
    revalida el plan contra el catálogo actual y vuelve a comprobar el RAG: la aprobación pudo
    ser de hace días. Si ya no se cumple, 409 con el motivo por regla.
    """
    from app.platform.planner import launch as plan_launch, plans, validate_plan

    if not x_project_id or x_project_id != str(project.project_id):
        # El plan se resuelve en el proyecto de la cabecera, que debe ser el del artículo.
        raise HTTPException(status_code=404, detail="Plan not found")
    fila = await plans.get_plan(session, article.id, req.plan_id)
    if fila is not None and fila.project_id != project.project_id:
        fila = None
    try:
        fila = plan_launch.require_approved(fila)
    except plans.PlanError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))

    secuencia = plan_launch.plan_sequence(fila)
    modelos = plan_launch.plan_models(fila)
    usuario_id = UUID(token_data["user_id"])
    nota = plan_launch.ignored_sequence_note(fila.id, req.flow_sequence, secuencia)
    ignorada = list(req.flow_sequence) if nota else None
    if nota:
        logger.warning("Artículo %s: %s", article.id, nota)

    if not resume:
        catalogo, rag = await _catalogo_y_rag(session, project, secuencia, paper.effective_type)
        validacion = validate_plan(secuencia, catalogo, bool((article.body or "").strip()))
        motivos = plan_launch.denial_reasons(validacion, rag)
        sin_redactor = paper.writer_missing(secuencia, catalogo.writer_agents, article.body)
        if sin_redactor:
            motivos = [*motivos, {"rule": sin_redactor.code, "message": sin_redactor.message}]
        if motivos:
            await plan_launch.record_launch(
                session, fila, by=usuario_id, outcome="denied", resume=resume, sequence=secuencia,
                models=modelos, ignored=ignorada, reasons=motivos)
            raise HTTPException(status_code=409, detail={
                "message": "El plan aprobado ya no se puede lanzar",
                "plan_id": str(fila.id), "reasons": motivos})
    previo = await _comprobar_modelos(session, project, secuencia, req.agent_settings, modelos)
    if previo.missing:
        motivos = [{"rule": "missing_models", "message": previo.message}]
        await plan_launch.record_launch(
            session, fila, by=usuario_id, outcome="denied", resume=resume, sequence=secuencia,
            models=modelos, ignored=ignorada, reasons=motivos)
        raise HTTPException(status_code=409, detail={
            "message": "El plan aprobado no se puede lanzar",
            "plan_id": str(fila.id), "reasons": motivos})
    await plan_launch.record_launch(
        session, fila, by=usuario_id, outcome="launched", resume=resume, sequence=secuencia,
        models=modelos, ignored=ignorada)
    req.flow_sequence = secuencia
    return fila, ([nota] if nota else []), previo.warnings


@router.post("/{article_id}/run")
async def run_agent_pipeline(
    article_id: UUID,
    req: AgentRunRequest,
    background_tasks: BackgroundTasks,
    resume: bool = False,
    x_project_id: Optional[str] = Header(default=None, alias="X-Project-Id"),
    token_data=Depends(require_redactor),
    session: AsyncSession = Depends(get_session)
):
    """
    Run the multi-agent pipeline on a specific article in the background.
    Compiles and executes LangGraph nodes in the requested flow sequence.

    When ``resume`` is true, the run continues from the last persisted checkpoint
    (the agent that previously failed) instead of restarting from the first agent.

    With ``plan_id`` (SPEC-043 / T31.5) the sequence is the one of the **approved** plan,
    not the client's; the run is uninterrupted (no human pause) until the Publicador.
    """
    # Verify article exists and belongs to the authenticated author
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    res = await session.execute(stmt)
    article = res.scalars().first()
    
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
        
    if str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden: You do not own this article")

    # El proyecto de la ejecución sale del **artículo**, no de la cabecera: el
    # aislamiento de AC6 no puede depender de lo que mande el cliente. Sin
    # proyecto no hay dónde aislar, así que el artículo huérfano no se ejecuta.
    if article.project_id is None:
        raise HTTPException(
            status_code=409,
            detail="El artículo no pertenece a ningún proyecto; asígnalo antes de ejecutar el pipeline",
        )
    usuario = await usuario_actual(session, token_data)
    project = await load_project_context(session, usuario, article.project_id)

    # El tipo de paper (SPEC-046) se resuelve antes que nada: un tipo no declarado o una lista
    # que falta no deja rastro (ni siquiera el lanzamiento de un plan) ni corre ningún agente.
    paquete = pipeline_templates.package(await slug_for_project(session, project.project_id))
    try:
        paper = paper_run.resolve(article, paquete.paper_types, req, resume)
    except paper_run.PaperRunError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail)
    # SPEC-033/AC1: un proyecto con catálogo de guías de reporte no lanza sin la ficha del estudio.
    # Una reanudación continúa una ejecución que ya la pasó.
    if not resume:
        try:
            study_brief.require_for_run(article, paquete.reporting_guides)
        except study_brief.BriefError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.detail)

    plan_row = None
    launch_notes: list[str] = []
    model_warnings: list[str] = []
    if req.plan_id is not None:
        plan_row, launch_notes, model_warnings = await _resolver_plan_a_lanzar(
            session, article, project, req, token_data, resume, x_project_id, paper)
    elif not req.flow_sequence:
        raise HTTPException(status_code=422, detail="Indica flow_sequence o un plan_id")

    # Una reanudación continúa una ejecución que ya pasó la validación al empezar. Con plan,
    # `_resolver_plan_a_lanzar` ya validó la secuencia contra el catálogo (y el RAG).
    if not resume and plan_row is None:
        issues = validate_sequence(
            req.flow_sequence,
            paquete.flow_rules,
            existing_output=bool((article.body or "").strip()),
        )
        if not settings.FLOW_RULES_ENFORCE:
            issues = relax_dependencies(issues)
        errors = blocking(issues)
        if errors:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": "El flujo no es válido",
                    "issues": [issue.as_dict() for issue in errors],
                },
            )
        from app.platform.planner import build_catalog
        sin_redactor = paper.writer_missing(
            req.flow_sequence, build_catalog(paquete).writer_agents, article.body)
        if sin_redactor:
            raise HTTPException(status_code=sin_redactor.status, detail=sin_redactor.detail)

    # Antes de lanzar nada (#732): un modelo sin descargar fallaba a mitad del pipeline.
    # Con plan ya se comprobó en `_resolver_plan_a_lanzar`.
    if plan_row is None:
        previo = await _comprobar_modelos(session, project, req.flow_sequence, req.agent_settings)
        if previo.missing:
            raise HTTPException(status_code=409, detail={
                "code": "missing_models",
                "message": previo.message,
                "missing_models": [
                    {"model": m, "agents": a} for m, a in previo.missing.items()
                ],
                "warnings": previo.warnings,
            })
        model_warnings = previo.warnings

    # Reejecutar saca el artículo de «requiere revisión humana» (SPEC-032/AC7): es la
    # decisión de la persona. Los comentarios del revisor se conservan visibles y el
    # contador de vueltas arranca de cero porque el estado inicial lo reinicia. Una
    # reanudación (`resume`) continúa desde el checkpoint y **no** lo reinicia.
    if not resume and article.status == ArticleStatus.REQUIRES_HUMAN_REVIEW:
        article.status = ArticleStatus.DRAFT
        session.add(article)
        await session.commit()

    # Guarda el tipo, la descripción y los componentes; si el tipo cambia, anula la aprobación
    # (SPEC-046/AC13). Una reanudación usa lo guardado y no escribe nada.
    if not resume:
        paper.apply_to(article)
        session.add(article)
        await session.commit()
    context_description = paper.description

    # Use provided keywords if given; otherwise extract from title as fallback
    title = article.title
    if req.keywords:
        keywords = req.keywords
    else:
        keywords = [w.strip(".,;:?!") for w in title.lower().split() if len(w) > 4]
        if not keywords:
            keywords = ["scientific", "research"]

    # Prepend context description to the initial research data if provided
    if context_description:
        # Inject into agent_settings so investigador can use it
        req.agent_settings.setdefault("investigador", {})
        existing = req.agent_settings["investigador"].get("context_hint", "")
        if not existing:
            req.agent_settings["investigador"]["context_hint"] = context_description

    # Load stored agent profiles and merge into agent_settings as fallback.
    # This ensures persisted values (e.g. target_word_count, output_language)
    # are used even when the frontend doesn't forward them explicitly.
    if plan_row is not None:
        # Antes de rellenar con los perfiles: el modelo del plan es un ajuste de la ejecución
        # (primer escalón de la cascada de `resolve_agent_model`), el perfil solo rellena lo que falta.
        from app.platform.planner import launch as plan_launch
        plan_launch.apply_plan_models(req.agent_settings, plan_launch.plan_models(plan_row))
    agent_slugs = list(req.flow_sequence)
    # `slug` no es único entre proyectos: dos proyectos creados desde la misma
    # plantilla tienen ambos un `investigador`. Sin el filtro por proyecto, esta
    # consulta traía el perfil de **cualquiera** de los dos —con su modelo, su
    # prompt, su `rag_collection` y sus `rag_doc_ids`— según el orden que
    # devolviera la base (SPEC-013 / T8.5 / AC6).
    profiles_stmt = select(AgentProfileModel).where(
        AgentProfileModel.slug.in_(agent_slugs),
        AgentProfileModel.project_id == project.project_id,
    )
    profiles_res = await session.execute(profiles_stmt)
    for profile in profiles_res.scalars().all():
        slug = profile.slug
        req.agent_settings.setdefault(slug, {})
        s = req.agent_settings[slug]
        if "model" not in s and profile.model:
            s["model"] = profile.model
        if "temperature" not in s and profile.temperature is not None:
            s["temperature"] = profile.temperature
        if "output_language" not in s and profile.output_language:
            s["output_language"] = profile.output_language
        if "scientific_format" not in s and profile.scientific_format:
            s["scientific_format"] = profile.scientific_format
        if "target_word_count" not in s and profile.target_word_count:
            s["target_word_count"] = profile.target_word_count
        if "prompt_template" not in s and profile.prompt_template:
            s["prompt_template"] = profile.prompt_template
        if "rag_collection" not in s and profile.rag_collection:
            s["rag_collection"] = profile.rag_collection
        if "rag_doc_ids" not in s and profile.rag_doc_ids:
            s["rag_doc_ids"] = profile.rag_doc_ids
        if "graph_rag_enabled" not in s and profile.graph_rag_enabled is not None:
            s["graph_rag_enabled"] = profile.graph_rag_enabled
        if "semantic_search_enabled" not in s and profile.semantic_search_enabled is not None:
            s["semantic_search_enabled"] = profile.semantic_search_enabled
        if "tools_enabled" not in s and profile.tools_enabled:
            s["tools_enabled"] = profile.tools_enabled
        if "tools" not in s and profile.tools:
            s["tools"] = profile.tools

    # El idioma del articulo lo fija el Redactor y el Formateador lo necesita para sus rotulos
    # (#803), tambien cuando el Redactor no esta en esta ejecucion.
    if "output_language" not in req.agent_settings.get("redactor", {}):
        writer_language = (await session.execute(
            select(AgentProfileModel.output_language).where(
                AgentProfileModel.slug == "redactor",
                AgentProfileModel.project_id == project.project_id,
            )
        )).scalars().first()
        if writer_language:
            req.agent_settings.setdefault("redactor", {})["output_language"] = writer_language

    # The user's document selection is attached to the investigador. Propagate it
    # to every other agent in the flow so RAG-enabled agents (redactor, generic…)
    # honour the same selection instead of searching the whole knowledge base and
    # pulling unselected documents (e.g. the seeded welcome doc) into the article.
    investigador_cfg = req.agent_settings.get("investigador", {})
    selected_doc_ids = investigador_cfg.get("rag_doc_ids")
    selected_collection = investigador_cfg.get("rag_collection")
    if selected_doc_ids:
        for slug in agent_slugs:
            s = req.agent_settings.setdefault(slug, {})
            s.setdefault("rag_doc_ids", selected_doc_ids)
            if selected_collection:
                s.setdefault("rag_collection", selected_collection)

    scientific_format = article.scientific_format.value if article.scientific_format else "apa"
    
    # Run Orchestrator flow as a background task to allow SSE to immediately stream
    background_tasks.add_task(
        Orchestrator.run,
        article_id=article_id,
        author_id=article.author_id,
        project=project,
        title=title,
        keywords=keywords,
        scientific_format=scientific_format,
        flow_sequence=req.flow_sequence,
        agent_settings=req.agent_settings,
        context_description=context_description,
        paper_type=paper.effective_type,
        components=paper.components,
        author_proposal=article.proposal_text or "",
        author_tables=[t for t in proposal_tables.load(article) if t.get("status") != proposal_tables.DISCARDED],
        # Pass existing body so re-runs (e.g. only revisor+formateador) start with
        # the already-generated content instead of an empty draft.
        initial_draft_text=article.body or "",
        article_outline=req.article_outline,
        resume=resume,
        plan_id=plan_row.id if plan_row is not None else None,
        launch_notes=launch_notes,
    )

    action = "resumed" if resume else "started"
    resp = {"status": "accepted", "message": f"Agent execution pipeline {action}", "resumed": resume}
    if plan_row is not None:
        resp["plan_id"] = str(plan_row.id)
        resp["flow_sequence"] = list(req.flow_sequence)
    if model_warnings:
        resp["warnings"] = model_warnings
    return resp


@router.delete("/{article_id}/run", status_code=200)
async def cancel_pipeline_run(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Cancel an in-progress pipeline run. The article remains in DRAFT."""
    # Verify ownership
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    res = await session.execute(stmt)
    article = res.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if str(article.author_id) != token_data["user_id"] and token_data.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Forbidden")

    task = active_tasks.get(article_id)
    if task is not None and not task.done():
        task.cancel()
        return {"status": "cancelled", "article_id": str(article_id)}

    # La tarea no está en este worker. Con el bus en proceso eso significa que no
    # existe; con Redis, que la ejecuta otro worker y hay que pedírselo por señal.
    if not await get_bus().request_cancel(article_id):
        raise HTTPException(status_code=409, detail="No active pipeline for this article")

    return {"status": "cancelled", "article_id": str(article_id)}


class PipelineDecisionDTO(BaseModel):
    # "add_source" → re-run research with a newly uploaded document
    # "continue"   → proceed with the current draft
    # Solo estas dos son decisiones: «sin respuesta» lo fija el sistema al vencer el tiempo.
    decision: str


class ContextTurnDTO(BaseModel):
    message: str
    #: Empezar de cero aunque ya haya un contexto `ready` (no se pisa en silencio).
    restart: bool = False


async def _rag_notes_for_context(session: AsyncSession, project: ProjectContext) -> list[str]:
    """Avisos de RAG por debajo del mínimo (sin LLM) para que el agente de contexto los comente.

    Nunca bloquea el diálogo: si no se puede comprobar, no hay avisos (la comprobación
    determinista de AC5 es la que decide si el plan está listo).
    """
    from app.platform.planner import build_catalog, check_rag_readiness

    paquete = pipeline_templates.package(await slug_for_project(session, project.project_id))
    catalogo = build_catalog(paquete)
    investigan = [a.name for a in catalogo.agents
                  if "rag_results" in a.capabilities and a.name not in catalogo.writer_agents]
    try:
        r = await check_rag_readiness(
            session, project.project_id, catalogo.template_sequence, research_agents=investigan,
            min_sources=paquete.research.min_sources,
            min_substantive_fragments=paquete.research.min_substantive_fragments,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Contexto: no se pudo comprobar el RAG: %s", exc)
        return []
    return [] if r.ready else list(r.messages)


@router.post("/{article_id}/context/turns")
async def context_turn(
    article_id: UUID,
    req: ContextTurnDTO,
    token_data=Depends(require_redactor),
    session: AsyncSession = Depends(get_session),
    project: ProjectContext = Depends(get_project_context),
):
    """Un turno del agente conversacional de contexto (SPEC-043 / AC6, AC14).

    Devuelve la respuesta del agente y el estado `open|ready|failed`; con `ready`, el
    contexto estructurado **validado** (nunca el texto libre del diálogo).
    """
    from app.platform.planner import context_service
    from app.platform.planner.context_agent import ContextAgentUnavailable

    mensaje = (req.message or "").strip()
    if not mensaje:
        raise HTTPException(status_code=422, detail="message no puede estar vacío")
    if len(mensaje) > 4000:
        raise HTTPException(status_code=422, detail="message supera los 4000 caracteres")

    res = await session.execute(select(ArticleModel).where(ArticleModel.id == article_id))
    article = res.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden: You do not own this article")
    # El proyecto sale del artículo y debe ser el de la cabecera ya autorizada.
    if article.project_id is None or article.project_id != project.project_id:
        raise HTTPException(status_code=409, detail="El artículo no pertenece al proyecto activo")

    notas = await _rag_notes_for_context(session, project)
    try:
        respuesta = await context_service.handle_turn(
            session, article_id=article_id, project_id=project.project_id,
            user_id=UUID(token_data["user_id"]), message=mensaje,
            config=pipeline_templates.package(await slug_for_project(session, project.project_id)).planner,
            article={"title": article.title}, rag_notes=notas, restart=req.restart,
        )
    except context_service.ContextConversationClosed:
        raise HTTPException(
            status_code=409,
            detail="El contexto ya está listo; envía restart=true para empezar otra conversación")
    except ContextAgentUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"El agente de contexto no respondió: {exc}")
    return respuesta.as_dict()


# ── Plan de agentes (SPEC-043 / T31.4, AC10, AC15) ──────────────────────────

class PlanRequestDTO(BaseModel):
    #: Contexto estructurado ya validado; sin él se usa el de la última conversación `ready`.
    context: dict | None = None
    #: Respuestas a las preguntas del planificador: pregunta -> respuesta.
    answers: dict[str, str] | None = None
    #: Fuerza «el artículo ya tiene cuerpo»; por defecto se deduce de `article.body`.
    existing_output: bool | None = None


class PlanAgentDTO(BaseModel):
    agent: str
    reason: str | None = None
    model: str | None = None


class PlanEditDTO(BaseModel):
    #: La lista completa y ordenada del plan editado: quitar, reordenar o añadir agentes del
    #: catálogo y fijar el modelo de cada uno.
    agents: list[PlanAgentDTO]


async def _articulo_del_plan(article_id, session, project, token_data):
    """Artículo del proyecto activo, de la persona autora o de una administradora (rol explícito)."""
    article = (await session.execute(
        select(ArticleModel).where(ArticleModel.id == article_id))).scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if article.project_id is None or article.project_id != project.project_id:
        raise HTTPException(status_code=404, detail="Article not found")
    if str(article.author_id) != token_data["user_id"] and token_data.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Forbidden: You do not own this article")
    return article


async def _catalogo_y_rag(session, project, plan_agents, paper_type=None):
    """Catálogo del proyecto y comprobación de RAG para `plan_agents` (sin LLM)."""
    from app.platform.planner import build_catalog, check_rag_readiness

    paquete = pipeline_templates.package(await slug_for_project(session, project.project_id))
    catalogo = build_catalog(paquete)
    investigan = [a.name for a in catalogo.agents
                  if "rag_results" in a.capabilities and a.name not in catalogo.writer_agents]
    ready = await check_rag_readiness(
        session, project.project_id, plan_agents, research_agents=investigan,
        min_sources=paquete.min_sources_for(paper_type),
        min_substantive_fragments=paquete.research.min_substantive_fragments,
    )
    return catalogo, ready


@router.post("/{article_id}/plan", status_code=201)
async def propose_article_plan(
    article_id: UUID,
    req: PlanRequestDTO,
    token_data=Depends(require_redactor),
    session: AsyncSession = Depends(get_session),
    project: ProjectContext = Depends(get_project_context),
):
    """Propone y persiste el plan de agentes del artículo; **no ejecuta nada** (AC1, AC10).

    Une el contexto (el del cuerpo o el de la última conversación `ready`) y las respuestas,
    llama al planificador (falla cerrado, AC12), valida el plan contra las `flow_rules` y
    comprueba el RAG. El plan anterior del artículo pasa a `superseded`.
    """
    from app.platform.planner import PlanProposalError, build_catalog, context_service, plans, propose_plan

    article = await _articulo_del_plan(article_id, session, project, token_data)
    contexto = req.context
    if contexto is None:
        conv = await context_service.latest_conversation(session, article_id)
        if conv is not None and conv.status != "ready":
            raise HTTPException(
                status_code=409,
                detail="La conversación de contexto no está cerrada; termínala o envía 'context'")
        contexto = conv.context if conv is not None else None
    existente = req.existing_output if req.existing_output is not None else bool((article.body or "").strip())
    ctx = contexto or {}
    foco = plans.texto_cita(ctx.get("focus"))
    claves = [plans.texto_cita(k) for k in (ctx.get("keywords") or [])]
    try:
        propuesta = await propose_plan(
            build_catalog(pipeline_templates.package(await slug_for_project(session, project.project_id))),
            {"title": article.title, "focus": foco, "keywords": claves, "existing_output": existente},
            context_hint=plans.context_hint(contexto, req.answers),
        )
    except PlanProposalError as exc:
        caido = any(i.code == "llm_unavailable" for i in exc.issues)
        raise HTTPException(status_code=503 if caido else 422, detail=exc.as_dict())
    _, rag = await _catalogo_y_rag(session, project, propuesta.sequence)
    fila = await plans.create_plan(
        session, article_id=article_id, project_id=project.project_id,
        user_id=UUID(token_data["user_id"]), proposal=propuesta, context=contexto,
        answers=req.answers, readiness=rag,
    )
    return plans.plan_as_dict(fila)


@router.put("/{article_id}/plan/{plan_id}")
async def edit_article_plan(
    article_id: UUID,
    plan_id: UUID,
    req: PlanEditDTO,
    token_data=Depends(require_redactor),
    session: AsyncSession = Depends(get_session),
    project: ProjectContext = Depends(get_project_context),
):
    """Edita el plan (quitar, reordenar, añadir agentes del catálogo, cambiar modelo) y lo
    **revalida entero**. Devuelve la versión nueva; la anterior queda `superseded` con el diff,
    quién y cuándo (AC10). Un plan inválido se guarda como tal (con sus motivos) y no se aprueba."""
    from app.platform.planner import plans

    article = await _articulo_del_plan(article_id, session, project, token_data)
    plan = await plans.get_plan(session, article_id, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    nombres = [a.agent for a in req.agents]
    catalogo, rag = await _catalogo_y_rag(session, project, nombres)
    try:
        nuevo = await plans.edit_plan(
            session, plan=plan, user_id=UUID(token_data["user_id"]),
            agents=[a.model_dump(exclude_unset=True) for a in req.agents], catalog=catalogo,
            existing_output=bool((article.body or "").strip()), readiness=rag,
        )
    except plans.PlanError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))
    return plans.plan_as_dict(nuevo)


@router.post("/{article_id}/plan/{plan_id}/approve")
async def approve_article_plan(
    article_id: UUID,
    plan_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    project: ProjectContext = Depends(get_project_context),
):
    """Aprueba el plan: solo la persona autora del artículo o una administradora con el rol
    explícito; el resto recibe 403 (AC15). Guarda quién y cuándo. No aprueba la publicación."""
    from app.platform.planner import plans

    await _articulo_del_plan(article_id, session, project, token_data)
    plan = await plans.get_plan(session, article_id, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    try:
        aprobado = await plans.approve_plan(session, plan=plan, user_id=UUID(token_data["user_id"]))
    except plans.PlanError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))
    return plans.plan_as_dict(aprobado)


@router.get("/{article_id}/plan/explain")
async def explain_article_plan(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    project: ProjectContext = Depends(get_project_context),
):
    """Traza de explicabilidad del plan (T9.1, AC10): propuesta, ediciones y aprobación, en
    orden, más todas las versiones. Es la lectura de `/explain` para el paso de plan."""
    from app.platform.planner import plans

    article = await _articulo_del_plan(article_id, session, project, token_data)
    versiones = await plans.list_plans(session, article_id)
    return {
        "article_id": str(article_id), "title": article.title, "available": bool(versiones),
        "steps": plans.trace_steps(versiones),
        "plans": [plans.plan_as_dict(p) for p in versiones],
    }


@router.get("/{article_id}/plan")
async def get_article_plan(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    project: ProjectContext = Depends(get_project_context),
):
    """El plan vigente del artículo (el último), o 404 si no hay."""
    from app.platform.planner import plans

    await _articulo_del_plan(article_id, session, project, token_data)
    plan = await plans.latest_plan(session, article_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return plans.plan_as_dict(plan)


@router.post("/{article_id}/decision", status_code=200)
async def submit_pipeline_decision(
    article_id: UUID,
    req: PipelineDecisionDTO,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Resolve a pending human-in-the-loop decision for a paused pipeline."""
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    res = await session.execute(stmt)
    article = res.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if str(article.author_id) != token_data["user_id"] and token_data.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Forbidden")

    decision = (req.decision or "").strip().lower()
    if decision not in ("add_source", "continue"):
        raise HTTPException(status_code=422, detail="decision must be 'add_source' or 'continue'")

    if not await submit_user_decision(article_id, decision, by=str(token_data["user_id"])):
        raise HTTPException(status_code=409, detail="No pending decision for this article")

    return {"status": "ok", "decision": decision}



@router.get("/{article_id}/runs", response_model=AgentRunListResponse)
async def get_article_agent_runs(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """
    Retrieve history logs of agent executions for a specific article.
    """
    # Verify ownership of the article
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    res = await session.execute(stmt)
    article = res.scalars().first()
    
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
        
    if str(article.author_id) != token_data["user_id"] and token_data.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Forbidden: You do not own this article")
        
    # Query agent execution history
    stmt_runs = select(AgentRunModel).where(AgentRunModel.article_id == article_id).order_by(AgentRunModel.started_at.desc())
    res_runs = await session.execute(stmt_runs)
    runs = res_runs.scalars().all()
    
    return AgentRunListResponse(
        runs=[AgentRunDetailResponse.model_validate(r) for r in runs]
    )


#: Esquema de la exportación JSONL (T17.4 / AC3), **versionado**: un fichero
#: exportado hoy tiene que seguir siendo legible cuando la tabla gane columnas.
#: Es una lista explícita y no «todas las columnas» para que añadir una al modelo
#: no cambie el formato sin que nadie lo decida.
#: v2 (T22.7): los pasos llevan `searches` (entran en el hash desde la canon v2) y tras
#: ellos van las líneas `type=search` con el registro de búsqueda de literatura.
EXPORT_SCHEMA_VERSION = 2
EXPORT_SCHEMA = (
    "id", "run_id", "article_id", "project_id", "correlation_id",
    "agent_name", "step_index", "iteration", "status", "error_message",
    "model", "params", "input_digest", "output_text", "rag_sources", "searches",
    "tokens_in", "tokens_out", "latency_ms", "decision", "rationale",
    "created_at", "content_hash", "prev_hash", "hash_version",
)


async def _articulo_y_pasos(article_id, token_data, project, session):
    """Autoriza el artículo y devuelve él y sus pasos, en orden cronológico.

    Lo comparten `/explain`, `/integrity` y `/export.jsonl`. Es el control de
    acceso: tenerlo escrito una vez y no tres es lo que evita que una de las
    copias se quede sin la comprobación de proyecto cuando alguien toque otra.
    """
    res = await session.execute(select(ArticleModel).where(ArticleModel.id == article_id))
    article = res.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if str(article.author_id) != token_data["user_id"] and token_data.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Forbidden: You do not own this article")

    # Con proyecto activo, el artículo tiene que ser de ese proyecto. 404 y no
    # 403: la respuesta no debe distinguir «existe pero es de otro proyecto» de
    # «no existe». Un artículo heredado (sin proyecto) no se bloquea por esto.
    if project is not None and article.project_id is not None:
        if article.project_id != project.project_id:
            raise HTTPException(status_code=404, detail="Article not found")

    # Cronológico: es el orden en el que ocurrieron. `step_index` desempata dos
    # pasos con la misma marca de tiempo, que en SQLite es posible.
    pasos = list((await session.execute(
        select(AgentRunStepModel)
        .where(AgentRunStepModel.article_id == article_id)
        .order_by(AgentRunStepModel.created_at, AgentRunStepModel.step_index, AgentRunStepModel.id)
    )).scalars().all())
    return article, pasos


async def _registro_busquedas(article, session) -> list[dict]:
    """Registro de búsqueda de literatura del artículo, en el formato estable de la exportación.

    Se filtra por artículo **y** por el proyecto del artículo: un `search_logs` de otro
    proyecto nunca sale por aquí aunque compartiera `article_id`.
    """
    filas = await session.scalars(
        select(SearchLogModel)
        .where(SearchLogModel.article_id == article.id)
        .where(SearchLogModel.project_id == article.project_id)
        .order_by(SearchLogModel.searched_at, SearchLogModel.id)
    ) if article.project_id is not None else []
    return [search_record(f) for f in filas]


def _history_metadata(group, number, total):
    from app.platform.summary import _execution_outcome
    return {
        "id": str(group[0].id), "run_number": number, "runs_total": total,
        "started_at": group[0].created_at, "last_step_at": group[-1].created_at,
        **explainability.totals_of(group), **_execution_outcome(group),
    }


@router.get("/{article_id}/history")
async def article_trace_history(
    article_id: UUID, token_data=Depends(get_current_user),
    project: ProjectContext | None = Depends(get_optional_project_context),
    session: AsyncSession = Depends(get_session),
):
    article, steps = await _articulo_y_pasos(article_id, token_data, project, session)
    groups = explainability.group_executions(steps)
    return {"article_id": article_id, "title": article.title, "executions": [
        _history_metadata(group, i, len(groups))
        for i, group in reversed(list(enumerate(groups, start=1)))
    ]}


@router.get("/{article_id}/history/{execution_id}")
async def article_trace_history_detail(
    article_id: UUID, execution_id: UUID, token_data=Depends(get_current_user),
    project: ProjectContext | None = Depends(get_optional_project_context),
    session: AsyncSession = Depends(get_session),
):
    article, steps = await _articulo_y_pasos(article_id, token_data, project, session)
    groups = explainability.group_executions(steps)
    for i, group in enumerate(groups, start=1):
        if group[0].id != execution_id:
            continue
        return {
            "article_id": article_id, "title": article.title,
            "execution": _history_metadata(group, i, len(groups)),
            "steps": [AgentRunStepResponse.model_validate(step) for step in group],
            "sources": explainability.aggregate_sources(group),
            "searches": await _registro_busquedas(article, session),
            "integrity": explainability.verify_chain(group),
            "integrity_scope": "Verifica los pasos conservados. No acredita la calidad del artículo ni protege frente a la reescritura completa de datos y hashes.",
        }
    raise HTTPException(404, "Ejecución no encontrada en este artículo")


@router.get("/{article_id}/integrity")
async def verify_article_integrity(
    article_id: UUID,
    token_data=Depends(get_current_user),
    project: ProjectContext | None = Depends(get_optional_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Verifica la cadena de integridad del artículo (SPEC-029 / T17.3 / AC5).

    Cada ejecución se verifica **por separado**, con la agrupación de
    `group_executions`: un artículo reejecutado tiene varias cadenas en la misma
    tabla, y verificarlas juntas las leería como una sola rota (AC7).

    El informe incluye `scope`, que es la mitad honesta de un sello de
    integridad (AC6): la cadena detecta que **esta tabla** fue alterada después
    de escribirse, y no protege frente a quien pueda reescribir la base entera
    —incluidos los propios hashes—. Viaja en la respuesta para que la interfaz
    no pueda enseñarlo sin enseñar también sus límites.
    """
    _, pasos = await _articulo_y_pasos(article_id, token_data, project, session)
    ejecuciones = explainability.group_executions(pasos)

    informes = []
    for numero, grupo in enumerate(ejecuciones, start=1):
        informe = explainability.verify_chain(grupo)
        informe["run_number"] = numero
        informe["runs_total"] = len(ejecuciones)
        informes.append(informe)

    # Mismo criterio que por ejecución: «rota» manda, y si no hay ni una cadena
    # que comprobar se dice eso y no «rota» (ver `verify_chain`).
    if any(i["status"] == "rota" for i in informes):
        estado = "rota"
    elif informes and all(i["status"] == "sin_cadena" for i in informes):
        estado = "sin_cadena"
    elif informes:
        estado = "intacta"
    else:
        estado = "sin_cadena"

    return {
        "article_id": str(article_id),
        "executions": informes,
        "status": estado,
        "intact": estado == "intacta",
        "available": bool(pasos),
        "scope": {
            "guarantees": (
                "Detecta que un paso de la traza se haya modificado, borrado o "
                "insertado después de escribirse, y dice cuál y en qué posición."
            ),
            "does_not_guarantee": (
                "No protege frente a quien pueda reescribir la base entera: con "
                "acceso de escritura se pueden recalcular los hashes y presentar "
                "una cadena coherente. No hay notarización externa ni firma: la "
                "cadena vive en la misma base que los datos que sella."
            ),
        },
    }


@router.get("/{article_id}/export.jsonl")
async def export_article_trace(
    article_id: UUID,
    scope: str = "last",
    token_data=Depends(get_current_user),
    project: ProjectContext | None = Depends(get_optional_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Exporta la traza en JSONL (SPEC-029 / T17.4 / AC3).

    Una línea por paso, con los hashes incluidos: eso es lo que hace la cadena
    verificable **fuera** de la plataforma, que es lo que la vuelve útil aunque
    no haya notarización. La primera línea es una cabecera con el esquema y su
    versión, para que un fichero guardado siga diciendo de qué habla.

    **No se vuelca nada que la traza no guarde ya.** `input_digest` es un
    resumen a propósito (`MAX_TEXTO`) y la exportación no lo convierte en un
    segundo almacén del artículo: el cuerpo completo vive en `articles` y se rige
    por su propia retención.
    """
    if scope not in ("last", "all"):
        raise HTTPException(status_code=400, detail="scope debe ser 'last' o 'all'")

    article, pasos = await _articulo_y_pasos(article_id, token_data, project, session)
    ejecuciones = explainability.group_executions(pasos)
    visibles = ejecuciones[-1] if (scope == "last" and ejecuciones) else pasos
    busquedas = await _registro_busquedas(article, session)

    def lineas():
        yield json.dumps({
            "type": "header",
            "schema": EXPORT_SCHEMA,
            "schema_version": EXPORT_SCHEMA_VERSION,
            "canon_version": explainability.CANON_VERSION,
            "article_id": str(article_id),
            "scope": scope,
            "executions": len(ejecuciones),
            "steps": len(visibles),
            "searches": len(busquedas),
            "search_schema": SEARCH_RECORD_FIELDS,
            "search_schema_version": SEARCH_RECORD_VERSION,
            "search_note": (
                "Registro de búsqueda de literatura (SPEC-034): cada línea type=search "
                "trae bases, cadena, filtros, fecha UTC, recuentos y estado, lo bastante "
                "para repetir la consulta. Va entero aunque scope sea 'last': es el "
                "método del artículo, no de una ejecución. No incluye texto del "
                "manuscrito, claves ni cabeceras."
            ),
            "note": (
                "input_digest es un resumen, no el prompt completo. La "
                "exportación respeta la retención de la traza."
            ),
        }, ensure_ascii=False) + "\n"

        for paso in visibles:
            fila = {campo: getattr(paso, campo, None) for campo in EXPORT_SCHEMA}
            for clave in ("id", "article_id", "project_id", "run_id"):
                if fila.get(clave) is not None:
                    fila[clave] = str(fila[clave])
            if fila.get("created_at") is not None:
                fila["created_at"] = fila["created_at"].isoformat()
            yield json.dumps(fila, ensure_ascii=False, default=str) + "\n"

        # Tras los pasos, una línea por búsqueda: `type` primero y luego los campos de
        # `SEARCH_RECORD_FIELDS`, en ese orden (formato versionado en la cabecera).
        for busqueda in busquedas:
            yield json.dumps({"type": "search", **busqueda}, ensure_ascii=False) + "\n"

    return StreamingResponse(
        lineas(),
        media_type="application/x-ndjson",
        headers={
            "Content-Disposition": f'attachment; filename="traza-{article_id}.jsonl"',
        },
    )


@router.get("/{article_id}/explain", response_model=ArticleExplainResponse)
async def explain_article_run(
    article_id: UUID,
    scope: str = "last",
    token_data=Depends(get_current_user),
    project: ProjectContext | None = Depends(get_optional_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Traza de explicabilidad del artículo (SPEC-014 / T9.2 / AC2).

    Contesta «por qué salió esto»: qué agentes corrieron y en qué orden, con qué
    modelo y parámetros, qué documentos recuperaron y con qué puntuación, qué
    decidió el revisor y por qué, y qué costó cada paso.

    `scope=last` (por defecto) devuelve **la ejecución que produjo el texto que
    se está leyendo**, que es la pregunta que trae a alguien al panel. Un
    artículo reejecutado tiene varias en la misma tabla, y mezclarlas contaría
    una historia que no ocurrió; `scope=all` las devuelve todas para auditar.
    """
    if scope not in ("last", "all"):
        raise HTTPException(status_code=400, detail="scope debe ser 'last' o 'all'")

    article, pasos = await _articulo_y_pasos(article_id, token_data, project, session)
    ejecuciones = explainability.group_executions(pasos)
    visibles = ejecuciones[-1] if (scope == "last" and ejecuciones) else pasos

    return ArticleExplainResponse(
        article_id=article_id,
        title=article.title,
        executions=len(ejecuciones),
        scope=scope,
        # Que el artículo exista no implica que haya traza: puede ser anterior a
        # T9.1 o estar purgada por retención. La interfaz necesita distinguirlo
        # de «no se ha ejecutado nunca», que se arregla de otra manera.
        available=bool(visibles),
        steps=[AgentRunStepResponse.model_validate(paso) for paso in visibles],
        sources=explainability.aggregate_sources(visibles),
        searches=await _registro_busquedas(article, session),
        totals=explainability.totals_of(visibles),
    )


@router.get("/{article_id}/searches")
async def list_article_searches(
    article_id: UUID,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Registro de búsqueda de literatura del artículo (SPEC-034 / T22.7 / AC6).

    Exige el proyecto activo (`get_project_context`) y que el artículo sea suyo y de
    quien pregunta (o admin), igual que la traza. Solo lectura.
    """
    article, _ = await _articulo_y_pasos(article_id, token_data, project, session)
    return {
        "article_id": str(article_id),
        "schema_version": SEARCH_RECORD_VERSION,
        "searches": await _registro_busquedas(article, session),
    }


@router.post("/{article_id}/stream-ticket")
async def create_stream_ticket(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Issue a short-lived, single-use ticket to authenticate an SSE connection.

    The browser ``EventSource`` API cannot send an ``Authorization`` header, so
    instead of leaking the JWT in the stream query string (T1.4) the client
    exchanges its Bearer token here for an opaque ticket.
    """
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    res = await session.execute(stmt)
    article = res.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden")

    ticket = await issue_ticket(token_data["user_id"], str(article_id), settings.SSE_TICKET_TTL_SECONDS)
    return {"ticket": ticket, "expires_in": settings.SSE_TICKET_TTL_SECONDS}


@router.get("/{article_id}/stream")
async def stream_agent_runs(
    article_id: UUID,
    ticket: str | None = None,
    session: AsyncSession = Depends(get_session)
):
    """SSE endpoint for real-time monitoring of active agent runs.

    Authenticated with a single-use ticket from ``POST /{id}/stream-ticket``;
    the JWT is never placed in the query string (T1.4).
    """
    user_id = await consume_ticket(ticket, str(article_id)) if ticket else None
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid or missing stream ticket")

    # Verify ownership of the article
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    res = await session.execute(stmt)
    article = res.scalars().first()

    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if str(article.author_id) != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    async def event_generator():
        # La suscripción va por el bus: con varios workers, este cliente puede estar
        # conectado a un proceso distinto del que ejecuta el pipeline, y aun así
        # recibe todos los eventos (SPEC-018/T4.3). El `async with` se encarga de
        # darse de baja cuando el cliente se desconecta.
        async with get_bus().subscribe(article_id) as q:
            try:
                while True:
                    event = await q.get()
                    yield f"data: {json.dumps(event)}\n\n"
                    if event.get("type") == "done":
                        break
            except asyncio.CancelledError:
                # client disconnected — re-raise so the generator is properly cancelled
                raise

    return StreamingResponse(event_generator(), media_type="text/event-stream")
