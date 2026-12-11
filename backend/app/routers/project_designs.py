"""API de diseños de proyecto (SPEC-045 / T33.7, AC6, AC9, AC18).

Todo exige rol `admin` y `PROJECT_GENERATOR_ENABLED`. Solo `approve` crea un proyecto.
Los cuerpos son cerrados: un campo no previsto es un 422.
"""
from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_session
from app.models import ProjectResponse
from app.models.project_design import DESIGN_OPEN, ProjectDesignModel
from app.platform import metrics
from app.platform.generator import creation, designer, dialog
from app.platform.generator.compile import InvalidDesign
from app.platform.generator.risk import QUESTIONS, RiskError
from app.platform.generator.validate import validate_design
from app.routers.auth import require_admin


def require_generator(token=Depends(require_admin)):
    """Primero el rol (403) y luego el flag (404)."""
    if not settings.PROJECT_GENERATOR_ENABLED:
        raise HTTPException(status_code=404, detail="El generador de proyectos está desactivado")
    return token


router = APIRouter(
    prefix="/api/v1/project-designs",
    tags=["project-designs"],
    dependencies=[Depends(require_generator)],
)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OpenDesignDTO(_Body):
    description: str = Field(min_length=1, max_length=8000)
    risk_answers: Dict[str, StrictBool] = Field(default_factory=dict)
    requested_risk: Optional[str] = None


class TurnDTO(_Body):
    message: str = Field(default="", max_length=4000)
    risk_answers: Dict[str, StrictBool] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _algo(self):
        if not self.message.strip() and not self.risk_answers:
            raise ValueError("Escribe un mensaje o responde alguna pregunta de riesgo")
        return self


class EditDesignDTO(_Body):
    design: Dict[str, Any]
    requested_risk: Optional[str] = None


def _view(row: ProjectDesignModel) -> Dict[str, Any]:
    answers = row.answers or {}
    risk = answers.get("risk", {})
    turns = answers.get("turns", [])
    is_open = row.status == DESIGN_OPEN
    return {
        "id": str(row.id),
        "status": row.status,
        "description": row.description,
        "turns": turns,
        "turns_used": dialog.user_turns(row),
        "max_turns": settings.PROJECT_GENERATOR_MAX_TURNS,
        # Lo que falta, para que la interfaz lo pregunte.
        "missing": [k for k in designer.NEEDS if k not in answers.get("needs", {})] if is_open else [],
        "risk_questions": {k: q for k, q in QUESTIONS.items() if k not in risk} if is_open else {},
        "risk_answers": risk,
        "requested_risk": row.requested_risk,
        "design": row.design,
        "validation": (validate_design(row.design, risk, row.requested_risk).as_dict()
                       if row.design else None),
        "error": answers.get("failure"),
        "model": row.model,
        "project_id": str(row.project_id) if row.project_id else None,
    }


def _http(error: Exception) -> HTTPException:
    if isinstance(error, creation.DesignNotFound):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, creation.DesignNotPending):
        return HTTPException(status_code=409, detail=str(error))
    if isinstance(error, RiskError):
        return HTTPException(status_code=422, detail={"code": error.code, "message": str(error)})
    if isinstance(error, InvalidDesign):
        return HTTPException(status_code=422, detail=error.validation.as_dict())
    return HTTPException(status_code=503, detail="El modelo del diseñador no responde; reinténtalo")


_ERRORS = (creation.DesignNotFound, creation.DesignNotPending, RiskError, InvalidDesign,
           designer.DesignerUnavailable)


@router.post("", status_code=201)
async def open_design(
    body: OpenDesignDTO,
    session: AsyncSession = Depends(get_session),
    token=Depends(require_admin),
):
    """Abre un diseño con la descripción de la necesidad."""
    if not body.description.strip():
        raise HTTPException(status_code=422, detail="Describe qué necesitas")
    try:
        row = await dialog.open_design(
            session, description=body.description.strip(), created_by=UUID(token["user_id"]),
            risk_answers=body.risk_answers, requested_risk=body.requested_risk,
        )
    except _ERRORS as error:
        raise _http(error) from error
    await session.commit()
    return _view(row)


@router.get("/{design_id}")
async def get_design(design_id: UUID, session: AsyncSession = Depends(get_session)):
    row = await session.get(ProjectDesignModel, design_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No existe ese diseño")
    return _view(row)


@router.post("/{design_id}/turns")
async def take_turn(
    design_id: UUID, body: TurnDTO, session: AsyncSession = Depends(get_session),
):
    """Responde a lo que pregunta el diseñador."""
    try:
        row = await dialog.take_turn(
            session, design_id, message=body.message.strip(), risk_answers=body.risk_answers)
    except _ERRORS as error:
        raise _http(error) from error
    await session.commit()
    return _view(row)


@router.patch("/{design_id}")
async def edit_design(
    design_id: UUID,
    body: EditDesignDTO,
    session: AsyncSession = Depends(get_session),
    token=Depends(require_admin),
):
    """Edita la propuesta. Solo se guarda si el resultado es válido (`saved`)."""
    risk = body.requested_risk if "requested_risk" in body.model_fields_set else creation.KEEP
    try:
        validation = await creation.edit_design(
            session, design_id, body.design, edited_by=UUID(token["user_id"]),
            requested_risk=risk,
        )
    except _ERRORS as error:
        raise _http(error) from error
    await session.commit()
    row = await session.get(ProjectDesignModel, design_id)
    await session.refresh(row)
    return {"saved": validation.valid, "validation": validation.as_dict(), "design": _view(row)}


@router.post("/{design_id}/approve", status_code=201, response_model=ProjectResponse)
async def approve_design(
    design_id: UUID,
    session: AsyncSession = Depends(get_session),
    token=Depends(require_admin),
):
    """Crea el proyecto del diseño."""
    try:
        project = await creation.approve_design(
            session, design_id, approved_by=UUID(token["user_id"]))
    except _ERRORS as error:
        raise _http(error) from error
    metrics.observe_project_design("approved")
    await session.refresh(project)
    return project
