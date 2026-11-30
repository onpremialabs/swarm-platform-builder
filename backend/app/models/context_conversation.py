"""context_conversations: diálogo del agente conversacional de contexto (SPEC-043 / T31.9).

Una fila por conversación de un artículo. `turns` guarda cada turno con rol, texto, modelo
(solo los del agente) y fecha; `context` es el objeto estructurado **ya validado** (nulo
mientras la conversación no cierre bien) y es lo único que se entrega al planificador: el
texto libre de `turns` nunca. `status`: `open` | `ready` | `failed` (con `failure_reason`).

`user_turns` cuenta los mensajes de la persona contra `planner.context_max_turns`;
`expires_at` es la caducidad por inactividad (`planner.context_ttl_minutes`), ambos de la
plantilla. Retención en `docs/governance/data-retention.md`.
"""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, JSON, String, Text,
    UUID as SA_UUID,
)

from app.core.database import Base

CONTEXT_STATUSES = ("open", "ready", "failed")


class ContextConversationModel(Base):
    __tablename__ = "context_conversations"
    __table_args__ = (
        Index("ix_context_conversations_article_created", "article_id", "created_at"),
        CheckConstraint("status IN ('open', 'ready', 'failed')",
                        name="ck_context_conversations_status"),
    )

    id = Column(SA_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # `CASCADE`: sin el artículo, su conversación no describe nada.
    article_id = Column(
        SA_UUID(as_uuid=True), ForeignKey("articles.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    project_id = Column(
        SA_UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False,
    )
    user_id = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    status = Column(String(16), nullable=False, default="open")
    #: [{role: user|agent, text, model?, at}]
    turns = Column(JSON, nullable=False, default=list)
    user_turns = Column(Integer, nullable=False, default=0)
    #: Contexto estructurado validado; nulo hasta que la conversación cierra en `ready`.
    context = Column(JSON)
    failure_reason = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
