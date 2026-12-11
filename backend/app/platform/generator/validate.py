"""Validación determinista de un diseño, sin LLM (SPEC-045 / T33.5, AC8, AC10, AC11, AC19).

`validate_design` devuelve **todos** los incumplimientos, cada uno con el código de su regla y
un motivo legible: los lee la persona (AC12) y el reintento del diseñador (AC9). Un diseño solo
se puede compilar si `valid` es verdadero.

Hay dos formas de componer:

* **Arquetipos** sueltos. Cada control obligatorio que necesite un arquetipo obliga a tenerlo:
  con riesgo `medium` no basta con omitir el revisor para librarse del bucle de revisión.
* **Un equipo** (hoy, el de papers). Sus agentes, su orden, los parámetros de sus controles y
  las reglas de flujo son los de su plantilla empaquetada.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

from pydantic import ValidationError

from app.modules.agents.domain.entities import AgentState
from app.platform.flow_validation import ERROR, FlowRules, Requirement, validate_sequence
from app.platform.generator.catalog import RISK_LEVELS, GeneratorCatalog, Team, get_catalog
from app.platform.generator.design import ControlDesign, ProjectDesign
from app.platform.generator.minimums import ALWAYS_REQUIRED_CONTROLS
from app.platform.generator.risk import RiskAssessment, RiskError, assess
from app.platform.projects import loader

MIN_AGENTS = 1
MAX_AGENTS = 6

REVIEW_LOOP = "review_loop"
SOURCE_ABSTENTION = "source_abstention"
#: Clave del estado en la que se entrega el documento: quien la escribe es un redactor.
_DOCUMENT = "draft_text"

# El nombre de un agente acaba siendo un nodo del grafo y un fichero (`projects/generated.py`).
_AGENT_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


@dataclass(frozen=True)
class DesignIssue:
    code: str
    message: str
    subject: str = ""                # agente, control o campo afectado
    severity: str = ERROR

    def as_dict(self) -> Dict[str, str]:
        return {"code": self.code, "message": self.message,
                "subject": self.subject, "severity": self.severity}


@dataclass(frozen=True)
class DesignValidation:
    issues: Tuple[DesignIssue, ...] = ()
    risk: Optional[RiskAssessment] = None
    #: control que no se puede quitar → por qué está.
    required_controls: Mapping[str, str] = field(default_factory=dict)
    #: el diseño con todos los parámetros resueltos; solo si es válido.
    design: Optional[ProjectDesign] = None

    @property
    def valid(self) -> bool:
        return self.design is not None

    def codes(self) -> set:
        return {i.code for i in self.issues}

    def as_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "issues": [i.as_dict() for i in self.issues],
            "risk": self.risk.as_dict() if self.risk else None,
            "required_controls": dict(self.required_controls),
        }


def _reviewer_archetype(catalog: GeneratorCatalog) -> str:
    return catalog.controls[REVIEW_LOOP].requires_archetype


def required_controls(
    design: ProjectDesign, level: str, catalog: Optional[GeneratorCatalog] = None,
) -> Dict[str, str]:
    """Controles que `design` tiene que llevar con riesgo `level`, cada uno con su motivo."""
    catalog = catalog or get_catalog()
    required = {c: "Va en todos los proyectos generados." for c in ALWAYS_REQUIRED_CONTROLS}
    for control in catalog.controls.values():
        if control.mandatory_at(level):
            required.setdefault(
                control.id, f"Obligatorio con riesgo '{control.mandatory_from}' o superior.")
    team = catalog.teams.get(design.team) if design.team else None
    if team:
        for control_id in team.controls:
            required.setdefault(control_id, f"Forma parte del equipo '{team.id}'.")
    elif any(a.id == _reviewer_archetype(catalog) for a in design.agents):
        required.setdefault(REVIEW_LOOP, "El diseño tiene un revisor, que siempre trabaja con su bucle.")
    return required


def add_mandatory_controls(
    design: ProjectDesign, level: str, catalog: Optional[GeneratorCatalog] = None,
) -> ProjectDesign:
    """El diseño con los controles obligatorios que le faltaban, con sus valores por defecto.

    No añade agentes: si un control necesita uno que no está, lo dice la validación.
    """
    declared = {c.id for c in design.controls}
    missing = [ControlDesign(id=c) for c in required_controls(design, level, catalog) if c not in declared]
    return design.model_copy(update={"controls": [*design.controls, *missing]})


def _team_params(team: Team) -> Dict[str, Dict[str, int]]:
    """Parámetros que fija la plantilla del equipo; no se eligen."""
    package = loader.load(team.template)
    loop = package.graph.loops[0]
    return {
        REVIEW_LOOP: {"threshold": int(loop.threshold), "max_loops": loop.max_loops},
        SOURCE_ABSTENTION: {"min_sources": package.research.min_sources},
    }


def _schema_issues(error: ValidationError) -> List[DesignIssue]:
    issues = []
    for detail in error.errors():
        where = ".".join(str(p) for p in detail["loc"])
        if detail["type"] == "extra_forbidden":
            issues.append(DesignIssue(
                "unknown_field", f"El campo '{where}' no existe en un diseño", where))
        else:
            issues.append(DesignIssue(
                "invalid_field", f"El campo '{where or 'diseño'}' no es válido: {detail['msg']}", where))
    return issues


def _archetype_agents(design: ProjectDesign, catalog: GeneratorCatalog) -> List[DesignIssue]:
    issues = []
    names = [a.name for a in design.agents]
    for agent in design.agents:
        if agent.id not in catalog.archetypes:
            issues.append(DesignIssue(
                "unknown_agent", f"'{agent.id}' no es un agente del catálogo", agent.id))
        if agent.name in AgentState.__annotations__:
            # LangGraph no admite un nodo que se llame como una clave del estado.
            issues.append(DesignIssue(
                "reserved_agent_name",
                f"El nombre '{agent.name}' está reservado por el motor: usa otro", agent.name))
        elif not _AGENT_NAME.match(agent.name):
            issues.append(DesignIssue(
                "invalid_agent_name",
                f"El nombre '{agent.name}' no vale: minúsculas sin acentos, números y '_', "
                "empezando por letra", agent.name))
    for name in dict.fromkeys(names):
        if names.count(name) > 1:
            issues.append(DesignIssue(
                "duplicate_agent_name", f"Hay más de un agente que se llama '{name}'", name))
    return issues


def _archetype_flow(
    design: ProjectDesign, catalog: GeneratorCatalog, active_controls: set,
) -> List[DesignIssue]:
    sequence = [a.id for a in design.agents if a.id in catalog.archetypes]
    writers = tuple(a.id for a in catalog.archetypes.values() if _DOCUMENT in a.writes)
    reviewer = _reviewer_archetype(catalog)
    # Quien lee el documento necesita que alguien lo haya escrito antes.
    rules = [Requirement(a.id, writers) for a in catalog.archetypes.values() if _DOCUMENT in a.reads]
    source = catalog.controls[SOURCE_ABSTENTION].requires_archetype
    if SOURCE_ABSTENTION in active_controls and source in sequence:
        # Abstenerse después de haber escrito no sirve de nada.
        rules += [Requirement(writer, (source,)) for writer in writers]
    issues = [
        DesignIssue(i.code, i.message, sequence[int(i.nodes[0][1:])], i.severity)
        for i in validate_sequence(sequence, FlowRules(requires=tuple(rules), orphans=None))
    ]
    if sequence.count(reviewer) > 1:
        issues.append(DesignIssue(
            "too_many_reviewers", "Solo puede haber un revisor: las vueltas se cuentan una vez", reviewer))
    if reviewer in sequence and set(writers) & set(sequence[sequence.index(reviewer) + 1:]):
        issues.append(DesignIssue(
            "unreviewed_output", "Lo que se escribe después del revisor queda sin revisar", reviewer))
    return issues


def _team_agents(design: ProjectDesign, team: Team) -> List[DesignIssue]:
    issues = []
    ids = [a.id for a in design.agents]
    for agent in design.agents:
        if agent.id not in team.agents:
            issues.append(DesignIssue(
                "unknown_agent",
                f"'{agent.id}' no es del equipo '{team.id}' ({', '.join(team.agents)})", agent.id))
        elif agent.name != agent.id:
            issues.append(DesignIssue(
                "team_agent_renamed",
                f"En el equipo '{team.id}' el agente '{agent.id}' no cambia de nombre", agent.id))
    for agent_id in dict.fromkeys(ids):
        if ids.count(agent_id) > 1:
            issues.append(DesignIssue(
                "duplicate_agent_name", f"El agente '{agent_id}' está repetido", agent_id))
    positions = [team.agents.index(i) for i in ids if i in team.agents]
    if positions != sorted(positions):
        issues.append(DesignIssue(
            "wrong_order", f"El equipo '{team.id}' trabaja en este orden: {', '.join(team.agents)}", team.id))
    return issues


def _team_flow(design: ProjectDesign, team: Team) -> List[DesignIssue]:
    sequence = [a.id for a in design.agents if a.id in team.agents]
    return [
        DesignIssue(i.code, i.message, sequence[int(i.nodes[0][1:])], i.severity)
        for i in validate_sequence(sequence, loader.load(team.template).flow_rules)
    ]


def _missing_agents(
    design: ProjectDesign, team: Optional[Team], catalog: GeneratorCatalog, required: Mapping[str, str],
) -> List[DesignIssue]:
    present = {a.id for a in design.agents}
    issues = []
    if team:
        needed = {agent: f"El equipo '{team.id}' no funciona sin '{agent}'" for agent in team.required_agents}
        for control_id in required:
            for agent in team.control_agents.get(control_id, ()):
                needed.setdefault(agent, f"El control '{control_id}' necesita al agente '{agent}'")
    else:
        needed = {}
        for control_id in required:
            control = catalog.controls[control_id]
            if control.requires_archetype:
                needed.setdefault(
                    control.requires_archetype,
                    f"El control '{control_id}' es obligatorio y necesita un agente "
                    f"'{control.requires_archetype}'")
    for agent, reason in needed.items():
        if agent not in present:
            issues.append(DesignIssue("missing_required_agent", reason, agent))
    return issues


def _controls(
    design: ProjectDesign, team: Optional[Team], catalog: GeneratorCatalog, required: Mapping[str, str],
) -> Tuple[List[DesignIssue], List[ControlDesign]]:
    """Problemas de los controles declarados, y esos controles con sus parámetros resueltos."""
    issues: List[DesignIssue] = []
    resolved: List[ControlDesign] = []
    fixed = _team_params(team) if team else {}
    present = {a.id for a in design.agents}
    seen: set = set()
    for declared in design.controls:
        control = catalog.controls.get(declared.id)
        if control is None:
            issues.append(DesignIssue(
                "unknown_control", f"'{declared.id}' no es un control del catálogo", declared.id))
            continue
        if control.id in seen:
            issues.append(DesignIssue(
                "duplicate_control", f"El control '{control.id}' está repetido", control.id))
            continue
        seen.add(control.id)

        if control.requires_team and design.team != control.requires_team:
            issues.append(DesignIssue(
                "control_not_applicable",
                f"El control '{control.id}' solo existe con el equipo '{control.requires_team}'",
                control.id))
        elif (not team and control.requires_archetype and control.requires_archetype not in present
              and control.id not in required):   # si es obligatorio, lo que falta es el agente
            issues.append(DesignIssue(
                "control_not_applicable",
                f"El control '{control.id}' necesita un agente '{control.requires_archetype}'",
                control.id))

        params = {name: param.default for name, param in control.params.items()}
        params.update(fixed.get(control.id, {}))
        for name, value in declared.params.items():
            subject = f"{control.id}.{name}"
            limit = control.params.get(name)
            if limit is None:
                issues.append(DesignIssue(
                    "unknown_param", f"El control '{control.id}' no tiene el parámetro '{name}'", subject))
            elif not limit.minimum <= value <= limit.maximum:
                issues.append(DesignIssue(
                    "param_out_of_bounds",
                    f"'{subject}' debe estar entre {limit.minimum} y {limit.maximum} (recibido {value})",
                    subject))
            elif name in fixed.get(control.id, {}) and value != fixed[control.id][name]:
                issues.append(DesignIssue(
                    "team_param_fixed",
                    f"En el equipo '{team.id}', '{subject}' vale {fixed[control.id][name]} y no se cambia",
                    subject))
            else:
                params[name] = value
        resolved.append(ControlDesign(id=control.id, params=params))

    for control_id, reason in required.items():
        if control_id not in seen:
            issues.append(DesignIssue(
                "missing_control", f"Falta el control obligatorio '{control_id}'. {reason}", control_id))
    return issues, resolved


def validate_design(
    raw: Any,
    risk_answers: Mapping[str, Any],
    requested_risk: Optional[str] = None,
    *,
    catalog: Optional[GeneratorCatalog] = None,
) -> DesignValidation:
    """Valida el diseño `raw` (JSON ya leído).

    `risk_answers` y `requested_risk` vienen de la persona, aparte del diseño: el modelo no
    puede fijarlos.
    """
    catalog = catalog or get_catalog()
    issues: List[DesignIssue] = []

    risk: Optional[RiskAssessment] = None
    try:
        risk = assess(risk_answers, requested_risk)
    except RiskError as error:
        issues.append(DesignIssue(error.code, str(error), "risk"))
        if error.code != "invalid_risk_answers":
            risk = assess(risk_answers)      # se sigue comprobando con el nivel calculado
    level = risk.level if risk else RISK_LEVELS[0]

    try:
        design = ProjectDesign.model_validate(raw)
    except ValidationError as error:
        return DesignValidation(tuple(issues + _schema_issues(error)), risk)

    team = None
    if design.team is not None:
        team = catalog.teams.get(design.team)
        if team is None:
            issues.append(DesignIssue(
                "unknown_team", f"'{design.team}' no es un equipo del catálogo", design.team))
            return DesignValidation(tuple(issues), risk)

    if not MIN_AGENTS <= len(design.agents) <= MAX_AGENTS:
        issues.append(DesignIssue(
            "agent_count",
            f"Un proyecto tiene entre {MIN_AGENTS} y {MAX_AGENTS} agentes (hay {len(design.agents)})",
            "agents"))

    required = required_controls(design, level, catalog)
    if team:
        issues += _team_agents(design, team) + _team_flow(design, team)
    else:
        active = set(required) | {c.id for c in design.controls}
        issues += _archetype_agents(design, catalog) + _archetype_flow(design, catalog, active)
    issues += _missing_agents(design, team, catalog, required)
    control_issues, controls = _controls(design, team, catalog, required)
    issues += control_issues

    valid = not any(i.severity == ERROR for i in issues)
    return DesignValidation(
        tuple(issues), risk, required,
        design.model_copy(update={"controls": controls}) if valid else None,
    )
