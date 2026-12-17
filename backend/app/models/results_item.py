"""Datos de resultados que aporta el autor, con identificador estable y huella (SPEC-033 / T21.1).

Una fila por tabla o métrica del log de resultados que el autor subió (CSV/JSON/Markdown). El
identificador estable (`item_key`, p. ej. `T1`, `M3`) es el que cita el texto y el que la
compuerta coteja (AC5); la huella (`content_sha256`) es el SHA-256 del contenido canónico, así
que un cambio en los datos se ve aunque el identificador no cambie.

El aislamiento por proyecto es el del artículo (`article_id`, `CASCADE`): ninguna ruta lee estas
filas sin pasar antes por el artículo, que ya está autorizado por `get_project_context`.

Qué NO guarda: el fichero original. Solo el contenido ya extraído, recortado, y el nombre y la
huella del fichero de origen. Retención en `docs/governance/data-retention.md`.
"""
import hashlib
import json
from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict
from sqlalchemy import (
    CheckConstraint, Column, DateTime, ForeignKey, JSON, String, UniqueConstraint, UUID as SA_UUID,
)

from app.core.database import Base

RESULTS_ITEM_KINDS = ("table", "metric")


def content_sha256(content: object) -> str:
    """SHA-256 del contenido en forma canónica (claves ordenadas, sin espacios, UTF-8).

    Canónica para que dos lecturas del mismo dato den la misma huella con independencia del
    orden de las claves o del formato del fichero del que salió.
    """
    canonical = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ArticleResultsItemModel(Base):
    __tablename__ = "article_results_items"
    __table_args__ = (
        UniqueConstraint("article_id", "item_key", name="uq_article_results_items_key"),
        CheckConstraint("kind IN ('table', 'metric')", name="ck_article_results_items_kind"),
    )

    id = Column(SA_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # `CASCADE`: sin el artículo, sus datos de resultados no describen nada.
    article_id = Column(
        SA_UUID(as_uuid=True), ForeignKey("articles.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    #: Identificador estable dentro del artículo (`T1`, `M3`…), el que se cita en el texto.
    item_key = Column(String(32), nullable=False)
    kind = Column(String(16), nullable=False)
    #: Título o nombre de la métrica tal como venía en el log.
    label = Column(String(255), nullable=False, default="")
    #: Tabla (`{"columns": [...], "rows": [[...]]}`) o métrica (`{"value": ..., "unit": ...}`).
    content = Column(JSON, nullable=False)
    content_sha256 = Column(String(64), nullable=False)
    #: Fichero del que salió: nombre y huella del contenido subido (no se guarda el fichero).
    source_filename = Column(String(255))
    source_sha256 = Column(String(64))
    uploaded_by = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ResultsItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    article_id: UUID
    item_key: str
    kind: str
    label: str
    content: dict | list
    content_sha256: str
    source_filename: str | None = None
    source_sha256: str | None = None
    created_at: datetime
