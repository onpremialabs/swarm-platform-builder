"""Agent run ORM model and DTOs."""
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, String, DateTime, UUID as SA_UUID, ForeignKey, Text, Integer, JSON

from app.core.database import Base


class AgentRunModel(Base):
    """Agent execution run tracking model."""
    __tablename__ = "agent_runs"

    run_id = Column(SA_UUID(as_uuid=True), primary_key=True, default=uuid4)
    agent_name = Column(String(64), nullable=False)
    article_id = Column(SA_UUID(as_uuid=True), ForeignKey("articles.id", ondelete="SET NULL"), index=True)
    author_id = Column(SA_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True)
    status = Column(String(16), default="running", nullable=False, index=True)
    input_payload = Column(JSON, default=dict, nullable=False)
    output_payload = Column(JSON)
    tokens_used = Column(Integer, default=0, nullable=False)
    error_message = Column(Text)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    finished_at = Column(DateTime)


#: Límites de la lista de componentes (SPEC-046/AC22). La interfaz los lee de
#: `GET /flows/paper-types` para no copiarlos.
MAX_COMPONENTS = 50
MAX_COMPONENT_NAME = 200


class RunComponent(BaseModel):
    """Componente del sistema con el estado que declara la persona (SPEC-046/AC7, AC22)."""
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=MAX_COMPONENT_NAME)
    status: Literal["implemented", "planned"] = "planned"


class AgentRunRequest(BaseModel):
    """Request for running the agent pipeline."""
    flow_sequence: list[str] = Field(default_factory=list)
    agent_settings: dict[str, dict] = Field(default={})
    keywords: list[str] = Field(default=[])
    context_description: str = Field(default="")
    article_outline: str = Field(default="")
    # SPEC-043 / T31.5: ejecutar el plan aprobado. Con `plan_id` la secuencia sale del plan
    # y `flow_sequence` (si llega) se ignora; sin él, el comportamiento de siempre.
    plan_id: UUID | None = None
    # SPEC-046: sin `paper_type` se usa el del artículo (o el por defecto). `components`
    # ausente conserva la lista guardada; `[]` la vacía.
    paper_type: str | None = None
    components: list[RunComponent] | None = Field(default=None, max_length=MAX_COMPONENTS)


class AgentRunDetailResponse(BaseModel):
    """Detailed response of a single agent run step."""
    model_config = ConfigDict(from_attributes=True)

    run_id: UUID
    agent_name: str
    article_id: UUID | None
    author_id: UUID | None
    status: str
    input_payload: dict | None = None
    output_payload: dict | None = None
    tokens_used: int
    error_message: str | None = None
    started_at: datetime
    finished_at: datetime | None = None


class AgentRunListResponse(BaseModel):
    """Response containing a list of agent runs."""
    runs: list[AgentRunDetailResponse]
