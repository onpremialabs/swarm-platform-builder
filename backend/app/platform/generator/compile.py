"""Compilador: de un diseño válido a la plantilla que el motor ya entiende (SPEC-045 / T33.6).

Es determinista y no usa ningún modelo. Del diseño solo toma **texto** (nombres, descripciones
e instrucciones), la lista ordenada de identificadores y los parámetros ya acotados. Todo lo
que decide qué se ejecuta —función, capacidades, compuerta, grafo de un equipo— sale del
catálogo o de la plantilla empaquetada del equipo (AC7, AC19).

El texto del diseño nunca se interpreta: va al cuerpo del perfil, o a un escalar YAML en el
que no puede cerrar la cabecera (`_quoted`).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple

import yaml

from app.platform.generator.catalog import GeneratorCatalog, Team, get_catalog
from app.platform.generator.design import AgentDesign, ProjectDesign
from app.platform.generator.validate import (
    REVIEW_LOOP, SOURCE_ABSTENTION, DesignValidation, validate_design,
)
from app.platform.projects import loader, profiles
from app.platform.projects.guides import render_for_agent

USE_CASE_TYPE = "generated"
_INSTRUCTIONS_HEADING = "## Instrucciones de este proyecto"


class InvalidDesign(ValueError):
    """El diseño no se puede compilar. `validation` dice qué regla incumple cada cosa."""

    def __init__(self, validation: DesignValidation):
        reasons = "; ".join(i.message for i in validation.issues)
        super().__init__(f"El diseño no es válido: {reasons}")
        self.validation = validation


@dataclass(frozen=True)
class CompiledAgent:
    """Lo que hace falta para dar de alta el agente en el proyecto (`agent_profiles`)."""

    name: str
    content: str
    archetype: str = ""
    review_threshold: Optional[int] = None
    review_max_loops: Optional[int] = None
    #: `None` = el modelo por defecto del proveedor activo.
    model: Optional[str] = None
    temperature: float = 0.7
    rag_enabled: bool = False


@dataclass(frozen=True)
class CompiledProject:
    name: str
    description: str
    template: Dict[str, Any]         # el mismo mapa que un `template.yaml`
    profiles: Dict[str, str]         # agente → contenido de su `.agent.md`
    agents: Tuple[CompiledAgent, ...]
    design: ProjectDesign            # el que se compiló, con los parámetros resueltos
    validation: DesignValidation


def compile_design(
    raw: Any,
    risk_answers: Mapping[str, Any],
    requested_risk: Optional[str] = None,
    *,
    catalog: Optional[GeneratorCatalog] = None,
) -> CompiledProject:
    """Valida `raw` y lo traduce. Lanza `InvalidDesign`: no hay forma de compilar sin validar."""
    catalog = catalog or get_catalog()
    validation = validate_design(raw, risk_answers, requested_risk, catalog=catalog)
    if not validation.valid:
        raise InvalidDesign(validation)
    design = validation.design
    if design.team:
        template, texts, agents = _team(design, catalog.teams[design.team])
    else:
        template, texts, agents = _archetypes(design, catalog)
    return CompiledProject(
        design.name, design.description, template, texts, tuple(agents), design, validation)


def _header(name: str, description: str) -> Dict[str, Any]:
    return {
        "version": loader.VERSION_SOPORTADA,
        "name": name,
        "description": description,
        "use_case_type": USE_CASE_TYPE,
    }


# ── Arquetipos ──────────────────────────────────────────────────────────────

def _archetypes(design: ProjectDesign, catalog: GeneratorCatalog):
    params = {c.id: dict(c.params) for c in design.controls}
    review = params.get(REVIEW_LOOP)
    abstention = params.get(SOURCE_ABSTENTION)
    reviewer_id = catalog.controls[REVIEW_LOOP].requires_archetype
    source_id = catalog.controls[SOURCE_ABSTENTION].requires_archetype

    declared: List[Dict[str, Any]] = []
    texts: Dict[str, str] = {}
    agents: List[CompiledAgent] = []
    loops: List[Dict[str, Any]] = []
    writer: Optional[str] = None
    for item in design.agents:
        archetype = catalog.archetypes[item.id]
        declared.append({
            "name": item.name,
            "entrypoint": archetype.runner,
            "requires": list(archetype.capabilities),
            "description": item.description,
        })
        header: Dict[str, Any] = {"archetype": archetype.id}
        threshold = max_loops = None
        if archetype.id == reviewer_id and review:
            threshold, max_loops = review["threshold"], review["max_loops"]
            header.update(review_threshold=threshold, review_max_loops=max_loops)
            loops.append({
                "reviewer": item.name,
                "on_reject": writer,
                "threshold": threshold,
                "max_loops": max_loops,
                "on_exhausted": "stop",
            })
        if archetype.id == source_id and abstention:
            header["min_sources"] = abstention["min_sources"]
        if "draft_text" in archetype.writes:
            writer = item.name
        texts[item.name] = f"---\n{yaml.safe_dump(header, sort_keys=False)}---\n{item.instructions}\n"
        agents.append(CompiledAgent(
            name=item.name,
            content=item.instructions,
            archetype=archetype.id,
            review_threshold=threshold,
            review_max_loops=max_loops,
            rag_enabled="rag_results" in archetype.capabilities,
        ))

    template = {
        **_header(design.name, design.description),
        "agents": declared,
        "graph": {"sequence": [a.name for a in design.agents], "review_loops": loops},
    }
    return template, texts, agents


# ── Equipos ─────────────────────────────────────────────────────────────────

def _split_profile(text: str) -> Tuple[str, str]:
    """(cabecera sin los `---`, cuerpo) de un `.agent.md`."""
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            return parts[1].strip("\n"), parts[2].lstrip("\n")
    return "", text


def _quoted(text: str) -> str:
    """`text` como escalar YAML entre comillas, en una línea y sin ningún guion literal.

    Los lectores de perfiles cortan la cabecera en el primer `---`: un texto que lo trajera
    la cerraría antes de tiempo y el resto se leería como otra cosa.
    """
    dumped = yaml.safe_dump(text, default_style='"', allow_unicode=True, width=10**9).strip()
    return dumped.replace("-", "\\x2D")


def _team_template(source: Dict[str, Any], design: ProjectDesign) -> Dict[str, Any]:
    """La plantilla del equipo, recortada a los agentes elegidos."""
    chosen = {a.id: a for a in design.agents}
    template = copy.deepcopy(source)
    template.pop("slug", None)
    template.update(_header(design.name, design.description))
    template["agents"] = [
        {**agent, "description": chosen[agent["name"]].description}
        for agent in template["agents"] if agent["name"] in chosen
    ]

    graph = template["graph"]
    graph["sequence"] = [name for name in graph["sequence"] if name in chosen]
    for loop in graph.get("review_loops") or []:
        loop["retry_targets"] = [n for n in loop.get("retry_targets") or [] if n in chosen]
    rules = graph.get("flow_rules") or {}
    kept = []
    for rule in rules.get("requires") or []:
        any_of = [n for n in rule.get("any_of") or [] if n in chosen]
        if rule.get("agent") in chosen and any_of:
            kept.append({**rule, "any_of": any_of})
    if rules:
        rules["requires"] = kept

    guides = []
    for guide in template.get("reporting_guides") or []:
        targets = [n for n in guide.get("agents") or [] if n in chosen]
        if targets:
            guides.append({**guide, "agents": targets})
    if "reporting_guides" in template:
        template["reporting_guides"] = guides

    # Una plantilla guardada no tiene ficheros: las de exportación con preámbulo propio no
    # viajan. Quedan `generic` y los enlaces a las oficiales.
    output = template.get("output")
    if output and output.get("templates"):
        output["templates"] = [
            t for t in output["templates"] if not (t.get("preamble") or t.get("files"))
        ]
    return template


def _team(design: ProjectDesign, team: Team):
    package = loader.load(team.template)
    source = yaml.safe_load((package.root / loader.PLANTILLA).read_text(encoding="utf-8"))
    template = _team_template(source, design)

    texts: Dict[str, str] = {}
    agents: List[CompiledAgent] = []
    for item in design.agents:
        header, body = _split_profile(package.profiles[item.id].read_text(encoding="utf-8"))
        settings = yaml.safe_load(header) or {}
        content = _team_content(body, package, item)
        header = f"{header}\n{profiles.INSTRUCTIONS_KEY}: {_quoted(item.instructions)}"
        texts[item.name] = f"---\n{header}\n---\n\n{content}"
        temperature = settings.get("temperature")
        agents.append(CompiledAgent(
            name=item.name,
            content=content,
            model=settings.get("model"),
            temperature=0.7 if temperature is None else float(temperature),
            rag_enabled=bool(settings.get("rag_enabled", True)),
        ))
    return template, texts, agents


def _team_content(body: str, package: loader.ProjectPackage, item: AgentDesign) -> str:
    """El perfil del equipo, sus guías de reporte y las instrucciones de este proyecto."""
    sections = [body.rstrip()]
    guides = render_for_agent(package.reporting_guides, item.id)
    if guides:
        sections.append(guides.rstrip())
    sections.append(f"{_INSTRUCTIONS_HEADING}\n\n{item.instructions}")
    return "\n\n".join(sections) + "\n"
