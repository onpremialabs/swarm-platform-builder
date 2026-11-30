"""agent_plans: plan de agentes propuesto, editado y aprobado (SPEC-043 / T31.4, AC10, AC15).

Una fila por **versión** del plan de un artículo. Editar no pisa la fila: la anterior pasa a
`superseded` (con `superseded_by`/`superseded_at`) y nace otra `proposed` cuyo `edits` arrastra
todo el historial (cada edición con su diff, quién y cuándo). Así la traza de un plan se lee
entera desde su última fila.

  - `plan`: `{"agents": [{"agent", "reason", "model"?}], "rationale"}`.
  - `context_digest`: el contexto que recibió el planificador **sin datos personales** (campos
    estructurados; de las respuestas solo las preguntas; correos y teléfonos enmascarados).
  - `validation`: `{"plan": <PlanValidation>, "rules": [<resultado de cada regla>], "rag": ...,
    "ready_to_launch": bool}`.
  - `questions`: las preguntas que el planificador hizo (claves de las respuestas).
  - `edits`: `[{at, by, from_plan_id, diff}]`.
  - `launches`: cada intento de ejecutar el plan por `plan_id` (T31.5): `[{at, by, outcome:
    launched|denied, resume, sequence, models, ignored_client_sequence, reasons}]`.
Retención en `docs/governance/data-retention.md`.
"""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint, Column, DateTime, ForeignKey, Index, JSON, String, text,
    UUID as SA_UUID,
)

from app.core.database import Base

PLAN_STATUSES = ("proposed", "approved", "superseded")


class AgentPlanModel(Base):
    __tablename__ = "agent_plans"
    __table_args__ = (
        Index("ix_agent_plans_article_created", "article_id", "created_at"),
        CheckConstraint("status IN ('proposed', 'approved', 'superseded')",
                        name="ck_agent_plans_status"),
    )

    id = Column(SA_UUID(as_uuid=True), primary_key=True, default=uuid4)
    article_id = Column(
        SA_UUID(as_uuid=True), ForeignKey("articles.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    project_id = Column(
        SA_UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False,
    )
    plan = Column(JSON, nullable=False)
    context_digest = Column(JSON, nullable=False, default=dict)
    model = Column(String(128))
    validation = Column(JSON, nullable=False, default=dict)
    questions = Column(JSON, nullable=False, default=list)
    edits = Column(JSON, nullable=False, default=list)
    launches = Column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    status = Column(String(16), nullable=False, default="proposed")
    created_by = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    approved_by = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    approved_at = Column(DateTime)
    superseded_by = Column(SA_UUID(as_uuid=True))
    superseded_at = Column(DateTime)
