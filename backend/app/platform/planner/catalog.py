"""Catálogo cerrado de agentes del que el planificador puede elegir (SPEC-043 / T31.1).

El LLM propone un plan, pero **solo** con agentes que la plantilla del proyecto
declara: lo que no está aquí no existe para el planificador. El catálogo se
construye desde el `ProjectPackage` (agentes, capacidades, secuencia de la
plantilla, `flow_rules`) y, opcionalmente, desde los perfiles de BD del proyecto
(`model_profile`, SPEC-042).

Este módulo no importa ni nombra a ningún agente concreto: los roles que necesita
la validación (quién cierra, quién redacta) salen **de los datos de la plantilla**.
  - cierre: el último agente de `graph.sequence`;
  - redactores: los `any_of` de las reglas `requires` marcadas
    `satisfied_by_existing_output` (lo que un cuerpo ya escrito suple).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional, Tuple

from app.platform.flow_validation import NO_RULES, FlowRules


@dataclass(frozen=True)
class AgentEntry:
    name: str
    description: str = ""
    capabilities: Tuple[str, ...] = ()
    #: perfil de modelo que declara el perfil del agente (SPEC-042); `None` si no hay.
    model_profile: Optional[str] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "model_profile": self.model_profile,
        }


@dataclass(frozen=True)
class Catalog:
    project: str
    agents: Tuple[AgentEntry, ...]
    #: secuencia por defecto de la plantilla; define qué agente cierra el flujo.
    template_sequence: Tuple[str, ...] = ()
    rules: FlowRules = field(default=NO_RULES)

    def names(self) -> Tuple[str, ...]:
        return tuple(a.name for a in self.agents)

    def has(self, name: str) -> bool:
        return name in self.names()

    def get(self, name: str) -> Optional[AgentEntry]:
        return next((a for a in self.agents if a.name == name), None)

    @property
    def closing_agent(self) -> Optional[str]:
        """El agente que cierra el flujo de la plantilla (el que deja el informe de compuerta)."""
        return self.template_sequence[-1] if self.template_sequence else None

    @property
    def writer_agents(self) -> Tuple[str, ...]:
        """Agentes que producen el cuerpo: los que un cuerpo ya existente puede suplir."""
        vistos: list[str] = []
        for req in self.rules.requires:
            if req.satisfied_by_existing_output:
                vistos += [a for a in req.any_of if a not in vistos]
        return tuple(vistos)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "project": self.project,
            "agents": [a.as_dict() for a in self.agents],
            "template_sequence": list(self.template_sequence),
            "closing_agent": self.closing_agent,
            "writer_agents": list(self.writer_agents),
        }


def _model_profile(perfil: Any) -> Optional[str]:
    if isinstance(perfil, Mapping):
        valor = perfil.get("model_profile")
    else:
        valor = getattr(perfil, "model_profile", None)
    return str(valor) if valor else None


def build_catalog(package: Any, profiles: Optional[Mapping[str, Any]] = None) -> Catalog:
    """Catálogo de `package` (un `ProjectPackage`). `profiles`: nombre de agente → perfil de BD.

    Un perfil de BD de un agente que la plantilla no declara se ignora: el catálogo
    nunca crece por lo que haya en la base de datos.
    """
    perfiles = profiles or {}
    agentes = tuple(
        AgentEntry(
            name=a.name,
            description=a.description,
            capabilities=tuple(a.requires),
            model_profile=_model_profile(perfiles[a.name]) if a.name in perfiles else None,
        )
        for a in package.agents
    )
    return Catalog(
        project=package.slug,
        agents=agentes,
        template_sequence=tuple(package.graph.sequence),
        rules=package.flow_rules,
    )
