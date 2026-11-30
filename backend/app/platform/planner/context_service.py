"""Conversación de contexto persistida (SPEC-043 / T31.9, AC6, AC14).

Une el agente (`context_agent`) con `context_conversations`: crea o continúa la conversación
del artículo, aplica el **tope de turnos** y la **caducidad** (los dos de la plantilla,
`planner.context_max_turns` / `planner.context_ttl_minutes`) y deja cada turno con rol, texto,
modelo y fecha.

Reglas:
  - Una conversación `open` caducada (`expires_at`) pasa a `failed` con motivo `expired`; el
    mensaje que llegó tarde no se procesa (era respuesta a un diálogo que ya no existe) y el
    siguiente abre una conversación nueva.
  - `failed` es terminal; el siguiente mensaje abre otra. `ready` no se pisa en silencio:
    exige `restart=True`.
  - Si el LLM no responde no se persiste el turno de la persona (no consume tope).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Mapping, Optional, Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.context_conversation import ContextConversationModel
from app.platform.planner import context_agent
from app.platform.planner.config import PlannerConfig

EXPIRED = "expired"


class ContextConversationClosed(Exception):
    """Hay una conversación `ready` y no se pidió reiniciarla."""


@dataclass(frozen=True)
class TurnResponse:
    conversation_id: UUID
    status: str
    reply: Optional[str]
    context: Optional[Dict[str, Any]]
    reason: Optional[str]
    issues: Sequence[context_agent.ContextIssue]
    user_turns: int
    max_turns: int
    expires_at: datetime

    def as_dict(self) -> Dict[str, Any]:
        return {
            "conversation_id": str(self.conversation_id),
            "status": self.status,
            "reply": self.reply,
            "context": self.context,
            "reason": self.reason,
            "issues": [i.as_dict() for i in self.issues],
            "turns_used": self.user_turns,
            "max_turns": self.max_turns,
            "expires_at": self.expires_at.isoformat(),
        }


async def latest_conversation(session: AsyncSession, article_id: UUID) -> Optional[ContextConversationModel]:
    res = await session.execute(
        select(ContextConversationModel)
        .where(ContextConversationModel.article_id == article_id)
        .order_by(ContextConversationModel.created_at.desc())
        .limit(1)
    )
    return res.scalars().first()


def _turno(role: str, text: str, now: datetime, model: Optional[str] = None) -> Dict[str, Any]:
    t: Dict[str, Any] = {"role": role, "text": text, "at": now.isoformat()}
    if model:
        t["model"] = model
    return t


async def handle_turn(
    session: AsyncSession,
    *,
    article_id: UUID,
    project_id: UUID,
    user_id: Optional[UUID],
    message: str,
    config: PlannerConfig,
    article: Mapping[str, Any],
    rag_notes: Sequence[str] = (),
    questions: Sequence[str] = (),
    agent_settings: Optional[dict] = None,
    restart: bool = False,
    now: Optional[datetime] = None,
) -> TurnResponse:
    now = now or datetime.utcnow()
    conv = await latest_conversation(session, article_id)

    if conv is not None and conv.status == "open" and conv.expires_at <= now:
        conv.status = "failed"
        conv.failure_reason = f"{EXPIRED}: la conversación caducó tras {config.context_ttl_minutes} minutos de inactividad"
        conv.updated_at = now
        await session.commit()
        return _respuesta(conv, None, (), config)

    if conv is not None and conv.status == "ready" and not restart:
        raise ContextConversationClosed()
    if conv is None or conv.status != "open":
        conv = ContextConversationModel(
            article_id=article_id, project_id=project_id, user_id=user_id, status="open",
            turns=[], user_turns=0, created_at=now, updated_at=now,
            expires_at=now + timedelta(minutes=config.context_ttl_minutes),
        )

    previos: List[Dict[str, Any]] = list(conv.turns or [])
    outcome = await context_agent.run_turn(
        previos, message,
        user_turns_after=(conv.user_turns or 0) + 1, max_turns=config.context_max_turns,
        article=article, rag_notes=rag_notes, questions=questions, agent_settings=agent_settings,
    )

    session.add(conv)  # tras el LLM: si no responde, no queda una conversación vacía
    conv.turns = previos + [_turno("user", message, now), _turno("agent", outcome.reply, now, outcome.model)]
    conv.user_turns = (conv.user_turns or 0) + 1
    conv.status = outcome.status
    conv.context = outcome.context if outcome.status == "ready" else None
    conv.failure_reason = outcome.reason
    conv.updated_at = now
    conv.expires_at = now + timedelta(minutes=config.context_ttl_minutes)
    await session.commit()
    await session.refresh(conv)
    return _respuesta(conv, outcome.reply, outcome.issues, config)


def _respuesta(conv: ContextConversationModel, reply: Optional[str],
               issues: Sequence[context_agent.ContextIssue], config: PlannerConfig) -> TurnResponse:
    return TurnResponse(
        conversation_id=conv.id, status=conv.status, reply=reply,
        context=conv.context if conv.status == "ready" else None,
        reason=conv.failure_reason, issues=tuple(issues),
        user_turns=conv.user_turns or 0, max_turns=config.context_max_turns,
        expires_at=conv.expires_at,
    )
