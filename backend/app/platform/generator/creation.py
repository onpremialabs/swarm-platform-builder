"""Del diseño propuesto al proyecto creado, dejando traza (SPEC-045 / T33.6, AC13, AC16).

Tres pasos, y solo el último crea algo:

* `record_proposal` guarda qué pidió la persona y qué propuso el modelo;
* `edit_design` cambia la propuesta y anota quién cambió qué;
* `approve_design` compila y crea proyecto, plantilla, perfiles y flujo en **una**
  transacción. Si algo falla no queda nada y el diseño sigue pendiente.

Quién puede llamar a esto (solo `admin`, AC18) lo comprueba la API
(`routers/project_designs.py`).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentProfileModel, ProjectModel, ProjectUseCaseType, SavedFlowModel
from app.models.project_design import DESIGN_APPROVED, DESIGN_PROPOSED, ProjectDesignModel
from app.platform.generator.catalog import get_catalog
from app.platform.generator.compile import CompiledProject, InvalidDesign, compile_design
from app.platform.generator.validate import DesignValidation, validate_design
from app.platform.llm import get_default_model
from app.platform.projects import generated
from app.platform.projects.guides import preloaded_flow

#: `edit_design` sin `requested_risk`: se mantiene el que hubiera.
KEEP = object()


class DesignNotFound(LookupError):
    """No existe ese diseño."""


class DesignNotPending(ValueError):
    """El diseño ya no está pendiente: no se puede editar ni aprobar otra vez."""


async def record_proposal(
    session: AsyncSession,
    *,
    description: str,
    risk_answers: Mapping[str, Any],
    proposal: Any,
    model: str,
    created_by: uuid.UUID,
    requested_risk: Optional[str] = None,
) -> ProjectDesignModel:
    """Guarda una propuesta válida, pendiente de aprobación. No crea ningún proyecto.

    Una propuesta inválida lanza `InvalidDesign` y no se guarda: el reintento es del
    diseñador (AC9). No hace `commit`.
    """
    validation = validate_design(proposal, risk_answers, requested_risk)
    if not validation.valid:
        raise InvalidDesign(validation)
    row = ProjectDesignModel(
        description=description,
        answers={"risk": dict(risk_answers)},
        requested_risk=requested_risk,
        changes=[],
        catalog_version=get_catalog().version,
        created_by=created_by,
    )
    attach_proposal(row, validation, proposal=proposal, model=model)
    session.add(row)
    await session.flush()
    return row


def attach_proposal(
    row: ProjectDesignModel, validation: DesignValidation, *, proposal: Any, model: str,
) -> None:
    """Deja `row` pendiente de aprobación con un diseño ya validado.

    `proposal` es lo que respondió el modelo, tal cual; el diseño vigente sale de la
    validación.
    """
    row.proposal = proposal
    row.design = validation.design.model_dump()
    row.model = model
    row.risk = validation.risk.as_dict()
    row.status = DESIGN_PROPOSED


def _differences(before: Mapping[str, Any], after: Mapping[str, Any]) -> List[Dict[str, Any]]:
    return [
        {"field": key, "before": before.get(key), "after": after.get(key)}
        for key in sorted(set(before) | set(after))
        if before.get(key) != after.get(key)
    ]


async def edit_design(
    session: AsyncSession,
    design_id: uuid.UUID,
    design: Any,
    *,
    edited_by: uuid.UUID,
    requested_risk: Any = KEEP,
) -> DesignValidation:
    """Cambia la propuesta y devuelve su validación completa.

    Solo se guarda si es válida: lo pendiente de aprobar siempre se puede compilar. La
    propuesta original del modelo no se toca. No hace `commit`.
    """
    row = await _pending(session, design_id)
    risk_level = row.requested_risk if requested_risk is KEEP else requested_risk
    validation = validate_design(design, row.answers.get("risk"), risk_level)
    if not validation.valid:
        return validation
    after = validation.design.model_dump()
    differences = _differences(row.design, after)
    if risk_level != row.requested_risk:
        differences.append(
            {"field": "requested_risk", "before": row.requested_risk, "after": risk_level})
    if differences:
        # Lista nueva: SQLAlchemy no detecta que se mute una columna JSON.
        row.changes = [*row.changes, {
            "at": datetime.utcnow().isoformat(),
            "by": str(edited_by),
            "changes": differences,
        }]
        row.design = after
        row.requested_risk = risk_level
        row.risk = validation.risk.as_dict()
        await session.flush()
    return validation


async def _pending(session: AsyncSession, design_id: uuid.UUID) -> ProjectDesignModel:
    row = await session.get(ProjectDesignModel, design_id)
    if row is None:
        raise DesignNotFound(f"No existe el diseño {design_id}")
    if row.status != DESIGN_PROPOSED or row.design is None:
        raise DesignNotPending(f"El diseño {design_id} no está pendiente de aprobación")
    return row


async def approve_design(
    session: AsyncSession, design_id: uuid.UUID, *, approved_by: uuid.UUID,
) -> ProjectModel:
    """Crea el proyecto del diseño. Hace `commit`; si algo falla, `rollback` de todo."""
    try:
        row = await _pending(session, design_id)
        # Se vuelve a validar: el catálogo puede haber cambiado desde que se propuso.
        compiled = compile_design(row.design, row.answers.get("risk"), row.requested_risk)
        approved_at = datetime.utcnow()
        # Reservar el diseño en la propia base: de dos aprobaciones a la vez, solo una crea.
        claimed = await session.execute(
            update(ProjectDesignModel)
            .where(ProjectDesignModel.id == design_id,
                   ProjectDesignModel.status == DESIGN_PROPOSED)
            .values(status=DESIGN_APPROVED, approved_by=approved_by, approved_at=approved_at,
                    risk=compiled.validation.risk.as_dict())
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount != 1:
            raise DesignNotPending(f"El diseño {design_id} no está pendiente de aprobación")
        project = await _create_project(session, compiled, owner_id=approved_by)
        row.project_id = project.id
        await session.commit()
    except BaseException:
        await session.rollback()
        raise
    await session.refresh(row)
    return project


async def _create_project(
    session: AsyncSession, compiled: CompiledProject, *, owner_id: uuid.UUID,
) -> ProjectModel:
    """Proyecto, plantilla, perfiles y flujo. No hace `commit`."""
    project = ProjectModel(
        name=compiled.name,
        description=compiled.description,
        use_case_type=ProjectUseCaseType.GENERATED,
        owner_id=owner_id,
        is_system=False,
    )
    session.add(project)
    await session.flush()

    await generated.save_template(session, project.id, compiled.template, compiled.profiles)

    default_model = get_default_model()
    for agent in compiled.agents:
        session.add(AgentProfileModel(
            project_id=project.id,
            slug=agent.name,
            name=agent.name.replace("_", " ").title(),
            content=agent.content,
            model=agent.model or default_model,
            temperature=agent.temperature,
            rag_enabled=agent.rag_enabled,
            archetype=agent.archetype,
            review_threshold=agent.review_threshold,
            review_max_loops=agent.review_max_loops,
            is_builtin=True,
        ))

    flow = preloaded_flow(generated.build(project.id, compiled.template, compiled.profiles))
    session.add(SavedFlowModel(
        name=flow["name"][:255], author_id=owner_id, project_id=project.id,
        nodes=flow["nodes"], edges=flow["edges"], flow_sequence=flow["flow_sequence"],
    ))
    await session.flush()
    return project
