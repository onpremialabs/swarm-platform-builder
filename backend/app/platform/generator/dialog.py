"""El diálogo de un diseño, turno a turno (SPEC-045 / T33.7, AC6, AC9).

Un diseño empieza `open`. En cada turno la persona escribe y/o responde preguntas de riesgo;
la plataforma pregunta **solo lo que falta**. Con todo, pide la propuesta y el diseño pasa a
`proposed`. Pasa a `failed`, con motivo, si se agota el tope de turnos o si el modelo no
produce un diseño válido. Nada se rellena por defecto.

Si el modelo no responde se lanza `DesignerUnavailable` y no se guarda el turno.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.project_design import DESIGN_FAILED, DESIGN_OPEN, ProjectDesignModel
from app.platform import metrics
from app.platform.generator import creation, designer
from app.platform.generator.catalog import RISK_LEVELS, get_catalog
from app.platform.generator.risk import QUESTIONS, RiskError, assess

TURNS_EXHAUSTED = "turns_exhausted"
INVALID_PROPOSAL = "invalid_proposal"


def _check_risk(answers: Mapping[str, Any], requested: Optional[str]) -> None:
    """Rechaza antes de gastar un turno lo que no se podría aceptar después."""
    unknown = sorted(set(answers) - set(QUESTIONS))
    if unknown or not all(isinstance(v, bool) for v in answers.values()):
        raise RiskError("invalid_risk_answers",
                        f"Las preguntas de riesgo son {', '.join(QUESTIONS)} y se responden sí o no")
    if requested is not None and requested not in RISK_LEVELS:
        raise RiskError("unknown_risk_level",
                        f"Nivel de riesgo desconocido {requested!r}: usa {', '.join(RISK_LEVELS)}")
    if set(answers) == set(QUESTIONS):
        assess(answers, requested)           # no se puede bajar del calculado


def user_turns(row: ProjectDesignModel) -> int:
    return sum(1 for t in row.answers.get("turns", []) if t["role"] == "user")


def _turn(role: str, text: str) -> Dict[str, str]:
    return {"role": role, "text": text, "at": datetime.utcnow().isoformat()}


async def open_design(
    session: AsyncSession, *, description: str, created_by: uuid.UUID,
    risk_answers: Optional[Mapping[str, bool]] = None, requested_risk: Optional[str] = None,
) -> ProjectDesignModel:
    """Abre un diseño con la descripción, que cuenta como primer turno. No hace `commit`."""
    risk = dict(risk_answers or {})
    _check_risk(risk, requested_risk)
    row = ProjectDesignModel(
        description=description,
        answers={"risk": risk, "needs": {}, "turns": [_turn("user", description)]},
        requested_risk=requested_risk,
        changes=[],
        status=DESIGN_OPEN,
        catalog_version=get_catalog().version,
        created_by=created_by,
    )
    await _advance(row)
    session.add(row)
    await session.flush()
    metrics.observe_project_design("started")
    return row


async def take_turn(
    session: AsyncSession, design_id: uuid.UUID, *, message: str = "",
    risk_answers: Optional[Mapping[str, bool]] = None,
) -> ProjectDesignModel:
    """Un turno más de un diseño abierto. No hace `commit`."""
    row = await session.get(ProjectDesignModel, design_id)
    if row is None:
        raise creation.DesignNotFound(f"No existe el diseño {design_id}")
    if row.status != DESIGN_OPEN:
        raise creation.DesignNotPending(f"El diseño {design_id} ya no admite respuestas")
    risk = {**row.answers.get("risk", {}), **(risk_answers or {})}
    _check_risk(risk, row.requested_risk)
    # Dict nuevo: SQLAlchemy no detecta que se mute una columna JSON.
    row.answers = {**row.answers, "risk": risk,
                   "turns": [*row.answers.get("turns", []), _turn("user", message)]}
    await _advance(row)
    await session.flush()
    return row


def _fail(row: ProjectDesignModel, code: str, reason: str, issues: List[dict]) -> None:
    row.status = DESIGN_FAILED
    row.answers = {**row.answers, "failure": {"code": code, "reason": reason, "issues": issues}}
    metrics.observe_project_design("failed", code)


async def _advance(row: ProjectDesignModel) -> None:
    texts = [t["text"] for t in row.answers["turns"] if t["role"] == "user" and t["text"]]
    needs = await designer.extract_needs(texts, row.answers.get("needs", {}))
    risk = row.answers.get("risk", {})
    row.answers = {**row.answers, "needs": needs}

    missing = [k for k in designer.NEEDS if k not in needs]
    unanswered = [k for k in QUESTIONS if k not in risk]
    if missing or unanswered:
        limit = settings.PROJECT_GENERATOR_MAX_TURNS
        if user_turns(row) >= limit:
            pending = [designer.NEEDS[k][0] for k in missing] + [QUESTIONS[k] for k in unanswered]
            _fail(row, TURNS_EXHAUSTED,
                  f"Se agotó el tope de {limit} turnos sin: {'; '.join(pending)}", [])
            return
        questions = [designer.NEEDS[k][1] for k in missing] + [QUESTIONS[k] for k in unanswered]
        row.answers = {**row.answers,
                       "turns": [*row.answers["turns"], _turn("assistant", "\n".join(questions))]}
        return

    try:
        proposal = await designer.propose(needs, texts, risk, row.requested_risk)
    except designer.ProposalFailed as error:
        metrics.observe_project_design("retry")
        _fail(row, INVALID_PROPOSAL, error.reason, [i.as_dict() for i in error.issues])
        return
    if proposal.attempts > 1:
        metrics.observe_project_design("retry")
    creation.attach_proposal(
        row, proposal.validation, proposal=proposal.raw, model=proposal.model)
    metrics.observe_project_design("proposed")
