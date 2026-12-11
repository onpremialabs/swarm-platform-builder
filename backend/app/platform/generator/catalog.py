"""Carga y validación del catálogo cerrado del generador (SPEC-045 / T33.1, ADR-0015).

El catálogo es la lista completa de lo que un proyecto generado puede contener. Se valida
entero al arrancar: una capacidad, función, plantilla o referencia que no existe impide la
carga, con un error que la nombra. Descubrirlo al generar un proyecto sería demasiado tarde.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import import_module
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

import yaml

from app.modules.agents.domain.entities import AgentState
from app.platform.capabilities.registry import get as get_capability
from app.platform.generator import minimums
from app.platform.projects import loader

CATALOG_PATH = Path(__file__).with_name("catalog.yaml")
SUPPORTED_VERSION = 1

#: Niveles de riesgo, de menor a mayor. `never` marca un control opcional.
RISK_LEVELS = ("low", "medium", "high")
NEVER = "never"

_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class CatalogError(ValueError):
    """El catálogo no es utilizable. El mensaje dice qué entrada y por qué."""


@dataclass(frozen=True)
class Archetype:
    """Un tipo de agente suelto que el generador puede usar."""

    id: str
    description: str
    runner: str                      # "modulo:atributo"; lo fija el catálogo, nunca el modelo
    capabilities: Tuple[str, ...]
    reads: Tuple[str, ...]           # claves de AgentState
    writes: Tuple[str, ...]


@dataclass(frozen=True)
class Param:
    minimum: int
    maximum: int
    default: int


@dataclass(frozen=True)
class Control:
    """Una pieza del harness."""

    id: str
    description: str
    mandatory_from: str              # uno de RISK_LEVELS, o NEVER
    params: Mapping[str, Param] = field(default_factory=dict)
    requires_archetype: Optional[str] = None
    requires_team: Optional[str] = None

    def mandatory_at(self, risk: str) -> bool:
        if self.mandatory_from == NEVER:
            return False
        return RISK_LEVELS.index(risk) >= RISK_LEVELS.index(self.mandatory_from)


@dataclass(frozen=True)
class Team:
    """Agentes ya probados juntos, definidos por una plantilla empaquetada."""

    id: str
    description: str
    template: str                    # slug en backend/projects/
    agents: Tuple[str, ...]
    required_agents: Tuple[str, ...]
    controls: Tuple[str, ...]
    #: control → agentes del equipo sin los que ese control no se puede aplicar.
    control_agents: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class GeneratorCatalog:
    version: int
    archetypes: Mapping[str, Archetype]
    teams: Mapping[str, Team]
    controls: Mapping[str, Control]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise CatalogError(message)


def _entry(raw: Any, section: str, required: set, optional: set = frozenset()) -> Dict[str, Any]:
    _require(isinstance(raw, dict), f"Cada entrada de '{section}' debe ser un mapa")
    ident = raw.get("id")
    _require(isinstance(ident, str) and bool(_ID_RE.match(ident)),
             f"'{section}': falta 'id' o no es válido: {ident!r}")
    where = f"'{section}.{ident}'"
    unknown = set(raw) - required - optional - {"id"}
    _require(not unknown, f"{where}: claves que no se reconocen: {', '.join(sorted(map(str, unknown)))}")
    missing = required - set(raw)
    _require(not missing, f"{where}: faltan {', '.join(sorted(missing))}")
    _require(isinstance(raw["description"], str) and bool(raw["description"].strip()),
             f"{where}: 'description' está vacía")
    return raw


def _names(raw: Any, where: str) -> Tuple[str, ...]:
    _require(isinstance(raw, list) and bool(raw) and all(isinstance(x, str) for x in raw),
             f"{where} debe ser una lista no vacía de nombres")
    return tuple(raw)


def _section(data: Dict[str, Any], name: str) -> list:
    raw = data.get(name)
    _require(isinstance(raw, list) and bool(raw), f"'{name}' debe ser una lista no vacía")
    return raw


def _unique(items: list, section: str) -> Dict[str, Any]:
    by_id: Dict[str, Any] = {}
    for item in items:
        _require(item.id not in by_id, f"'{section}': '{item.id}' está declarado dos veces")
        by_id[item.id] = item
    return by_id


def _check_runner(runner: Any, where: str) -> str:
    _require(isinstance(runner, str) and ":" in runner, f"{where}: 'runner' debe ser 'modulo:atributo'")
    module, _, attribute = runner.partition(":")
    try:
        function = getattr(import_module(module), attribute)
    except (ImportError, AttributeError) as error:
        raise CatalogError(f"{where}: la función '{runner}' no existe") from error
    _require(callable(function), f"{where}: '{runner}' no es una función")
    return runner


def _archetype(raw: Any) -> Archetype:
    raw = _entry(raw, "archetypes", {"description", "runner", "capabilities", "reads", "writes"})
    where = f"'archetypes.{raw['id']}'"
    capabilities = _names(raw["capabilities"], f"{where}.capabilities")
    for capability in capabilities:
        try:
            get_capability(capability)
        except KeyError as error:
            raise CatalogError(f"{where}: la capacidad '{capability}' no existe") from error
    forbidden = minimums.forbidden_capabilities(capabilities, has_gate=False)
    _require(not forbidden, f"{where}: un proyecto generado no puede tener la capacidad {', '.join(forbidden)}")
    keys = {}
    for name in ("reads", "writes"):
        keys[name] = _names(raw[name], f"{where}.{name}")
        for key in keys[name]:
            _require(key in AgentState.__annotations__,
                     f"{where}.{name}: '{key}' no es una clave del estado del pipeline")
    return Archetype(raw["id"], raw["description"].strip(), _check_runner(raw["runner"], where),
                     capabilities, keys["reads"], keys["writes"])


def _param(raw: Any, where: str) -> Param:
    _require(isinstance(raw, dict) and set(raw) == {"min", "max", "default"},
             f"{where} debe declarar exactamente min, max y default")
    _require(all(type(v) is int for v in raw.values()), f"{where}: min, max y default deben ser enteros")
    _require(raw["min"] <= raw["default"] <= raw["max"], f"{where}: debe cumplirse min <= default <= max")
    return Param(raw["min"], raw["max"], raw["default"])


def _control(raw: Any, archetypes: Mapping[str, Archetype], team_ids: set) -> Control:
    raw = _entry(raw, "controls", {"description", "mandatory_from"},
                 {"params", "requires_archetype", "requires_team"})
    where = f"'controls.{raw['id']}'"
    _require(raw["mandatory_from"] in (*RISK_LEVELS, NEVER),
             f"{where}: 'mandatory_from' debe ser {', '.join((*RISK_LEVELS, NEVER))}")
    params = raw.get("params") or {}
    _require(isinstance(params, dict), f"{where}: 'params' debe ser un mapa")
    archetype, team = raw.get("requires_archetype"), raw.get("requires_team")
    _require(archetype is None or archetype in archetypes, f"{where}: el arquetipo '{archetype}' no existe")
    _require(team is None or team in team_ids, f"{where}: el equipo '{team}' no existe")
    return Control(raw["id"], raw["description"].strip(), raw["mandatory_from"],
                   {name: _param(value, f"{where}.params.{name}") for name, value in params.items()},
                   archetype, team)


def _team(raw: Any) -> Team:
    raw = _entry(raw, "teams", {"description", "template", "agents", "required_agents", "controls"},
                 {"control_agents"})
    where = f"'teams.{raw['id']}'"
    agents = _names(raw["agents"], f"{where}.agents")
    required = _names(raw["required_agents"], f"{where}.required_agents")
    for name in required:
        _require(name in agents, f"{where}: '{name}' es obligatorio pero no está en 'agents'")
    try:
        package = loader.load(str(raw["template"]))
    except loader.TemplateError as error:
        raise CatalogError(f"{where}: la plantilla '{raw['template']}' no se puede cargar: {error}") from error
    declared = {agent.name for agent in package.agents}
    for name in agents:
        _require(name in declared, f"{where}: la plantilla '{package.slug}' no declara el agente '{name}'")
    for agent in package.agents:
        forbidden = minimums.forbidden_capabilities(agent.requires, has_gate=package.gate is not None)
        _require(agent.name not in agents or not forbidden,
                 f"{where}: '{agent.name}' pide la capacidad {', '.join(forbidden)}, "
                 "que un proyecto generado no puede tener")
    controls = _names(raw["controls"], f"{where}.controls")
    control_agents = raw.get("control_agents") or {}
    _require(isinstance(control_agents, dict), f"{where}: 'control_agents' debe ser un mapa")
    needed = {}
    for control, names in control_agents.items():
        _require(control in controls, f"{where}.control_agents: el equipo no tiene el control '{control}'")
        needed[control] = _names(names, f"{where}.control_agents.{control}")
        for name in needed[control]:
            _require(name in agents, f"{where}.control_agents: '{name}' no está en 'agents'")
    return Team(raw["id"], raw["description"].strip(), package.slug, agents, required, controls, needed)


def _check_minimums(controls: Mapping[str, Control]) -> None:
    """El catálogo no puede relajar los mínimos de un proyecto generado (AC10)."""
    for name in minimums.ALWAYS_REQUIRED_CONTROLS:
        _require(name in controls and controls[name].mandatory_from == RISK_LEVELS[0],
                 f"'controls.{name}' tiene que ser obligatorio siempre (mandatory_from: {RISK_LEVELS[0]})")
    for control in controls.values():
        loops = control.params.get("max_loops")
        _require(loops is None or (loops.minimum >= 1 and loops.maximum <= minimums.MAX_REVIEW_LOOPS),
                 f"'controls.{control.id}.params.max_loops' debe estar entre 1 y {minimums.MAX_REVIEW_LOOPS}")


def load_catalog(path: Path = CATALOG_PATH) -> GeneratorCatalog:
    """Lee y valida el catálogo de `path`. Lanza `CatalogError` si algo no cuadra."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise CatalogError(f"No se puede leer el catálogo {path}: {error}") from error
    _require(isinstance(data, dict), "El catálogo debe ser un mapa")
    _require(data.get("version") == SUPPORTED_VERSION,
             f"Versión de catálogo {data.get('version')!r} no soportada (esperada {SUPPORTED_VERSION})")
    unknown = set(data) - {"version", "archetypes", "teams", "controls"}
    _require(not unknown, f"Secciones que no se reconocen: {', '.join(sorted(map(str, unknown)))}")

    archetypes = _unique([_archetype(r) for r in _section(data, "archetypes")], "archetypes")
    teams = _unique([_team(r) for r in _section(data, "teams")], "teams")
    controls = _unique([_control(r, archetypes, set(teams)) for r in _section(data, "controls")], "controls")
    for team in teams.values():
        for control in team.controls:
            _require(control in controls, f"'teams.{team.id}': el control '{control}' no existe")
    _check_minimums(controls)
    return GeneratorCatalog(SUPPORTED_VERSION, archetypes, teams, controls)


@lru_cache(maxsize=1)
def get_catalog() -> GeneratorCatalog:
    """El catálogo del repositorio, cargado una vez."""
    return load_catalog()
