"""project_designs: cómo se generó un proyecto (SPEC-045 / T33.6, AC13, AC16).

Una fila por diseño. Mientras no se aprueba, es lo **único** que existe: ni proyecto, ni
agentes, ni flujo.

  - `status`: `open` (diálogo en curso), `proposed`, `approved` o `failed`.
  - `description` y `answers`: lo que pidió la persona (`answers["risk"]`: sus respuestas a las
    preguntas de riesgo; `turns`: el diálogo; `needs`: citas literales suyas; `failure`: por
    qué no hubo propuesta).
  - `proposal`: lo que propuso el modelo, tal cual; no se modifica.
  - `design`: el diseño vigente, con las ediciones aplicadas. Es el que se compila.
  - `changes`: `[{at, by, changes: [{field, before, after}]}]`.
  - `risk`: nivel calculado, el aplicado y las preguntas que lo motivan.
  - `model` y `catalog_version`: con qué se propuso.
  - `approved_by` / `approved_at` / `project_id`: quién aprobó, cuándo y qué proyecto salió.

Retención en `docs/governance/data-retention.md`.
"""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text, UUID as SA_UUID

from app.core.database import Base

DESIGN_OPEN = "open"
DESIGN_PROPOSED = "proposed"
DESIGN_FAILED = "failed"
DESIGN_APPROVED = "approved"


class ProjectDesignModel(Base):
    __tablename__ = "project_designs"

    id = Column(SA_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # Si el proyecto se borra, la traza queda sin él y caduca con su ventana de retención.
    project_id = Column(SA_UUID(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"),
                        unique=True, index=True)
    description = Column(Text, nullable=False)
    answers = Column(JSON, nullable=False, default=dict)
    requested_risk = Column(String(16))
    # Vacíos mientras el diseñador no haya propuesto nada.
    proposal = Column(JSON)
    design = Column(JSON)
    model = Column(String(128))
    risk = Column(JSON)
    changes = Column(JSON, nullable=False, default=list)
    status = Column(String(16), nullable=False, default=DESIGN_PROPOSED)
    catalog_version = Column(Integer, nullable=False)
    created_by = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    approved_by = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    approved_at = Column(DateTime)
