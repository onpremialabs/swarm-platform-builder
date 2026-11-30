"""Validación de un plan propuesto contra el proyecto y `flow_rules` (SPEC-043 / T31.1, AC2 y AC4).

Un plan es una secuencia de nombres de agente. Es **ejecutable** solo si no tiene
ningún problema bloqueante; el llamador no debe pasar al motor un plan con
`valid=False`. Cada problema lleva el código de su regla y un motivo legible, para
que la respuesta y el reintento del LLM (AC3) los citen por regla.

Reglas, por código:
  - `empty_plan`, `unknown_agent`: la secuencia no está vacía y cada agente está en el catálogo.
  - `cycle`: un agente repetido. Una secuencia es lineal; volver a un agente es un ciclo
    (el bucle de revisión es del grafo de la plantilla, no del plan).
  - `missing_dependency` / `wrong_order`: las `flow_rules` de la plantilla, vía `validate_sequence`.
  - `missing_writer`: sin cuerpo, el plan debe incluir un redactor (AC4).
  - `must_end_with_closing_agent`: el plan termina en el agente que cierra la plantilla (AC4).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Sequence, Tuple

from app.platform.flow_validation import CYCLE, ERROR, FlowIssue, validate_sequence
from app.platform.planner.catalog import Catalog

EMPTY_PLAN = "empty_plan"
UNKNOWN_AGENT = "unknown_agent"
MISSING_WRITER = "missing_writer"
MUST_END_WITH_CLOSING_AGENT = "must_end_with_closing_agent"


@dataclass(frozen=True)
class PlanIssue:
    code: str
    severity: str
    message: str
    agents: Tuple[str, ...] = ()

    def as_dict(self) -> Dict[str, Any]:
        return {"code": self.code, "severity": self.severity,
                "message": self.message, "agents": list(self.agents)}


@dataclass(frozen=True)
class PlanValidation:
    sequence: Tuple[str, ...]
    issues: Tuple[PlanIssue, ...] = field(default_factory=tuple)

    @property
    def blocking(self) -> Tuple[PlanIssue, ...]:
        return tuple(i for i in self.issues if i.severity == ERROR)

    @property
    def valid(self) -> bool:
        return not self.blocking

    def as_dict(self) -> Dict[str, Any]:
        return {"valid": self.valid, "sequence": list(self.sequence),
                "issues": [i.as_dict() for i in self.issues]}


def _from_flow(issue: FlowIssue, sequence: Sequence[str]) -> PlanIssue:
    # `validate_sequence` señala nodos `#<posición>`; aquí se traducen a nombres.
    agentes = tuple(
        sequence[int(n[1:])] for n in issue.nodes
        if n.startswith("#") and n[1:].isdigit() and int(n[1:]) < len(sequence)
    )
    return PlanIssue(issue.code, issue.severity, issue.message, agentes)


def validate_plan(
    sequence: Sequence[str], catalog: Catalog, existing_output: bool = False
) -> PlanValidation:
    """Valida `sequence`. `existing_output`: el artículo ya tiene cuerpo (AC4)."""
    seq = tuple(str(a) for a in sequence)
    issues: List[PlanIssue] = []

    if not seq:
        return PlanValidation(seq, (PlanIssue(EMPTY_PLAN, ERROR, "El plan no tiene ningún agente"),))

    for agente in dict.fromkeys(seq):
        if not catalog.has(agente):
            issues.append(PlanIssue(
                UNKNOWN_AGENT, ERROR,
                f"'{agente}' no es un agente del proyecto '{catalog.project}'", (agente,),
            ))

    repetidos = tuple(a for a in dict.fromkeys(seq) if seq.count(a) > 1)
    if repetidos:
        issues.append(PlanIssue(
            CYCLE, ERROR, f"El plan repite agentes y forma un ciclo: {', '.join(repetidos)}", repetidos,
        ))

    issues += [_from_flow(i, seq) for i in validate_sequence(seq, catalog.rules, existing_output)]

    escritores = catalog.writer_agents
    if not existing_output and escritores and not set(seq) & set(escritores):
        issues.append(PlanIssue(
            MISSING_WRITER, ERROR,
            f"El artículo no tiene cuerpo: el plan debe incluir {' o '.join(escritores)}", escritores,
        ))

    cierre = catalog.closing_agent
    if cierre and seq[-1] != cierre:
        issues.append(PlanIssue(
            MUST_END_WITH_CLOSING_AGENT, ERROR,
            f"El plan debe terminar en '{cierre}' para que exista informe de compuerta", (cierre,),
        ))

    return PlanValidation(seq, tuple(issues))
