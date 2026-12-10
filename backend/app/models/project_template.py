"""Plantilla de un proyecto generado, guardada en la base (SPEC-045 / T33.4)."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, UUID as SA_UUID

from app.core.database import Base


class ProjectTemplateModel(Base):
    """Plantilla compilada y perfiles de un proyecto generado: uno por proyecto."""
    __tablename__ = "project_templates"

    id = Column(SA_UUID(as_uuid=True), primary_key=True, default=uuid4)
    project_id = Column(SA_UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                        nullable=False, unique=True, index=True)
    # El mismo mapa que un `template.yaml`.
    template = Column(JSON, nullable=False)
    # nombre de agente → contenido de su `.agent.md`.
    profiles = Column(JSON, nullable=False)
    schema_version = Column(Integer, nullable=False)
    catalog_version = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
