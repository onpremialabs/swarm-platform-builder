"""Flows router: CRUD for saved visual LangGraph flows."""
from uuid import UUID
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    SavedFlowModel, CreateSavedFlowDTO, UpdateSavedFlowDTO, SavedFlowResponse, UserRole
)
from app.core.database import get_session
from app.routers.auth import get_current_user
from app.core.config import settings
from app.modules.agents.domain import pipeline_templates
from app.platform.projects.resolution import DEFAULT_SLUG, slug_for_project
from app.platform import paper_run
from app.platform.flow_validation import blocking, relax_dependencies, validate_flow

router = APIRouter(prefix="/api/v1/flows", tags=["flows"])


def _reject_invalid(nodes: list, edges: list, flow_sequence: list[str] | None = None,
                    slug: str = DEFAULT_SLUG) -> None:
    """422 con los problemas estructurados si el grafo trae errores bloqueantes.

    Las reglas son las de la plantilla del proyecto del flujo (T27.6c, #713)."""
    issues = validate_flow(nodes, edges, pipeline_templates.package(slug).flow_rules, flow_sequence)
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


@router.get("/rules")
async def flow_rules(
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    x_project_id: Optional[str] = Header(default=None, alias="X-Project-Id"),
):
    """Reglas de dependencia del proyecto activo, para que el lienzo avise mientras se dibuja.

    El proyecto sale de `X-Project-Id` (el cliente lo adjunta solo). Son reglas de la
    plantilla, no datos del proyecto: sin cabecera o con una inválida valen las de Publicaciones."""
    try:
        project_id = UUID(x_project_id) if x_project_id else None
    except ValueError:
        project_id = None
    slug = await slug_for_project(session, project_id)
    return pipeline_templates.package(slug).flow_rules.as_dict()


@router.get("/paper-types")
async def paper_types(
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    x_project_id: Optional[str] = Header(default=None, alias="X-Project-Id"),
):
    """Tipos de paper que declara el proyecto activo, para el selector del modal de ejecución
    (SPEC-046/T34.5). Mismo criterio de proyecto que `/rules`; sin tipos, lista vacía."""
    try:
        project_id = UUID(x_project_id) if x_project_id else None
    except ValueError:
        project_id = None
    slug = await slug_for_project(session, project_id)
    return paper_run.catalog(pipeline_templates.package(slug).paper_types)


@router.get("", response_model=list[SavedFlowResponse])
async def list_flows(
    project_id: UUID | None = None,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """List saved flows. Admins and redactors see all; others see only their own.
    Optionally scoped to a project via project_id query param."""
    is_admin = token_data.get("role") == UserRole.ADMIN
    is_redactor = token_data.get("role") == UserRole.REDACTOR
    stmt = select(SavedFlowModel) if (is_admin or is_redactor) else select(SavedFlowModel).where(SavedFlowModel.author_id == UUID(token_data["user_id"]))
    if project_id is not None:
        stmt = stmt.where(SavedFlowModel.project_id == project_id)
    result = await session.execute(stmt)
    flows = result.scalars().all()
    return [SavedFlowResponse.model_validate(flow) for flow in flows]


@router.post("", response_model=SavedFlowResponse, status_code=201)
async def create_flow(
    req: CreateSavedFlowDTO,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Save a new visual flow."""
    _reject_invalid(req.nodes, req.edges, req.flow_sequence, await slug_for_project(session, req.project_id))
    flow = SavedFlowModel(
        name=req.name,
        author_id=UUID(token_data["user_id"]),
        project_id=req.project_id,
        nodes=req.nodes,
        edges=req.edges,
        flow_sequence=req.flow_sequence
    )
    session.add(flow)
    await session.commit()
    await session.refresh(flow)
    return SavedFlowResponse.model_validate(flow)


@router.get("/{flow_id}", response_model=SavedFlowResponse)
async def get_flow(
    flow_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Get a saved flow by ID. Admins and redactors can access any flow."""
    is_admin = token_data.get("role") == UserRole.ADMIN
    is_redactor = token_data.get("role") == UserRole.REDACTOR
    stmt = select(SavedFlowModel).where(SavedFlowModel.id == flow_id) if (is_admin or is_redactor) else select(SavedFlowModel).where(
        SavedFlowModel.id == flow_id,
        SavedFlowModel.author_id == UUID(token_data["user_id"])
    )
    result = await session.execute(stmt)
    flow = result.scalars().first()
    if not flow:
        raise HTTPException(status_code=404, detail="Saved flow not found")
    return SavedFlowResponse.model_validate(flow)


@router.put("/{flow_id}", response_model=SavedFlowResponse)
async def update_flow(
    flow_id: UUID,
    req: UpdateSavedFlowDTO,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Update a saved flow. Admins and redactors can update any flow."""
    is_admin = token_data.get("role") == UserRole.ADMIN
    is_redactor = token_data.get("role") == UserRole.REDACTOR
    stmt = select(SavedFlowModel).where(SavedFlowModel.id == flow_id) if (is_admin or is_redactor) else select(SavedFlowModel).where(
        SavedFlowModel.id == flow_id,
        SavedFlowModel.author_id == UUID(token_data["user_id"])
    )
    result = await session.execute(stmt)
    flow = result.scalars().first()
    if not flow:
        raise HTTPException(status_code=404, detail="Saved flow not found")

    _reject_invalid(
        req.nodes if req.nodes is not None else flow.nodes,
        req.edges if req.edges is not None else flow.edges,
        req.flow_sequence if req.flow_sequence is not None else flow.flow_sequence,
        await slug_for_project(session, flow.project_id),
    )

    if req.name is not None:
        flow.name = req.name
    if req.nodes is not None:
        flow.nodes = req.nodes
    if req.edges is not None:
        flow.edges = req.edges
    if req.flow_sequence is not None:
        flow.flow_sequence = req.flow_sequence

    session.add(flow)
    await session.commit()
    await session.refresh(flow)
    return SavedFlowResponse.model_validate(flow)


@router.delete("/{flow_id}", status_code=204)
async def delete_flow(
    flow_id: UUID,
    token_data=Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    """Delete a saved flow. Admins and redactors can delete any flow."""
    is_admin = token_data.get("role") == UserRole.ADMIN
    is_redactor = token_data.get("role") == UserRole.REDACTOR
    stmt = select(SavedFlowModel).where(SavedFlowModel.id == flow_id) if (is_admin or is_redactor) else select(SavedFlowModel).where(
        SavedFlowModel.id == flow_id,
        SavedFlowModel.author_id == UUID(token_data["user_id"])
    )
    result = await session.execute(stmt)
    flow = result.scalars().first()
    if not flow:
        raise HTTPException(status_code=404, detail="Saved flow not found")

    await session.delete(flow)
    await session.commit()
    return None
