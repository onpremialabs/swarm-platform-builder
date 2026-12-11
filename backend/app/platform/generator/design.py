"""El documento de diseño de un proyecto: lo único que un modelo o una persona pueden escribir.

Es un esquema **cerrado** (SPEC-045, ADR-0015): identificadores del catálogo, parámetros
numéricos y texto. No hay campos para funciones, rutas, herramientas, colecciones ni nivel de
riesgo, y un campo no previsto invalida el diseño. Que los identificadores existan y que el
conjunto cumpla las reglas lo comprueba `validate.py`.
"""
from __future__ import annotations

from typing import Annotated, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


def _text(maximum: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=maximum)]


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class AgentDesign(_Closed):
    id: _text(64)                    # arquetipo del catálogo, o agente del equipo
    name: _text(64)                  # nombre del agente en el proyecto
    description: _text(500)
    instructions: _text(8000)


class ControlDesign(_Closed):
    id: _text(64)
    params: Dict[str, int] = Field(default_factory=dict)


class ProjectDesign(_Closed):
    name: _text(255)
    description: _text(1000)
    team: Optional[_text(64)] = None  # equipo del catálogo; sin él, arquetipos sueltos
    agents: List[AgentDesign]        # en orden de ejecución
    controls: List[ControlDesign]
