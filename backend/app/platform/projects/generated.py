"""Proyectos generados: plantilla y perfiles guardados en la base (SPEC-045 / T33.4, AC15).

Un proyecto empaquetado es un directorio de `backend/projects/`. Uno generado es una fila de
`project_templates`, y su slug es `db:<project_id>`. Cuatro reglas lo separan del resto:

* **No cae en la plantilla por defecto.** Si su plantilla no está o no se puede cargar, falla.
* **No se registra en el motor.** El registro de agentes es global y por nombre: dar de alta su
  `redactor` pisaría el de todos los demás. Sus agentes solo existen dentro de `scope(slug)`.
* **No ejecuta código que no esté en el catálogo.** Sus `entrypoint` se comprueban contra él.
* **Cumple los mínimos** (`generator/minimums.py`): vueltas de revisión acotadas y sin salida
  a internet.

La plantilla se valida con el mismo cargador que las empaquetadas, tras escribirla en un
directorio temporal del proceso.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterator, Mapping, Optional, Tuple

import yaml
from sqlalchemy import select

from app.platform.engine.agents import only_agents
from app.platform.generator.catalog import get_catalog
from app.platform.generator.minimums import package_violations
from app.platform.projects import loader, profiles

PREFIX = "db:"
_AGENT_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

#: slug → (huella del contenido, paquete cargado)
_CACHE: Dict[str, Tuple[str, loader.ProjectPackage]] = {}


class GeneratedTemplateError(loader.TemplateError):
    """La plantilla de un proyecto generado falta o no se puede usar."""


def slug_of(project_id: uuid.UUID) -> str:
    return f"{PREFIX}{project_id}"


def is_generated(slug: Optional[str]) -> bool:
    return bool(slug) and slug.startswith(PREFIX)


@lru_cache(maxsize=1)
def _work_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="generated-projects-"))


def _allowed_entrypoints() -> set:
    """Lo único que una plantilla generada puede ejecutar: los arquetipos y los equipos del catálogo."""
    catalog = get_catalog()
    allowed = {archetype.runner for archetype in catalog.archetypes.values()}
    for team in catalog.teams.values():
        allowed |= {a.entrypoint for a in loader.load(team.template).agents if a.name in team.agents}
    return allowed


def build(project_id: uuid.UUID, template: Any, agent_profiles: Any) -> loader.ProjectPackage:
    """Valida la plantilla y los perfiles de un proyecto y devuelve su paquete."""
    slug = slug_of(project_id)

    def fail(reason: str) -> GeneratedTemplateError:
        return GeneratedTemplateError(f"La plantilla del proyecto {project_id} no se puede usar: {reason}")

    if not isinstance(template, dict) or not isinstance(agent_profiles, dict):
        raise fail("la plantilla y los perfiles deben ser mapas")
    digest = hashlib.sha256(
        json.dumps([template, agent_profiles], sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    cached = _CACHE.get(slug)
    if cached and cached[0] == digest and cached[1].root.is_dir():
        return cached[1]

    agents = template.get("agents")
    if not isinstance(agents, list) or not all(isinstance(a, dict) for a in agents):
        raise fail("'agents' debe ser una lista de mapas")
    allowed = _allowed_entrypoints()
    declared = []
    for agent in agents:
        name = agent.get("name")
        # El nombre acaba siendo un nombre de fichero.
        if not isinstance(name, str) or not _AGENT_NAME.match(name):
            raise fail(f"nombre de agente no válido: {name!r}")
        if agent.get("entrypoint") not in allowed:
            raise fail(f"el agente '{name}' pide ejecutar '{agent.get('entrypoint')}', "
                       "que no está en el catálogo")
        if not isinstance(agent_profiles.get(name), str):
            raise fail(f"falta el perfil del agente '{name}'")
        # La ruta del perfil la pone la plataforma, no la plantilla.
        declared.append({**agent, "profile": f"agents/{name}{profiles.SUFIJO}"})

    try:
        root = Path(tempfile.mkdtemp(prefix=f"{digest[:12]}-", dir=_work_dir()))
        (root / "agents").mkdir()
        for agent in declared:
            (root / agent["profile"]).write_text(agent_profiles[agent["name"]], encoding="utf-8")
        (root / loader.PLANTILLA).write_text(
            yaml.safe_dump({**template, "agents": declared}, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        package = replace(loader.load_from(root), slug=slug, generated=True)
    except Exception as error:   # lo que sea que no deje cargarla: no hay respaldo
        raise fail(str(error)) from error
    violations = package_violations(package)
    if violations:
        raise fail("; ".join(violations))

    _CACHE[slug] = (digest, package)
    return package


def get(slug: str) -> loader.ProjectPackage:
    """Paquete ya cargado. Lo carga `load_for_project`, que es quien tiene la base."""
    cached = _CACHE.get(slug)
    if cached is None:
        raise GeneratedTemplateError(f"La plantilla de '{slug}' no está cargada")
    return cached[1]


async def load_for_project(session, project_id: uuid.UUID) -> str:
    """Lee la plantilla del proyecto de la base, la valida y devuelve su slug."""
    from app.models import ProjectTemplateModel

    row = (await session.execute(
        select(ProjectTemplateModel).where(ProjectTemplateModel.project_id == project_id)
    )).scalars().first()
    if row is None:
        _CACHE.pop(slug_of(project_id), None)
        raise GeneratedTemplateError(f"El proyecto {project_id} no tiene plantilla guardada")
    return build(project_id, row.template, row.profiles).slug


async def save_template(session, project_id: uuid.UUID, template: dict, agent_profiles: dict):
    """Guarda la plantilla de un proyecto generado. La valida antes: no se guarda nada roto.

    Sustituye la que hubiera. No hace `commit`.
    """
    from app.models import ProjectTemplateModel

    build(project_id, template, agent_profiles)
    row = (await session.execute(
        select(ProjectTemplateModel).where(ProjectTemplateModel.project_id == project_id)
    )).scalars().first()
    if row is None:
        row = ProjectTemplateModel(project_id=project_id)
    row.template = template
    row.profiles = agent_profiles
    row.schema_version = loader.VERSION_SOPORTADA
    row.catalog_version = get_catalog().version
    session.add(row)
    return row


@contextmanager
def scope(slug: Optional[str]) -> Iterator[None]:
    """Mientras dura, los agentes y perfiles que se ven son los del proyecto generado `slug`.

    Con un proyecto empaquetado no cambia nada.
    """
    if not is_generated(slug):
        yield
        return
    package = get(slug)
    generic = {archetype.runner for archetype in get_catalog().archetypes.values()}
    # Un arquetipo no tiene runner propio: lo ejecuta el genérico a partir de su perfil.
    own_runner: Mapping[str, Any] = {a.name: a for a in package.agents if a.entrypoint not in generic}
    with only_agents(own_runner), profiles.only_profiles(package.profiles):
        yield
