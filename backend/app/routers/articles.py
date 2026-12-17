"""Articles router: CRUD and workflow for articles."""
from uuid import UUID

from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import delete as sa_delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from sqlalchemy.orm import joinedload
from app.models import (
    ArticleModel, ArticleStatus, CreateArticleDTO, UpdateArticleDTO,
    ArticleResponse, ArticleListResponse, UserModel, NotificationModel, UserRole,
    AuthorDTO, ThemeDTO, ScientificFormat, GateReportResponse
)
from app.core.config import settings
from app.core.database import get_session
from app.platform.audit import AuditAction, record_audit
from app.platform import author_tables  # noqa: F401  (registra las tablas del autor como origen de cifras, T34.9)
from app.routers.auth import get_current_user, require_redactor
from app.platform.project_access import get_project_context
from app.platform.project_context import ProjectContext
from app.platform.projects.resolution import slug_for_article, slug_for_project
from pydantic import BaseModel, ConfigDict, Field
from app.models.agent_run import MAX_COMPONENT_NAME, MAX_COMPONENTS, RunComponent


router = APIRouter(prefix="/api/v1/articles", tags=["articles"])


async def resolve_article_theme(session: AsyncSession, article: ArticleModel) -> dict:
    """Resolve the paper theme for an article: project theme → article theme.

    The format preset is the third (widest) layer and is applied inside
    ``build_paper_html``; here we only merge the two stored layers, most
    specific last (SPEC-022/AC2).
    """
    from app.models import ProjectModel
    from app.modules.agents.adapters.paper_layout import resolve_theme

    project_theme = None
    if article.project_id:
        result = await session.execute(
            select(ProjectModel).where(ProjectModel.id == article.project_id)
        )
        project = result.scalars().first()
        project_theme = getattr(project, "theme", None) if project else None

    return resolve_theme(project_theme, getattr(article, "theme", None))


@router.get("", response_model=ArticleListResponse)
async def list_articles(
    status: ArticleStatus | None = None,
    project_id: UUID | None = None,
    skip: int = 0,
    limit: int = 100,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """List articles.

    - admin   → all articles (optionally filtered by project)
    - redactor → all articles (optionally filtered by project)
    - lector  → published articles only (read-only)
    - publico → 403 (use public publications endpoint instead)
    """
    role = token_data.get("role", "redactor")
    if role == UserRole.PUBLICO:
        raise HTTPException(status_code=403, detail="Acceso no permitido")

    stmt = select(ArticleModel)
    if role == UserRole.LECTOR:
        stmt = stmt.where(ArticleModel.status == ArticleStatus.PUBLISHED)
    # admin and redactor see all articles

    if status and role != UserRole.LECTOR:
        stmt = stmt.where(ArticleModel.status == status)

    if project_id is not None:
        stmt = stmt.where(ArticleModel.project_id == project_id)

    count_stmt = stmt
    stmt = stmt.options(joinedload(ArticleModel.author)).offset(skip).limit(limit)
    result = await session.execute(stmt)
    items = result.unique().scalars().all()

    count_result = await session.execute(count_stmt)
    total = len(count_result.scalars().all())

    def _to_response(item: ArticleModel) -> ArticleResponse:
        r = ArticleResponse.model_validate(item)
        r.author_name = item.author.full_name if item.author else None
        return r

    return ArticleListResponse(
        items=[_to_response(item) for item in items],
        total=total,
        page=skip // limit + 1,
        size=limit,
        pages=(total + limit - 1) // limit
    )


@router.post("", response_model=ArticleResponse, status_code=201)
async def create_article(
    req: CreateArticleDTO,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Create a new article (admin and redactor only)."""
    role = token_data.get("role", "redactor")
    if role not in (UserRole.ADMIN, UserRole.REDACTOR):
        raise HTTPException(status_code=403, detail="Sin permisos para crear artículos")

    article = ArticleModel(
        title=req.title,
        body=req.body,
        author_id=UUID(token_data["user_id"]),
        project_id=req.project_id,
    )
    session.add(article)
    await session.commit()
    await session.refresh(article)
    
    return ArticleResponse.model_validate(article)


@router.get("/{article_id}", response_model=ArticleResponse)
async def get_article(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Get an article by ID. Unpublished articles are only visible to admins and their author."""
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    result = await session.execute(stmt)
    article = result.scalars().first()

    if not article:
        raise HTTPException(status_code=404, detail="Article not found")

    role = token_data.get("role", "redactor")
    user_id = token_data.get("user_id")
    is_admin = role == UserRole.ADMIN
    is_redactor = role == UserRole.REDACTOR
    is_owner = str(article.author_id) == user_id
    is_published = article.status == ArticleStatus.PUBLISHED
    is_assigned_reviewer = article.reviewer_id and str(article.reviewer_id) == user_id

    # admins and redactors (internal users) can view any article
    # lectors can view published articles or articles where they are the assigned reviewer
    if not is_admin and not is_redactor and not is_owner and not is_published and not is_assigned_reviewer:
        raise HTTPException(status_code=403, detail="Forbidden")

    return ArticleResponse.model_validate(article)


@router.put("/{article_id}", response_model=ArticleResponse)
async def update_article(
    article_id: UUID,
    req: UpdateArticleDTO,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Update an article (admin or owner redactor only)."""
    role = token_data.get("role", "redactor")
    if role not in (UserRole.ADMIN, UserRole.REDACTOR):
        raise HTTPException(status_code=403, detail="Sin permisos para editar artículos")

    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    result = await session.execute(stmt)
    article = result.scalars().first()
    
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    
    if role != UserRole.ADMIN and str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden")
    
    if req.title is not None:
        article.title = req.title
    if req.body is not None:
        article.body = req.body
    if req.scientific_format is not None:
        article.scientific_format = req.scientific_format
    if req.authors is not None:
        article.authors = [a.model_dump() for a in req.authors]
    if req.abstract is not None:
        article.abstract = req.abstract
    if req.theme is not None:
        # Sanitised on the way in so the stored theme only ever holds allowlisted
        # values — the layout sanitises again on render (defence in depth).
        from app.modules.agents.adapters.paper_layout import sanitize_theme

        article.theme = sanitize_theme(req.theme.model_dump(exclude_none=True))

    session.add(article)
    await session.commit()
    await session.refresh(article)
    
    return ArticleResponse.model_validate(article)


@router.post("/{article_id}/submit", response_model=ArticleResponse)
async def submit_for_review(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Submit article for review (draft â†’ in_review)."""
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    result = await session.execute(stmt)
    article = result.scalars().first()
    
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    
    if str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden")
    
    if article.status != ArticleStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Article not in draft status")
    
    article.status = ArticleStatus.IN_REVIEW
    session.add(article)
    await session.commit()
    await session.refresh(article)
    
    return ArticleResponse.model_validate(article)


async def _publish_through_the_gate(
    session: AsyncSession,
    article: ArticleModel,
    token_data: dict,
    *,
    reevaluate_if_stale: bool,
    allowed_statuses: tuple,
):
    """Camino único de `approve` y `publish` hacia `published` (SPEC-032 AC8, AC10, AC13).

    Los dos endpoints aplican **las mismas reglas** y las dos decisiones pasan por
    `can_publish`; `assign_published` es el único sitio que asigna el estado.
    Devuelve `(decisión, aviso)`; levanta `HTTPException` si no se puede publicar.
    """
    from app.core.config import settings
    from app.modules.agents.domain import pipeline_templates
    from app.platform.publication_gate.approval import approval_denial
    from app.platform.publication_gate.decision import (
        Approval, GateState, assign_published, can_publish, legacy_decision,
    )
    from app.platform.publication_gate.service import (
        evaluate_and_store, is_current, latest_report, text_sha256,
    )

    role = token_data.get("role", "redactor")
    user_id = UUID(token_data["user_id"])
    report = await latest_report(session, article.id)

    # Autoaprobación (AC8/AC18): el interruptor global de desarrollo, o la declaración del
    # proyecto en su plantilla. Solo levanta el 403 del propietario; nada más se relaja.
    paquete = pipeline_templates.package(await slug_for_article(session, article))
    allow_self = settings.PUBLICATION_ALLOW_SELF_APPROVAL or paquete.approval.allow_self_approval

    denial, warning = approval_denial(
        article=article, user_id=user_id, role=role, report=report,
        enforce=settings.PUBLICATION_GATE_ENFORCE,
        allow_self_approval=allow_self,
        admin_self_approval=paquete.approval.admin_self_approval,
    )
    # Quién puede va antes que en qué estado está: no se revela nada a quien no puede.
    if denial is not None and denial.status == 403:
        raise HTTPException(status_code=403, detail=denial.message)
    if article.status not in allowed_statuses:
        raise HTTPException(status_code=409, detail="El artículo no está en un estado que permita publicarlo")

    config = pipeline_templates.package(await slug_for_article(session, article)).gate
    if config is None:
        decision = legacy_decision()
    else:
        # `publish` evalúa el texto actual si no hay informe vigente (AC13).
        if reevaluate_if_stale and (report is None or not is_current(report, article)):
            previo = report
            report, _ = await evaluate_and_store(
                session, article, config, list(previo.sources) if previo else None,
                created_by=user_id,
                review=(previo.criteria or {}).get("review") if previo else None,
            )
            # El informe se conserva aunque la publicación se rechace después: la
            # evaluación ocurrió y es evidencia (AC6), no parte de una publicación.
            await session.commit()
            # El commit suelta el bloqueo de la fila: se vuelve a tomar y se vuelve a
            # comprobar el estado, que pudo cambiar mientras se evaluaba (CHK030).
            await session.refresh(article, with_for_update=True)
            if article.status not in allowed_statuses:
                raise HTTPException(status_code=409, detail="El artículo no está en un estado que permita publicarlo")
            denial, warning = approval_denial(
                article=article, user_id=user_id, role=role, report=report,
                enforce=settings.PUBLICATION_GATE_ENFORCE,
                allow_self_approval=allow_self,
                admin_self_approval=paquete.approval.admin_self_approval,
            )
        if denial is not None:
            raise HTTPException(status_code=denial.status,
                                detail={"code": denial.code, "message": denial.message})
        decision = can_publish(
            review=(report.criteria or {}).get("review") if report else None,
            gate=GateState(passed=bool((report.criteria or {}).get("passed")),
                           current=is_current(report, article)) if report else None,
            approval=Approval(user_id=user_id, current=True),
            enforce=settings.PUBLICATION_GATE_ENFORCE,
        )
        if not decision.allowed:
            raise HTTPException(status_code=409, detail={
                "code": decision.reasons[0], "reasons": list(decision.reasons),
                "message": "No se cumplen las condiciones para publicar",
            })

    assign_published(article, decision)
    article.reviewer_id = user_id
    article.approved_by = user_id
    article.approved_at = article.published_at
    article.approved_text_sha256 = text_sha256(article.body)
    # Quien aprueba es quien lanzó el pipeline: queda dicho, no se deduce después (AC18).
    article.self_approved = article.author_id == user_id
    return decision, warning


@router.post("/{article_id}/approve", response_model=ArticleResponse)
async def approve_article(
    article_id: UUID,
    request: Request,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Aprobación humana explícita (in_review → published). SPEC-032/AC8.

    Solo el revisor asignado o un administrador, y nunca el propietario del
    artículo salvo autoaprobación de desarrollo. Exige autor responsable declarado
    y un informe de compuerta vigente y sin bloqueantes. Registra quién, cuándo y
    qué texto (huella) se aprobó.
    """
    # `FOR UPDATE`: dos aprobaciones simultáneas no pueden leer `in_review` a la vez;
    # la segunda espera, ve `published` y recibe 409 (SPEC-032 CHK030). SQLite lo ignora.
    stmt = select(ArticleModel).where(ArticleModel.id == article_id).with_for_update()
    result = await session.execute(stmt)
    article = result.scalars().first()

    if not article:
        raise HTTPException(status_code=404, detail="Article not found")

    decision, warning = await _publish_through_the_gate(
        session, article, token_data,
        reevaluate_if_stale=False, allowed_statuses=(ArticleStatus.IN_REVIEW,),
    )

    session.add(article)
    await record_audit(
        session,
        action=AuditAction.ARTICLE_APPROVED,
        actor=token_data,
        target_type="article",
        target_id=article.id,
        request=request,
        detail={
            "decision": "approved",
            "text_sha256": article.approved_text_sha256,
            "self_approved": bool(article.self_approved),
            # Con la compuerta en modo aviso, queda constancia de qué no se cumplía.
            "gate_warning": warning.code if warning else None,
            "gate_warnings": list(decision.warnings),
        },
    )

    # Mark the reviewer's assignment notification as read
    notif_stmt = select(NotificationModel).where(
        NotificationModel.article_id == article_id,
        NotificationModel.user_id == UUID(token_data["user_id"]),
        NotificationModel.read == False  # noqa: E712
    )
    notif_res = await session.execute(notif_stmt)
    for n in notif_res.scalars().all():
        n.read = True
        session.add(n)

    # Notify the author
    notification = NotificationModel(
        user_id=article.author_id,
        article_id=article.id,
        title="Artículo aprobado y publicado",
        message=f"Tu artículo '{article.title}' ha sido aprobado y publicado."
    )
    session.add(notification)

    await session.commit()
    await session.refresh(article)
    
    return ArticleResponse.model_validate(article)


@router.post("/{article_id}/publish", response_model=ArticleResponse)
async def publish_article_direct(
    article_id: UUID,
    request: Request,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Publica un artículo sin pasar por `in_review` (SPEC-032/AC13).

    Aplica **las mismas reglas que `approve`** —revisor asignado o admin, nunca el
    propietario, autor responsable, compuerta sobre el texto actual— y consulta
    `can_publish`. Si no hay informe vigente, evalúa la compuerta primero.
    """
    stmt = select(ArticleModel).where(ArticleModel.id == article_id).with_for_update()
    result = await session.execute(stmt)
    article = result.scalars().first()

    if not article:
        raise HTTPException(status_code=404, detail="Article not found")

    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")

    decision, warning = await _publish_through_the_gate(
        session, article, token_data,
        reevaluate_if_stale=True,
        allowed_statuses=(ArticleStatus.DRAFT, ArticleStatus.IN_REVIEW, ArticleStatus.APPROVED),
    )
    session.add(article)

    # Notify the author if different from the publisher
    if article.author_id != UUID(token_data["user_id"]):
        notification = NotificationModel(
            user_id=article.author_id,
            article_id=article.id,
            title="Artículo publicado",
            message=f"Tu artículo '{article.title}' ha sido publicado.",
        )
        session.add(notification)

    # En la misma transacción que la publicación: si el commit falla, no queda
    # constancia de una publicación que no ocurrió.
    await record_audit(
        session,
        action=AuditAction.ARTICLE_PUBLISHED,
        actor=token_data,
        target_type="article",
        target_id=article.id,
        request=request,
        detail={"title": article.title, "author_id": str(article.author_id),
                "text_sha256": article.approved_text_sha256,
                "gate_warnings": list(decision.warnings)},
    )
    await session.commit()
    await session.refresh(article)
    return ArticleResponse.model_validate(article)


async def _load_for_gate(session: AsyncSession, article_id: UUID, token_data: dict) -> ArticleModel:
    """El artículo, si quien pregunta es su autor, el revisor asignado o un administrador."""
    result = await session.execute(select(ArticleModel).where(ArticleModel.id == article_id))
    article = result.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    user_id = UUID(token_data["user_id"])
    allowed = (
        token_data.get("role") == UserRole.ADMIN
        or article.author_id == user_id
        or article.reviewer_id == user_id
    )
    if not allowed:
        raise HTTPException(status_code=403, detail="Forbidden")
    return article


#: Aviso del informe de compuerta cuando aprobó quien lanzó el pipeline (SPEC-032/AC18).
SELF_APPROVED_NOTICE = "Aprobado por quien lanzó el pipeline: sin revisión independiente"


def _gate_payload(report, article: ArticleModel) -> dict:
    from app.platform.publication_gate.service import is_current

    if report is None:
        # Los artículos anteriores a la compuerta no tienen informe (SPEC-032/AC6).
        return {"report": None, "current": False}
    payload = {
        "report": GateReportResponse.model_validate(report).model_dump(mode="json"),
        "current": is_current(report, article),
    }
    # AC18: una aprobación dada por quien lanzó el pipeline no es una revisión independiente.
    if article.approved_by is not None and article.self_approved:
        payload["self_approved"] = True
        payload["notice"] = SELF_APPROVED_NOTICE
    return payload


@router.get("/{article_id}/gate-report")
async def get_gate_report(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Último informe de la compuerta y si describe el texto actual (autor, revisor asignado o admin)."""
    from app.platform.publication_gate.service import latest_report

    article = await _load_for_gate(session, article_id, token_data)
    return _gate_payload(await latest_report(session, article.id), article)


@router.post("/{article_id}/gate-report")
async def reevaluate_gate_report(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Reevalúa el texto actual y guarda un informe nuevo (no sobrescribe el anterior).

    El informe lo escribe siempre el backend: este endpoint no recibe ninguno.
    Las fuentes salen del último informe; sin informe previo no hay fuentes
    estructuradas y el criterio de referencias queda `not_verified`.
    """
    from app.modules.agents.domain import pipeline_templates
    from app.platform.publication_gate.service import evaluate_and_store, latest_report

    article = await _load_for_gate(session, article_id, token_data)
    config = pipeline_templates.package(await slug_for_article(session, article)).gate
    if config is None:
        raise HTTPException(status_code=404, detail="El proyecto no declara una compuerta de publicación")
    previo = await latest_report(session, article.id)
    row, _ = await evaluate_and_store(
        session, article, config, list(previo.sources) if previo else None,
        created_by=UUID(token_data["user_id"]),
    )
    await session.commit()
    await session.refresh(row)
    return _gate_payload(row, article)


async def _article_in_project(
    session: AsyncSession, article_id: UUID, token_data: dict, project: ProjectContext
) -> ArticleModel:
    """Como `_load_for_gate`, y además el artículo debe ser del proyecto activo.

    Un artículo de otro proyecto responde 404 (no confirma que exista).
    """
    article = await _load_for_gate(session, article_id, token_data)
    if article.project_id != project.project_id:
        raise HTTPException(status_code=404, detail="Article not found")
    return article


@router.get("/{article_id}/citations")
async def get_article_citations(
    article_id: UUID,
    project: ProjectContext = Depends(get_project_context),
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Mapa de citas vigente del artículo (SPEC-035/AC6): estado, extracto, documento/página.

    Es el de la huella del cuerpo actual; si el texto cambió desde que se guardó, o
    nadie lo ha guardado aún, la lista viene vacía.
    """
    from app.models.citation_link import CitationLinkResponse
    from app.platform.citations import current_citation_map

    article = await _article_in_project(session, article_id, token_data, project)
    links = await current_citation_map(session, article)
    return {"citations": [CitationLinkResponse.model_validate(l).model_dump(mode="json") for l in links]}


@router.post("/{article_id}/citations/{link_id}/confirm")
async def confirm_article_citation(
    article_id: UUID,
    link_id: UUID,
    project: ProjectContext = Depends(get_project_context),
    token_data=Depends(require_redactor),
    session: AsyncSession = Depends(get_session),
):
    """El autor (o un administrador) confirma a mano una cita: registra quién y cuándo.

    No cambia el `status` automático. Solo sobre una cita del mapa vigente.
    """
    from app.models.citation_link import CitationLinkResponse
    from app.platform.citations import confirm_citation, current_citation_map

    article = await _article_in_project(session, article_id, token_data, project)
    user_id = UUID(token_data["user_id"])
    if token_data.get("role") != UserRole.ADMIN and article.author_id != user_id:
        raise HTTPException(status_code=403, detail="Solo el autor puede confirmar una cita")
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="Un artículo publicado no se modifica")
    vigentes = {l.id for l in await current_citation_map(session, article)}
    if link_id not in vigentes:
        raise HTTPException(status_code=404, detail="No existe esa cita en el texto actual")
    link = await confirm_citation(session, link_id, user_id)
    await session.commit()
    await session.refresh(link)
    return CitationLinkResponse.model_validate(link).model_dump(mode="json")


class SourceDoiDTO(BaseModel):
    doi: str


@router.put("/{article_id}/gate-report/sources/{index}")
async def set_source_doi(
    article_id: UUID,
    index: int,
    body: SourceDoiDTO,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Aporta a mano el DOI de una referencia (`index` es el del informe, desde 1) y reevalúa.

    El DOI no se da por bueno: la compuerta lo resuelve contra Crossref/OpenAlex y
    exige que título, autores y año coincidan (SPEC-032/AC3), así que aportarlo no
    abre ninguna excepción. Autor, revisor asignado o administrador; un artículo
    publicado no se toca.
    """
    from app.modules.agents.domain import pipeline_templates
    from app.platform.publication_gate.reference_resolver import normalize_doi
    from app.platform.publication_gate.references import is_citable
    from app.platform.publication_gate.service import evaluate_and_store, latest_report

    article = await _load_for_gate(session, article_id, token_data)
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="Un artículo publicado no se modifica")
    config = pipeline_templates.package(await slug_for_article(session, article)).gate
    if config is None:
        raise HTTPException(status_code=404, detail="El proyecto no declara una compuerta de publicación")
    doi = normalize_doi(body.doi)
    if not doi.startswith("10.") or "/" not in doi:
        raise HTTPException(status_code=422, detail="El DOI debe tener la forma 10.xxxx/…")
    previo = await latest_report(session, article.id)
    fuentes = [dict(s) for s in (previo.sources if previo else [])]
    citables = [i for i, s in enumerate(fuentes) if is_citable(s)]
    if not 1 <= index <= len(citables):
        raise HTTPException(status_code=404, detail="No existe esa referencia en el informe")
    fuentes[citables[index - 1]]["doi"] = doi
    row, _ = await evaluate_and_store(
        session, article, config, fuentes, created_by=UUID(token_data["user_id"]),
    )
    await session.commit()
    await session.refresh(row)
    return _gate_payload(row, article)


class ResponsibleAuthorDTO(BaseModel):
    user_id: UUID


@router.put("/{article_id}/responsible-author", response_model=ArticleResponse)
async def declare_responsible_author(
    article_id: UUID,
    body: ResponsibleAuthorDTO,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Declara al autor humano responsable (FW V13). Autor del artículo o admin.

    Sin él no se puede aprobar (SPEC-032/AC8). Los agentes no son usuarios, así
    que quien figure aquí es siempre una persona con cuenta activa.
    """
    result = await session.execute(select(ArticleModel).where(ArticleModel.id == article_id))
    article = result.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if token_data.get("role") != UserRole.ADMIN and str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden")
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")

    user = (await session.execute(select(UserModel).where(UserModel.id == body.user_id))).scalars().first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=422, detail="El autor responsable debe ser un usuario activo")
    article.responsible_author_id = user.id
    session.add(article)
    await session.commit()
    await session.refresh(article)
    return ArticleResponse.model_validate(article)


@router.post("/{article_id}/reject", response_model=ArticleResponse)
async def reject_article(
    article_id: UUID,
    comment: str,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Reject article (in_review | requires_human_review → rejected). Admin or the assigned reviewer."""
    role = token_data.get("role", "redactor")
    current_user_id = UUID(token_data["user_id"])

    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    result = await session.execute(stmt)
    article = result.scalars().first()

    if not article:
        raise HTTPException(status_code=404, detail="Article not found")

    is_assigned_reviewer = article.reviewer_id == current_user_id
    if role != UserRole.ADMIN and not is_assigned_reviewer:
        raise HTTPException(status_code=403, detail="Solo el administrador o el revisor asignado puede rechazar artículos")

    if article.status not in (ArticleStatus.IN_REVIEW, ArticleStatus.REQUIRES_HUMAN_REVIEW):
        raise HTTPException(status_code=409, detail="Article not under review")
    
    article.status = ArticleStatus.REJECTED
    article.rejection_comment = comment
    article.reviewer_id = UUID(token_data["user_id"])
    
    session.add(article)

    # Mark the reviewer's assignment notification as read
    notif_stmt = select(NotificationModel).where(
        NotificationModel.article_id == article_id,
        NotificationModel.user_id == UUID(token_data["user_id"]),
        NotificationModel.read == False  # noqa: E712
    )
    notif_res = await session.execute(notif_stmt)
    for n in notif_res.scalars().all():
        n.read = True
        session.add(n)

    # Notify the author
    notification = NotificationModel(
        user_id=article.author_id,
        article_id=article.id,
        title="Artículo rechazado",
        message=f"Tu artículo '{article.title}' ha sido rechazado. Comentario: {comment}"
    )
    session.add(notification)

    await session.commit()
    await session.refresh(article)
    
    return ArticleResponse.model_validate(article)


@router.delete("/{article_id}", status_code=204)
async def delete_article(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Delete an article (author only)."""
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    result = await session.execute(stmt)
    article = result.scalars().first()

    if not article:
        raise HTTPException(status_code=404, detail="Article not found")

    if str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden")

    await session.delete(article)
    await session.commit()


class AssignReviewerDTO(BaseModel):
    # Accepts email address or full name (e.g. "Juan García" or "juan@example.com")
    reviewer_identifier: str


@router.post("/{article_id}/assign-reviewer", response_model=ArticleResponse)
async def assign_reviewer(
    article_id: UUID,
    req: AssignReviewerDTO,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Assign a reviewer to the article and set status to IN_REVIEW.

    ``reviewer_identifier`` can be the reviewer's email address or full name.
    """
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    res = await session.execute(stmt)
    article = res.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")

    if str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden: Only the author can assign a reviewer")

    identifier = req.reviewer_identifier.strip()

    # Try email first, then full_name
    res_user = await session.execute(select(UserModel).where(UserModel.email == identifier))
    reviewer = res_user.scalars().first()
    if not reviewer:
        res_user = await session.execute(select(UserModel).where(UserModel.full_name == identifier))
        reviewer = res_user.scalars().first()
    if not reviewer:
        raise HTTPException(status_code=404, detail="Reviewer not found (tried email and full name)")

    article.reviewer_id = reviewer.id
    article.status = ArticleStatus.IN_REVIEW
    session.add(article)

    # Create an in-app notification
    notification = NotificationModel(
        user_id=reviewer.id,
        article_id=article.id,
        title="Nueva revisión asignada",
        message=f"Has sido asignado como revisor para el artículo '{article.title}'."
    )
    session.add(notification)

    await session.commit()
    await session.refresh(article)
    return ArticleResponse.model_validate(article)


async def _load_viewable_article(session: AsyncSession, article_id: UUID, token_data) -> ArticleModel:
    """Load an article applying the visibility rule of ``GET /{id}/paper``.

    Shared by the paper view and the LaTeX/BibTeX downloads so both answer the
    same 404/403 to the same person.
    """
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    result = await session.execute(stmt)
    article = result.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")

    role = token_data.get("role", "redactor")
    user_id = token_data.get("user_id")
    is_admin = role == UserRole.ADMIN
    is_redactor = role == UserRole.REDACTOR
    is_owner = str(article.author_id) == user_id
    is_published = article.status == ArticleStatus.PUBLISHED
    is_assigned_reviewer = article.reviewer_id and str(article.reviewer_id) == user_id
    if not is_admin and not is_redactor and not is_owner and not is_published and not is_assigned_reviewer:
        raise HTTPException(status_code=403, detail="Forbidden")
    return article


@router.get("/{article_id}/paper", response_class=HTMLResponse)
async def get_article_paper(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Return the printable paper-layout HTML for an article.

    Serves the stored ``paper_html`` produced by the Publicador. If it is empty
    (e.g. the article was never run through the Publicador), the layout is built
    on the fly so the paper view always works. Visibility matches get_article.
    """
    article = await _load_viewable_article(session, article_id, token_data)

    paper_html = article.paper_html or ""
    if not paper_html.strip():
        from app.modules.agents.adapters.paper_layout import build_paper_html
        from app.platform.assets import make_project_resolver
        from app.platform.manuscript_metadata import system_date

        fmt = (article.scientific_format.value if article.scientific_format else None) or "apa"
        paper_html = build_paper_html(
            title=article.title or "",
            authors=article.authors or [],
            abstract=article.abstract or "",
            body_markdown=article.body or "",
            scientific_format=fmt,
            date=system_date(article.created_at),
            theme=await resolve_article_theme(session, article),
            asset_resolver=make_project_resolver(str(article.project_id or "")),
        )

    return HTMLResponse(content=paper_html)


# --------------------------------------------------------------------------- #
# LaTeX / BibTeX export (SPEC-044 / T32.7, AC8). Generated on demand, never stored.
# --------------------------------------------------------------------------- #

def _declared_formats(slug: str | None = None) -> tuple:
    return tuple(_output_config(slug).formats)


def _download_name(title: str, ext: str, draft: bool = False) -> str:
    """ASCII-only file name from the title: no quotes, CR/LF or path separators can survive."""
    import re
    import unicodedata

    base = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^A-Za-z0-9]+", "-", base).strip("-").lower()[:60].strip("-")
    from app.platform.publication_gate.export_mode import DRAFT_SUFFIX
    return f"{base or 'articulo'}{DRAFT_SUFFIX if draft else ''}.{ext}"


async def _export_mode(session: AsyncSession, article: ArticleModel):
    """``final`` o ``draft`` para este artículo (SPEC-039 / AC4): el estado y la compuerta deciden,
    nunca el cliente. Reutilizable por todos los exportadores."""
    from app.modules.agents.domain import pipeline_templates
    from app.platform.publication_gate.decision import GateState
    from app.platform.publication_gate.export_mode import decide_export_mode
    from app.platform.publication_gate.service import is_current, latest_report

    gate_required = pipeline_templates.package(await slug_for_article(session, article)).gate is not None
    report = await latest_report(session, article.id) if gate_required else None
    gate = (GateState(passed=bool((report.criteria or {}).get("passed")),
                      current=is_current(report, article)) if report else None)
    return decide_export_mode(status=article.status, gate_required=gate_required, gate=gate)


def _output_config(slug: str | None = None):
    """``output:`` de la plantilla del proyecto del artículo (T27.6c); sin ``slug``, la de Publicaciones."""
    from app.modules.agents.domain import pipeline_templates
    return pipeline_templates.package(slug).output


def _resolve_template(name: str | None, fmt_needed: str = "latex", slug: str | None = None):
    """La plantilla (``TemplateEntry``) que pide ``?template=<id>`` (SPEC-039 / T27.4, AC6).

    ``None`` -> la del proyecto (``output.template``). Un id desconocido, mal formado o que no soporta
    el formato pedido -> 422. El valor solo se **compara** con los ids del catalogo ya cargado y
    validado al arrancar: nunca forma una ruta ni toca el filesystem, y no se devuelve en el error."""
    import re

    out = _output_config(slug)
    if name is None or name == "":
        entry = out.default
    else:
        entry = out.get(name) if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", name) else None
        if entry is None:
            raise HTTPException(status_code=422, detail={
                "code": "unknown_template",
                "message": "Plantilla desconocida para este proyecto",
                "available": [t.id for t in out.available()],
            })
    if fmt_needed in ("latex", "pdf") and fmt_needed not in entry.formats:
        raise HTTPException(status_code=422, detail={
            "code": "template_format_unsupported",
            "message": f"La plantilla '{entry.id}' no soporta el formato '{fmt_needed}'",
            "available": [t.id for t in out.available() if fmt_needed in t.formats],
        })
    return entry


def _templates_info(slug: str | None = None) -> list:
    """Plantillas del proyecto para ``/exports``: id, nombre, licencia y formatos; las oficiales que
    solo se enlazan van aparte (``official``), sin ser elegibles."""
    out = _output_config(slug)
    default = out.default.id
    return [{"id": t.id, "name": t.name, "license": t.license, "source": t.source,
             "formats": list(t.formats), "default": t.id == default} for t in out.available()]


def _official_templates_info(slug: str | None = None) -> list:
    return [{"id": t.id, "name": t.name, "official_url": t.official_url, "license": t.license}
            for t in _output_config(slug).templates if not t.selectable]


async def _export_authors(session: AsyncSession, article: ArticleModel) -> list:
    """Autores a imprimir: los registrados en el articulo; si no hay, la persona que lo creo.

    ``article.author_id`` es un hecho del registro (no lo escribe el modelo), asi que no se inventa
    nada: solo evita un ``\author{}`` vacio en el recorrido de una sola persona (T742)."""
    from app.models import UserModel
    from app.platform.manuscript_metadata import system_authors

    registered = system_authors(article.authors)
    if registered:
        return registered
    user = await session.get(UserModel, article.author_id) if article.author_id else None
    name = ((user.full_name if user else "") or "").strip()
    return [{"name": name}] if name else []


async def _article_language(session: AsyncSession, article: ArticleModel):
    """Idioma del texto del articulo (T767), o ``None`` si no se puede saber.

    El articulo no guarda idioma: el que manda es el ``output_language`` del perfil del Redactor del
    proyecto, que es en lo que se escribio el borrador. Sin proyecto o sin perfil, ``None`` y el
    exportador aplica su valor por defecto documentado (``es``)."""
    from app.models.agent_profile import AgentProfileModel

    if not article.project_id:
        return None
    row = await session.execute(
        select(AgentProfileModel.output_language)
        .where(AgentProfileModel.project_id == article.project_id, AgentProfileModel.slug == "redactor"))
    lang = row.scalars().first()
    return lang if isinstance(lang, str) else None


async def _latex_export(session: AsyncSession, article: ArticleModel, fmt_needed: str = "latex",
                        draft: bool = False, template=None):
    """Build the ``.tex``/``.bib`` pair from the article's final text. No LLM, no network.

    ``fmt_needed`` is the ``output.formats`` entry that authorizes the request: ``latex`` for the
    sources, ``pdf`` for the compiled file (which is built from the same export).

    ``draft`` is only the client's *consent* to receive a draft (``?draft=true``); it can never
    produce a final: an article that is not final gets 409 without it and a watermarked draft
    with it (SPEC-039 / AC4). Returns ``(export, mode)``."""
    from app.modules.agents.adapters.paper_latex import build_latex_export
    from app.modules.agents.domain import pipeline_templates
    from app.platform.assets import make_project_resolver
    from app.platform.manuscript_metadata import system_authors, system_date
    from app.platform.publication_gate.service import latest_report

    slug = await slug_for_article(session, article)
    # `preview`: la vista previa en pantalla tiene su propia autorizacion (`preview_article_pdf`).
    if fmt_needed != "preview" and fmt_needed not in _declared_formats(slug):
        raise HTTPException(status_code=404, detail=("Este proyecto no declara la exportación a LaTeX (output.formats)" if fmt_needed == "latex"
                    else f"Este proyecto no declara la exportación '{fmt_needed}' (output.formats)"))
    if not (article.body or "").strip():
        raise HTTPException(status_code=422, detail="El artículo no tiene texto que exportar")

    # ``template``: la ``TemplateEntry`` ya resuelta por el handler (``_resolve_template``) o ``None``
    # -> la del proyecto. Los formatos que no usan plantilla (docx) ignoran el catalogo.
    entry = template if template is not None else _output_config(slug).default

    mode = await _export_mode(session, article)
    if mode.draft and not draft:
        raise HTTPException(status_code=409, detail={
            "code": "draft_only", "reasons": list(mode.reasons),
            "message": ("Solo se puede descargar como borrador (?draft=true), con marca de agua: "
                        + mode.explain()),
        })

    # Same sources the publication gate evaluated: the .bib has one entry per printed reference.
    report = await latest_report(session, article.id)
    fmt = (article.scientific_format.value if article.scientific_format else None) or "apa"
    return build_latex_export(
        language=await _article_language(session, article),
        draft=mode.draft,
        title=article.title or "",
        authors=await _export_authors(session, article),
        abstract=article.abstract or "",
        body_markdown=article.body or "",
        scientific_format=fmt,
        sources=list(report.sources) if report and report.sources else [],
        asset_resolver=make_project_resolver(str(article.project_id or "")),
        date=system_date(article.created_at),
        template=entry,
        unverified_indexes=_unverified_indexes(report),
        theme=_export_theme(article, fmt),
    ), mode


def _export_theme(article, fmt: str) -> dict:
    """El estilo guardado del articulo; sin columnas elegidas, las propias del formato de cita."""
    from app.modules.agents.adapters.paper_layout import _FORMAT_STYLE, sanitize_theme

    theme = sanitize_theme(getattr(article, "theme", None))
    theme.setdefault("columns", _FORMAT_STYLE.get(fmt, {}).get("columns", 1))
    return theme


def _unverified_indexes(report) -> set:
    """Posiciones (entre las fuentes citables, base 1) que NO resolvio ``reference_existence``.

    "Biblioteca verificada" (SPEC-039 / T27.2) = las fuentes que la compuerta resolvio contra
    Crossref/OpenAlex/DataCite. El criterio solo guarda como evidencia las que no pasaron; si el
    informe no trae el criterio (no se evaluo), nada esta verificado: falla cerrada (ADR-0011)."""
    from app.platform.publication_gate.references import is_citable
    sources = list(report.sources) if report and report.sources else []
    total = sum(1 for s in sources if is_citable(s))
    criterion = next((c for c in ((getattr(report, "criteria", None) or {}).get("criteria") or [])
                      if c.get("criterion") == "reference_existence"), None)
    if criterion is None:
        return set(range(1, total + 1))
    bad = {int(e["index"]) for e in (criterion.get("evidence") or []) if "index" in e}
    if criterion.get("status") != "passed" and not bad:
        return set(range(1, total + 1))   # no paso y no dice cuales: ninguna se da por verificada
    return bad


def _export_version(article: ArticleModel, template=None, slug: str | None = None,
                    authors: list | None = None) -> tuple:
    """``(hash de version, plantilla)`` del articulo: una sola identidad para el .zip y el .docx.

    ``template`` es la ``TemplateEntry`` elegida (``None`` -> la del proyecto). El hash lleva su
    ``identity`` (id + sha256 del contenido si es del catalogo): cambiar el preambulo cambia la version;
    para ``generic`` es el id de siempre, asi que el hash de T27.1 no se mueve."""
    from app.modules.agents.adapters.latex_package import version_hash
    from app.modules.agents.domain import pipeline_templates
    from app.platform.manuscript_metadata import system_authors

    fmt = (article.scientific_format.value if article.scientific_format else None) or "apa"
    entry = template if template is not None else _output_config(slug).default
    return version_hash(title=article.title or "", abstract=article.abstract or "",
                        body=article.body or "",
                        authors=authors if authors is not None else system_authors(article.authors),
                        scientific_format=fmt, template=entry.identity), entry.id


def _download(content: str, media_type: str, filename: str, extra: dict | None = None) -> Response:
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    headers.update(extra or {})
    return Response(content=content, media_type=f"{media_type}; charset=utf-8", headers=headers)


@router.get("/{article_id}/exports")
async def get_article_exports(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Downloads available for this article, from its project's ``output.formats``.

    ``figures`` is how many images the ``.tex`` references under ``figures/`` and
    that the two downloads do NOT deliver: the UI warns about them.
    """
    article = await _load_viewable_article(session, article_id, token_data)
    slug = await slug_for_article(session, article)
    declared = _declared_formats(slug)
    if not ({"latex", "pdf", "docx"} & set(declared)) or not (article.body or "").strip():
        return {"formats": [], "figures": 0}
    # `mode` (SPEC-039 / AC4): `final` or `draft`, so the UI does not have to guess. In `draft`
    # the downloads need `?draft=true` and carry the «BORRADOR» watermark; `reasons` says why.
    mode = await _export_mode(session, article)
    marks = {"mode": mode.mode, "reasons": list(mode.reasons)}
    if "latex" not in declared:
        # No `latex`: no .tex/.bib downloads. Only the compiled file (`pdf`) and/or the `.docx`.
        formats = ["docx"] if "docx" in declared else []
        out: dict = {"formats": formats, "figures": 0, **marks, "templates": [], "official_templates": []}
        if "pdf" in declared:
            from app.platform.latex_compile import engine_status
            status = engine_status()
            if status.available:
                formats.append("pdf")
            out["pdf"] = {"available": status.available, "reason": status.reason}
        if "docx" in declared:
            export, _mode = await _latex_export(session, article, fmt_needed="docx", draft=True)
            out["figures"] = len(export.figures)
        return out
    export, _mode = await _latex_export(session, article, draft=True)
    # `zip` (SPEC-039 / T27.1) se deriva de `latex`: no es un formato nuevo del esquema `output:`.
    info = {"formats": ["tex", "bib", "csl", "zip"], "figures": len(export.figures), **marks,
            "templates": _templates_info(slug), "official_templates": _official_templates_info(slug)}
    if "docx" in declared:
        # `docx` (T27.3) es un formato propio de `output.formats`; sin figuras (limite documentado).
        info["formats"].append("docx")
    if "pdf" in declared:
        # The PDF is compiled on demand and never stored: this only says whether this deployment
        # has the engine. Without it the .tex/.bib downloads are unaffected (SPEC-044 / AC13).
        from app.platform.latex_compile import engine_status
        status = engine_status()
        info["pdf"] = {"available": status.available, "reason": status.reason}
        if status.available:
            info["formats"].append("pdf")
    return info


@router.get("/{article_id}/paper.tex")
async def get_article_paper_tex(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    draft: Annotated[bool, Query(description="Acepta recibir un BORRADOR con marca de agua")] = False,
    template: Annotated[str | None, Query(description="Id de plantilla del catalogo del proyecto (``GET /exports``)")] = None,
):
    """Download the LaTeX source. Visibility matches ``GET /{id}/paper``.

    Only an approved article with a clean gate is exported as final; any other needs
    ``?draft=true`` (watermarked, ``-borrador`` file name) or gets 409 (SPEC-039 / AC4)."""
    article = await _load_viewable_article(session, article_id, token_data)
    entry = _resolve_template(template, "latex", await slug_for_article(session, article))
    export, mode = await _latex_export(session, article, draft=draft, template=entry)
    extra = {"X-Latex-Figures-Omitted": str(len(export.figures))} if export.figures else None
    return _download(export.tex, "text/x-tex", _download_name(article.title, "tex", mode.draft), extra)


@router.get("/{article_id}/paper.bib")
async def get_article_paper_bib(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    draft: Annotated[bool, Query(description="Acepta recibir un BORRADOR con marca de agua")] = False,
):
    """Download the BibTeX file. Visibility matches ``GET /{id}/paper``. Same draft rule as ``paper.tex``."""
    article = await _load_viewable_article(session, article_id, token_data)
    export, _mode = await _latex_export(session, article, draft=draft)
    # The .tex says \bibliography{references}: the file must be called that to compile as-is.
    return _download(export.bib, "application/x-bibtex", f"{export.bib_name}.bib")


@router.get("/{article_id}/paper.csl.json")
async def get_article_paper_csl(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    draft: Annotated[bool, Query(description="Acepta recibir un BORRADOR con marca de agua")] = False,
):
    """Download the verified library as CSL JSON (SPEC-039 / T27.2). Same source as ``paper.bib``
    (``LatexExport.references``), same draft rule (``_export_mode``), authorized by ``latex``."""
    from app.modules.agents.adapters.csl_json import references_to_csl
    article = await _load_viewable_article(session, article_id, token_data)
    export, mode = await _latex_export(session, article, draft=draft)
    return _download(references_to_csl(export.references, draft=mode.draft), "application/vnd.citationstyles.csl+json",
                     f"{export.bib_name}.csl.json",
                     {"X-Export-Omitted-References": str(len(export.omitted))})


@router.get("/{article_id}/paper.zip")
async def get_article_paper_zip(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    draft: Annotated[bool, Query(description="Acepta recibir un BORRADOR con marca de agua")] = False,
    template: Annotated[str | None, Query(description="Id de plantilla del catalogo del proyecto (``GET /exports``)")] = None,
):
    """Download the reproducible ``.zip`` (SPEC-039 / T27.1): ``main.tex``, ``references.bib``,
    ``figures/`` and a ``MANIFEST.json`` with the version hash. Built on demand, never stored.

    Authorized by ``output.formats: [latex]`` (the package is the same export, packed). Same
    draft rule as ``paper.tex`` (one check, ``_export_mode``): a non-final article needs
    ``?draft=true`` (409 otherwise) and is named ``-borrador``. Same bytes for the same version."""
    from app.modules.agents.adapters.latex_package import PackageError, build_zip

    article = await _load_viewable_article(session, article_id, token_data)
    entry = _resolve_template(template, "latex", await slug_for_article(session, article))
    export, mode = await _latex_export(session, article, draft=draft, template=entry)
    version, template_id = _export_version(article, entry, await slug_for_article(session, article),
                                           authors=await _export_authors(session, article))
    # La licencia y la procedencia solo se declaran para plantillas del catalogo: el manifiesto de
    # `generic` no cambia (T27.1, AC3).
    extra = {} if entry.builtin else {"template_license": entry.license, "template_source": entry.source}
    try:
        data = build_zip(export, version=version, template=template_id, draft=mode.draft, extra=extra)
    except PackageError as exc:
        raise HTTPException(status_code=422, detail=f"No se pudo empaquetar: {exc}")
    return Response(content=data, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{_download_name(article.title, "zip", mode.draft)}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Export-Version": version,
    })


@router.get("/{article_id}/paper.docx")
async def get_article_paper_docx(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    draft: Annotated[bool, Query(description="Acepta recibir un BORRADOR con marca visible")] = False,
):
    """Download the manuscript as ``.docx`` (SPEC-039 / T27.3): IMRaD headings as Word styles,
    citations and the reference list in the article's citation style. Built on demand, never stored.

    Authorized by its own ``output.formats: [docx]`` (it does not depend on LaTeX). Same draft rule
    as every other download (one check, ``_export_mode``): a non-final article needs ``?draft=true``
    (409 otherwise), gets a «BORRADOR» banner and page header and a ``-borrador`` file name. Same
    bytes for the same version; the version hash goes in ``X-Export-Version`` and ``docProps``."""
    from app.modules.agents.adapters.docx_export import MEDIA_TYPE, build_docx
    from app.platform.manuscript_metadata import system_authors, system_date

    article = await _load_viewable_article(session, article_id, token_data)
    export, mode = await _latex_export(session, article, fmt_needed="docx", draft=draft)
    authors = await _export_authors(session, article)
    version, template = _export_version(article, slug=await slug_for_article(session, article),
                                        authors=authors)
    fmt = (article.scientific_format.value if article.scientific_format else None) or "apa"
    data = build_docx(export, title=article.title or "", authors=authors,
                      abstract=article.abstract or "", body_markdown=article.body or "",
                      scientific_format=fmt, date=system_date(article.created_at), version=version,
                      template=template, draft=mode.draft)
    return Response(content=data, media_type=MEDIA_TYPE, headers={
        "Content-Disposition": f'attachment; filename="{_download_name(article.title, "docx", mode.draft)}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Export-Version": version,
        "X-Export-Omitted-References": str(len(export.omitted)),
        # Las figuras no van en el .docx (limite documentado): se avisa en vez de omitirlas en silencio.
        "X-Docx-Figures-Omitted": str(len(export.figures)),
    })


@router.get("/{article_id}/paper.pdf")
async def get_article_paper_pdf(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    draft: Annotated[bool, Query(description="Acepta recibir un BORRADOR con marca de agua")] = False,
    template: Annotated[str | None, Query(description="Id de plantilla del catalogo del proyecto (``GET /exports``)")] = None,
):
    """Compile the LaTeX export to PDF in a sandbox (SPEC-044 / T32.6, ADR-0014).

    Same access control as ``paper.tex``. Generated on demand, never stored. 404: the project does
    not declare ``pdf``; 503: no TeX engine here, or too many compilations running; 422: the engine
    rejected the document; 504: it exceeded the time limit. In every failure the .tex stays
    downloadable and nothing is reported as generated. A non-final article needs ``?draft=true``
    (409 otherwise) and the PDF inherits the «BORRADOR» watermark of the .tex (SPEC-039 / AC4)."""
    article = await _load_viewable_article(session, article_id, token_data)
    entry = _resolve_template(template, "pdf", await slug_for_article(session, article))
    export, mode = await _latex_export(session, article, fmt_needed="pdf", draft=draft, template=entry)
    pdf = await _compile_or_http(export)
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{_download_name(article.title, "pdf", mode.draft)}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


async def _compile_or_http(export) -> bytes:
    """Compila en un hilo y traduce cada fallo del motor a su estado HTTP."""
    import asyncio

    from app.platform.latex_compile import (
        PdfBusy, PdfCompileError, PdfEngineUnavailable, PdfTimeout, compile_pdf,
    )

    try:
        return await asyncio.to_thread(compile_pdf, export)
    except PdfEngineUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"PDF no disponible: {exc.reason}")
    except PdfBusy as exc:
        raise HTTPException(status_code=503, detail=exc.reason, headers={"Retry-After": "10"})
    except PdfTimeout as exc:
        raise HTTPException(status_code=504, detail=exc.reason)
    except PdfCompileError as exc:
        raise HTTPException(status_code=422, detail=f"No se pudo compilar el PDF: {exc.reason}")


class PaperPreviewDTO(BaseModel):
    """Unsaved edits to preview. Every field is optional: what is not sent falls
    back to what the article already has, so the panel can preview a single
    changed control without resending the whole document."""
    title: str | None = None
    body: str | None = None
    abstract: str | None = None
    authors: list[AuthorDTO] | None = None
    scientific_format: ScientificFormat | None = None
    theme: ThemeDTO | None = None


class _WithEdits:
    """El articulo con los cambios sin guardar encima. No toca el objeto ORM: nada se persiste."""

    def __init__(self, article, edits: PaperPreviewDTO):
        self._article = article
        changes = {k: getattr(edits, k) for k in ("title", "body", "abstract", "scientific_format")
                   if getattr(edits, k) is not None}
        if edits.authors is not None:
            changes["authors"] = [a.model_dump() for a in edits.authors]
        if edits.theme is not None:
            changes["theme"] = edits.theme.model_dump(exclude_none=True)
        self.__dict__.update(changes)

    def __getattr__(self, name):
        return getattr(self._article, name)


@router.post("/{article_id}/preview.pdf")
async def preview_article_pdf(
    article_id: UUID,
    req: PaperPreviewDTO,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """El PDF compilado de lo que se ve en «Vista previa», con los cambios sin guardar.

    Se sirve para mirarlo en pantalla, no como descarga. Disponible si el proyecto declara ``pdf``
    o, solo en desarrollo, con ``PDF_PREVIEW_ENABLED`` mientras el aislamiento del motor TeX no se
    haya verificado (#708). Como compila texto que manda el cliente, exige poder editar: admin,
    redactor o autoria. Un texto sin aprobar —o cambiado desde la compuerta— sale como borrador.
    """
    article = await _load_viewable_article(session, article_id, token_data)
    role = token_data.get("role")
    if role not in (UserRole.ADMIN, UserRole.REDACTOR) and str(article.author_id) != token_data.get("user_id"):
        raise HTTPException(status_code=403, detail="Forbidden")
    slug = await slug_for_article(session, article)
    if "pdf" not in _declared_formats(slug) and not settings.PDF_PREVIEW_ENABLED:
        raise HTTPException(status_code=404, detail={
            "code": "pdf_preview_disabled", "message": "La vista previa en PDF no está activada"})
    export, _mode = await _latex_export(session, _WithEdits(article, req), fmt_needed="preview", draft=True)
    pdf = await _compile_or_http(export)
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": "inline",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/{article_id}/assets", status_code=201)
async def upload_article_asset(
    article_id: UUID,
    file: UploadFile = File(...),
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Upload a figure for an article, stored in its **project's** asset store.

    Validated by real content (magic bytes, T2.3) before anything is written, so
    a renamed payload never lands on disk. Returns the ``asset:<id>`` reference
    to paste into the body as ``![pie de figura](asset:<id>)``.
    """
    from app.platform.assets import ALLOWED_IMAGE_EXTENSIONS, MAX_IMAGE_BYTES, save_image
    from app.platform.uploads import validate_upload

    role = token_data.get("role", "redactor")
    if role not in (UserRole.ADMIN, UserRole.REDACTOR):
        raise HTTPException(status_code=403, detail="Sin permisos para subir figuras")

    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    result = await session.execute(stmt)
    article = result.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if role != UserRole.ADMIN and str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden")

    raw = await file.read()
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Imagen demasiado grande (máx. {MAX_IMAGE_BYTES // (1024 * 1024)} MB)",
        )
    detected = validate_upload(file.filename, raw, ALLOWED_IMAGE_EXTENSIONS)

    asset_id = save_image(str(article.project_id or ""), raw, detected)
    return {
        "id": asset_id,
        "ref": f"asset:{asset_id}",
        "markdown": f"![{file.filename or 'figura'}](asset:{asset_id})",
        "type": detected,
    }


async def _article_for_proposal(
    session: AsyncSession, article_id: UUID, token_data: dict, project: ProjectContext,
) -> ArticleModel:
    """El artículo del proyecto activo, para quien puede cambiar su propuesta (autor o admin)."""
    if token_data.get("role") not in (UserRole.ADMIN, UserRole.REDACTOR):
        raise HTTPException(status_code=403, detail="Sin permisos para subir la propuesta")
    article = (await session.execute(
        select(ArticleModel).where(ArticleModel.id == article_id))).scalars().first()
    if not article or article.project_id != project.project_id:
        raise HTTPException(status_code=404, detail="Article not found")
    if token_data.get("role") != UserRole.ADMIN and str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden")
    return article


@router.get("/{article_id}/proposal")
async def get_author_proposal(
    article_id: UUID,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Metadatos de la propuesta del autor (`null` si no hay). No devuelve el texto."""
    from app.platform import author_proposal

    article = await _article_in_project(session, article_id, token_data, project)
    return {"proposal": author_proposal.summary(article)}


@router.post("/{article_id}/proposal", status_code=201)
async def upload_author_proposal(
    article_id: UUID,
    file: UploadFile = File(...),
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Sube la propuesta del autor (LaTeX, Markdown o PDF) y la marca como tal (SPEC-046/AC21).

    No se indexa ni crea ficha de biblioteca: guía el texto, pero no es una fuente y no se cita.
    Una segunda subida sustituye a la primera y anula la lista de componentes confirmada.
    """
    from app.platform import author_proposal

    article = await _article_for_proposal(session, article_id, token_data, project)
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")
    raw = await file.read(author_proposal.MAX_BYTES + 1)
    try:
        text, tables = author_proposal.read(file.filename, raw)
    except author_proposal.ProposalError as error:
        raise HTTPException(status_code=error.status, detail=error.detail)
    replaced = author_proposal.store(article, file.filename, text, tables=tables)
    session.add(article)
    await session.commit()
    await session.refresh(article)
    return {"proposal": author_proposal.summary(article), "replaced": replaced}


@router.delete("/{article_id}/proposal", status_code=204)
async def delete_author_proposal(
    article_id: UUID,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Quita la propuesta del autor y lo confirmado a partir de ella."""
    from app.platform import author_proposal

    article = await _article_for_proposal(session, article_id, token_data, project)
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")
    author_proposal.clear(article)
    session.add(article)
    await session.commit()
    return Response(status_code=204)


class StudyBriefRequest(BaseModel):
    """Ficha del estudio (SPEC-033). La validación contra el catálogo es de `study_brief`."""
    model_config = ConfigDict(extra="forbid")

    question: str | None = None
    study_type: str | None = None
    reporting_guide: str | None = None
    hypothesis: str | None = None
    target_venue: str | None = None


@router.get("/brief/catalog")
async def get_brief_catalog(
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Tipos de estudio y guías aplicables del proyecto activo; `enabled: false` sin catálogo."""
    from app.modules.agents.domain import pipeline_templates
    from app.platform import study_brief

    paquete = pipeline_templates.package(await slug_for_project(session, project.project_id))
    return study_brief.catalog(paquete.reporting_guides)


@router.get("/{article_id}/brief")
async def get_study_brief(
    article_id: UUID,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """La ficha del estudio del artículo (`null` si no hay)."""
    article = await _article_in_project(session, article_id, token_data, project)
    return {"brief": article.study_brief or None}


@router.put("/{article_id}/brief")
async def put_study_brief(
    article_id: UUID,
    body: StudyBriefRequest,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Guarda (sustituye) la ficha del estudio, validada contra el catálogo del proyecto (AC1/AC2)."""
    from app.modules.agents.domain import pipeline_templates
    from app.platform import study_brief

    article = await _article_for_proposal(session, article_id, token_data, project)
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")
    paquete = pipeline_templates.package(await slug_for_project(session, article.project_id))
    try:
        article.study_brief = study_brief.validate(body.model_dump(), paquete.reporting_guides)
    except study_brief.BriefError as error:
        raise HTTPException(status_code=error.status, detail=error.detail)
    session.add(article)
    await session.commit()
    return {"brief": article.study_brief}


async def _results_rows(session: AsyncSession, article_id: UUID) -> list:
    from app.models import ArticleResultsItemModel

    return list((await session.execute(
        select(ArticleResultsItemModel).where(ArticleResultsItemModel.article_id == article_id)
        .order_by(ArticleResultsItemModel.created_at, ArticleResultsItemModel.kind.desc(),
                  ArticleResultsItemModel.item_key)
    )).scalars().all())


def _results_payload(rows: list) -> dict:
    from app.platform import results_log

    items = sorted(rows, key=lambda r: (r.kind != "table", int(r.item_key[1:] or 0)))
    return {"items": [results_log.serialize(r) for r in items], "limits": results_log.LIMITS,
            "counts": {"tables": sum(r.kind == "table" for r in rows),
                       "metrics": sum(r.kind == "metric" for r in rows)}}


@router.get("/{article_id}/results")
async def get_results_log(
    article_id: UUID,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Tablas y métricas del log de resultados, con su identificador estable y huella (AC3)."""
    await _article_in_project(session, article_id, token_data, project)
    return _results_payload(await _results_rows(session, article_id))


@router.post("/{article_id}/results", status_code=201)
async def upload_results_log(
    article_id: UUID,
    file: UploadFile = File(...),
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Sube el log de resultados (CSV, JSON o Markdown con tablas). Sustituye al anterior."""
    from app.models import ArticleResultsItemModel
    from app.platform import results_log

    article = await _article_for_proposal(session, article_id, token_data, project)
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")
    raw = await file.read(results_log.MAX_BYTES + 1)
    try:
        items = results_log.assign(results_log.parse(file.filename, raw), file.filename, raw)
    except results_log.ResultsError as error:
        raise HTTPException(status_code=error.status, detail=error.detail)
    replaced = bool(await _results_rows(session, article.id))
    await session.execute(sa_delete(ArticleResultsItemModel).where(
        ArticleResultsItemModel.article_id == article.id))
    for item in items:
        session.add(ArticleResultsItemModel(
            article_id=article.id, uploaded_by=UUID(token_data["user_id"]), **item))
    await session.commit()
    return {**_results_payload(await _results_rows(session, article.id)), "replaced": replaced}


@router.delete("/{article_id}/results", status_code=204)
async def delete_results_log(
    article_id: UUID,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Quita el log de resultados del artículo."""
    from app.models import ArticleResultsItemModel

    article = await _article_for_proposal(session, article_id, token_data, project)
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")
    await session.execute(sa_delete(ArticleResultsItemModel).where(
        ArticleResultsItemModel.article_id == article.id))
    await session.commit()
    return Response(status_code=204)


class ConfirmComponents(BaseModel):
    """Lista de componentes que la persona confirma o corrige (SPEC-046/AC14)."""
    components: list[RunComponent] = Field(default_factory=list, max_length=MAX_COMPONENTS)
    #: `proposal_uploaded_at` de la propuesta de la que salió la lista, si salió de una. Si la
    #: propuesta cambió entretanto, la lista ya no vale (409).
    based_on: str | None = None


async def _components_type(session: AsyncSession, article: ArticleModel):
    """Tipo vigente del artículo y si usa componentes (es un tipo propio, no el por defecto)."""
    from app.modules.agents.domain import pipeline_templates

    types = pipeline_templates.package(await slug_for_article(session, article)).paper_types
    if types is None or not article.paper_type:
        return None
    try:
        declared = types.get(article.paper_type)
    except KeyError:
        return None
    return declared if declared.id != types.default else None


@router.get("/{article_id}/components")
async def get_article_components(
    article_id: UUID,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Lista de componentes confirmada del artículo y si su tipo la usa (SPEC-046/AC14)."""
    article = await _article_in_project(session, article_id, token_data, project)
    declared = await _components_type(session, article)
    return {
        "paper_type": article.paper_type,
        "uses_components": declared is not None,
        "requires_components": bool(declared and declared.requires_components),
        "components": list(article.components or []),
        "max_components": MAX_COMPONENTS,
        "max_component_name": MAX_COMPONENT_NAME,
    }


@router.post("/{article_id}/components/propose")
async def propose_article_components(
    article_id: UUID,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Propone la lista de componentes extraída de la propuesta del autor (SPEC-046/AC14).

    Es solo una propuesta: no se guarda ni cambia la lista confirmada. Si el modelo falla,
    responde 200 con `components: []` y el motivo en `reason`: la lista se escribe a mano.
    """
    from app.platform import component_proposal

    article = await _article_for_proposal(session, article_id, token_data, project)
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")
    if not (article.proposal_text or "").strip():
        raise HTTPException(status_code=409, detail={
            "code": "proposal_missing",
            "message": "Sube primero la propuesta del autor para proponer los componentes"})
    if await _components_type(session, article) is None:
        raise HTTPException(status_code=409, detail={
            "code": "type_without_components",
            "message": "El tipo de paper del artículo no usa lista de componentes"})
    result = await component_proposal.propose(article.proposal_text)
    return {
        "components": result.components,
        "dropped": result.dropped,
        "truncated": result.truncated,
        "reason": result.reason,
        "based_on": article.proposal_uploaded_at.isoformat() if article.proposal_uploaded_at else None,
    }


@router.put("/{article_id}/components")
async def confirm_article_components(
    article_id: UUID,
    body: ConfirmComponents,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """La persona confirma (o corrige) la lista: solo aquí se guarda y empieza a usarse."""
    article = await _article_for_proposal(session, article_id, token_data, project)
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")
    declared = await _components_type(session, article)
    if declared is None:
        raise HTTPException(status_code=409, detail={
            "code": "type_without_components",
            "message": "El tipo de paper del artículo no usa lista de componentes"})
    current = article.proposal_uploaded_at.isoformat() if article.proposal_uploaded_at else None
    if body.based_on is not None and body.based_on != current:
        raise HTTPException(status_code=409, detail={
            "code": "proposal_changed",
            "message": "La propuesta cambió: vuelve a proponer la lista"})
    if declared.requires_components and not body.components:
        raise HTTPException(status_code=422, detail={
            "code": "components_required",
            "message": f"El tipo '{declared.name}' necesita la lista de componentes"})
    article.components = [c.model_dump() for c in body.components] or None
    session.add(article)
    await session.commit()
    return {"components": list(article.components or [])}


class ProposalTablePatch(BaseModel):
    """Lo que la persona cambia de una tabla de la propuesta; solo cuentan las claves enviadas."""

    caption: Optional[str] = None
    header: Optional[List[str]] = None
    rows: Optional[List[List[str]]] = None
    section: Optional[str] = None
    measurements: Optional[bool] = None
    status: Optional[str] = None


class ProposalTablesDiscard(BaseModel):
    ids: List[str]


async def _tables_view(
    session: AsyncSession, article: ArticleModel, paper_type: Optional[str] = None,
) -> dict:
    """Las tablas con su revisión, los límites y las secciones del tipo para elegir dónde van."""
    from app.modules.agents.domain import pipeline_templates
    from app.platform import author_tables, proposal_tables

    package = pipeline_templates.package(await slug_for_article(session, article))
    type_id = paper_type or article.paper_type
    try:
        sections = author_tables.target_sections(package, type_id)
    except KeyError:
        raise HTTPException(status_code=422, detail={
            "code": "unknown_paper_type", "message": "El proyecto no declara ese tipo de paper"})
    tables = proposal_tables.load(article)
    for table in tables:
        table["suggested_section"] = author_tables.suggest_section(table.get("heading", ""), sections)
    problem = proposal_tables.limit_problem(tables)
    return {
        "tables": tables,
        "counts": proposal_tables.counts(tables),
        "limits": {"max_tables": proposal_tables.MAX_TABLES, "max_cells": proposal_tables.MAX_CELLS},
        "problem": problem[0] if problem else None,
        "paper_type": type_id,
        "sections": [
            {"id": s.id, "titles": {k: list(v) for k, v in s.titles.items()},
             "optional": s.optional, "measurements": s.measurements}
            for s in sections
        ],
    }


@router.get("/{article_id}/proposal/tables")
async def get_proposal_tables(
    article_id: UUID,
    paper_type: Optional[str] = None,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Tablas extraídas de la propuesta con su revisión (SPEC-046/AC16). `paper_type` elige las
    secciones que se ofrecen; sin él, las del tipo del artículo."""
    article = await _article_in_project(session, article_id, token_data, project)
    return await _tables_view(session, article, paper_type)


@router.patch("/{article_id}/proposal/tables/{table_id}")
async def review_proposal_table(
    article_id: UUID,
    table_id: str,
    body: ProposalTablePatch,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Corrige, confirma, descarta o ubica una tabla; la revisión se guarda con el artículo."""
    from app.platform import proposal_tables

    article = await _article_for_proposal(session, article_id, token_data, project)
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")
    try:
        table = proposal_tables.update(article, table_id, body.model_dump(exclude_unset=True))
    except proposal_tables.TablesError as error:
        raise HTTPException(status_code=error.status, detail=error.detail)
    session.add(article)
    await session.commit()
    await session.refresh(article)
    return {"table": table, "counts": proposal_tables.counts(proposal_tables.load(article))}


@router.post("/{article_id}/proposal/tables/discard")
async def discard_proposal_tables(
    article_id: UUID,
    body: ProposalTablesDiscard,
    token_data=Depends(get_current_user),
    project: ProjectContext = Depends(get_project_context),
    session: AsyncSession = Depends(get_session),
):
    """Descarta varias tablas de una vez (para bajar de los límites de AC22)."""
    from app.platform import proposal_tables

    article = await _article_for_proposal(session, article_id, token_data, project)
    if article.status == ArticleStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="El artículo ya está publicado")
    tables = proposal_tables.load(article)
    wanted = set(body.ids)
    if not wanted <= {t.get("id") for t in tables}:
        raise HTTPException(status_code=404, detail={
            "code": "table_not_found", "message": "No existe alguna de esas tablas en la propuesta"})
    for table in tables:
        if table.get("id") in wanted:
            table["status"] = proposal_tables.DISCARDED
    article.proposal_tables = tables
    session.add(article)
    await session.commit()
    await session.refresh(article)
    return {"counts": proposal_tables.counts(proposal_tables.load(article))}


@router.post("/{article_id}/preview", response_class=HTMLResponse)
async def preview_article_paper(
    article_id: UUID,
    req: PaperPreviewDTO,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Render the paper layout for *unsaved* edits. Nothing is persisted.

    Uses the very same ``build_paper_html`` as the published paper, so the
    preview is byte-identical to what printing to PDF will produce — that is the
    point of doing this server-side instead of re-implementing the layout in the
    browser (SPEC-022/AC3).

    Visibility matches ``get_article_paper``; a preview never reveals an article
    the caller could not already read.
    """
    from app.modules.agents.adapters.paper_layout import build_paper_html, resolve_theme
    from app.platform.assets import make_project_resolver

    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    result = await session.execute(stmt)
    article = result.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")

    role = token_data.get("role", "redactor")
    user_id = token_data.get("user_id")
    is_admin = role == UserRole.ADMIN
    is_redactor = role == UserRole.REDACTOR
    is_owner = str(article.author_id) == user_id
    is_published = article.status == ArticleStatus.PUBLISHED
    is_assigned_reviewer = article.reviewer_id and str(article.reviewer_id) == user_id
    if not is_admin and not is_redactor and not is_owner and not is_published and not is_assigned_reviewer:
        raise HTTPException(status_code=403, detail="Forbidden")

    # Stored values are the base; the request overrides only what it sends.
    fmt = req.scientific_format or article.scientific_format
    fmt_value = (fmt.value if fmt else None) or "apa"
    authors = (
        [a.model_dump() for a in req.authors] if req.authors is not None
        else (article.authors or [])
    )
    # Theme cascade with the unsaved theme as the most specific layer.
    theme = resolve_theme(
        await resolve_article_theme(session, article),
        req.theme.model_dump(exclude_none=True) if req.theme else None,
    )

    html = build_paper_html(
        title=req.title if req.title is not None else (article.title or ""),
        authors=authors,
        abstract=req.abstract if req.abstract is not None else (article.abstract or ""),
        body_markdown=req.body if req.body is not None else (article.body or ""),
        scientific_format=fmt_value,
        theme=theme,
        asset_resolver=make_project_resolver(str(article.project_id or "")),
    )
    return HTMLResponse(content=html)


@router.post("/{article_id}/format-body", response_model=ArticleResponse)
async def format_article_body(
    article_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Run the formateador agent on the article body and save the formatted result.

    Useful after manual plain-text edits to convert prose to markdown with
    proper citation formatting.
    """
    stmt = select(ArticleModel).where(ArticleModel.id == article_id)
    res = await session.execute(stmt)
    article = res.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if str(article.author_id) != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden")
    if not (article.body or "").strip():
        raise HTTPException(status_code=422, detail="Article body is empty — nothing to format")

    from app.modules.agents.adapters.formateador import run_formateador

    scientific_format = (article.scientific_format.value if article.scientific_format else None) or "apa"
    state = {
        "draft_text": article.body,
        "scientific_format": scientific_format,
        "agent_settings": {},
    }
    result_state = await run_formateador(state)
    formatted = result_state.get("formatted_text") or article.body
    article.body = formatted

    session.add(article)
    await session.commit()
    await session.refresh(article)
    return ArticleResponse.model_validate(article)


