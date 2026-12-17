"""Article ORM model and related DTOs."""
from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator
import sqlalchemy as sa
from sqlalchemy import Boolean, Column, String, DateTime, UUID as SA_UUID, ForeignKey, Text, Enum as SA_Enum, JSON
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.enums import ArticleStatus, ScientificFormat


class ArticleModel(Base):
    """Article model."""
    __tablename__ = "articles"

    id = Column(SA_UUID(as_uuid=True), primary_key=True, default=uuid4)
    project_id = Column(SA_UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    title = Column(String(512), nullable=False)
    body = Column(Text, default="", nullable=False)
    status = Column(SA_Enum(ArticleStatus), default=ArticleStatus.DRAFT, nullable=False, index=True)
    scientific_format = Column(SA_Enum(ScientificFormat), default=ScientificFormat.NONE)
    # Paper-layout metadata (title block + abstract). authors is a list of
    # {"name": str, "affiliation": str, "email": str} dicts.
    authors = Column(JSON, default=list, nullable=False)
    abstract = Column(Text, default="", nullable=False)
    # Self-contained printable HTML produced by the Publicador (paper layout).
    paper_html = Column(Text, default="", nullable=False)
    # Per-article paper theme: {"font", "accent_color", "columns"}. Values come
    # from the allowlists in paper_layout; it overrides the format preset and the
    # project theme (SPEC-022/T11.2). Empty dict = inherit everything.
    theme = Column(JSON, default=dict, nullable=False)
    # Tipo de paper (SPEC-046): `NULL` = el tipo por defecto de la plantilla. Solo lo cambia una
    # ejecución del pipeline. Con él se guardan la descripción y los componentes de la ejecución.
    paper_type = Column(String(50))
    run_description = Column(Text)
    components = Column(JSON(none_as_null=True))  # [{"name", "status": implemented|planned}]
    # Propuesta del autor (SPEC-046/AC21): como mucho una por artículo. Vive aquí y no en la
    # biblioteca ni en el RAG a propósito: lo que no está en ninguno de los dos no se puede citar.
    proposal_filename = Column(String(255))
    proposal_text = Column(Text)
    proposal_uploaded_at = Column(DateTime)
    # Tablas extraídas de la propuesta con la revisión de la persona (T34.8): lista de dicts, ver
    # `platform/proposal_tables.py`. `NULL` = sin propuesta o sin tablas.
    proposal_tables = Column(JSON(none_as_null=True))
    # Ficha del estudio (SPEC-033/T21.1): tipo de estudio, guía de reporte y pregunta, más lo
    # opcional. Se valida en la API (T21.2); `NULL` = artículo sin ficha. Los datos de resultados
    # viven aparte, en `article_results_items`.
    study_brief = Column(JSON(none_as_null=True))
    author_id = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    cover_url = Column(String(1024))
    rejection_comment = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    published_at = Column(DateTime)
    # Autor humano responsable declarado (FW V13). Nulo hasta que se declara; sin
    # él no se puede aprobar (SPEC-032/AC8).
    responsible_author_id = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    # Aprobación humana explícita: quién, cuándo y qué texto (huella SHA-256).
    approved_by = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    approved_at = Column(DateTime)
    approved_text_sha256 = Column(String(64))
    # La aprobación la dio quien lanzó el pipeline (SPEC-032/AC18, ADR-0013): sin revisión independiente.
    self_approved = Column(Boolean, default=False, nullable=False, server_default=sa.false())

    author = relationship("UserModel", foreign_keys=[author_id], lazy="select")


class CreateArticleDTO(BaseModel):
    """Create article request."""
    title: str = Field(..., min_length=1, max_length=512)
    body: str = Field(default="")
    project_id: UUID | None = None


class AuthorDTO(BaseModel):
    """A single author entry for the paper title block."""
    name: str = Field(..., min_length=1, max_length=255)
    affiliation: str = Field(default="", max_length=512)
    email: str = Field(default="", max_length=255)


class ThemeDTO(BaseModel):
    """User-chosen paper theme. Values are validated against the allowlists in
    paper_layout (unknown ones are dropped there), so this stays permissive and
    the layout module remains the single source of truth for what is allowed."""
    font: str | None = None
    accent_color: str | None = None
    columns: int | None = None


class UpdateArticleDTO(BaseModel):
    """Update article request."""
    title: str | None = None
    body: str | None = None
    scientific_format: ScientificFormat | None = None
    authors: list[AuthorDTO] | None = None
    abstract: str | None = None
    theme: ThemeDTO | None = None


class ArticleResponse(BaseModel):
    """Article response."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID | None = None
    title: str
    body: str
    status: ArticleStatus
    scientific_format: ScientificFormat
    authors: list = []
    abstract: str | None = None
    theme: dict = {}
    author_id: UUID
    author_name: str | None = None
    reviewer_id: UUID | None
    cover_url: str | None
    rejection_comment: str | None
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None
    responsible_author_id: UUID | None = None
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    self_approved: bool = False
    paper_type: str | None = None
    study_brief: dict | None = None

    @field_validator('authors', mode='before')
    @classmethod
    def _coerce_authors(cls, v):
        """Legacy rows store NULL for authors; coerce to an empty list."""
        return v if isinstance(v, list) else []

    @field_validator('theme', mode='before')
    @classmethod
    def _coerce_theme(cls, v):
        """Rows created before the theme column store NULL; coerce to {}."""
        return v if isinstance(v, dict) else {}


class ArticleListResponse(BaseModel):
    """List articles response."""
    items: list[ArticleResponse]
    total: int
    page: int
    size: int
    pages: int
