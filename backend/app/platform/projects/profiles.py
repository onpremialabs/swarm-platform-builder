"""Localización de perfiles `.agent.md` (SPEC-013 / T8.4 / AC4).

Había **cuatro** sitios distintos haciendo lo mismo a mano:

```python
_AGENTS_DIRS = [Path("app/agents"), Path("../app/agents")]
```

en `adapters/generic.py`, `shared/agents_seed.py`, `platform/llm.py` y
`routers/agents.py`. Son rutas relativas al **directorio de trabajo**, así que el
mismo código encuentra los perfiles al arrancar con `uvicorn` desde `backend/` y
no los encuentra desde la raíz del repo o desde un contenedor con otro
`WORKDIR`. Y cuando no los encuentra no falla: cae a un modelo por defecto y a un
prompt genérico, así que el síntoma aparece lejos de la causa.

Aquí la búsqueda se hace **una vez** y sobre los proyectos empaquetados, cuya raíz
sale del propio paquete. `app/agents/` ya no se referencia desde ningún sitio,
que es lo que pide AC4.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterator, Mapping, Optional

import yaml

from app.platform.projects import loader

logger = logging.getLogger(__name__)

SUFIJO = ".agent.md"

#: Agentes de la plataforma, no de un proyecto: su perfil vale para todos.
AGENTES_DE_PLATAFORMA = frozenset({"citation_judge", "context", "planner"})

#: Clave de la cabecera con las instrucciones que un proyecto generado da a un agente de equipo.
INSTRUCTIONS_KEY = "project_instructions"

#: Perfiles del proyecto generado en curso; `None` = buscar en los empaquetados.
_DEL_PROYECTO: ContextVar[Optional[Mapping[str, Path]]] = ContextVar("project_profiles", default=None)


@contextmanager
def only_profiles(perfiles: Mapping[str, Path]) -> Iterator[None]:
    """Mientras dura, un agente solo toma su perfil de `perfiles` (SPEC-045/AC15)."""
    token = _DEL_PROYECTO.set(perfiles)
    try:
        yield
    finally:
        _DEL_PROYECTO.reset(token)


def declared_by_project(agent_name: str) -> bool:
    """¿Trae el proyecto generado en curso un perfil propio para este agente?"""
    return agent_name in (_DEL_PROYECTO.get() or {})


def with_project_instructions(agent_name: str, prompt: str) -> str:
    """`prompt`, precedido de las instrucciones del proyecto generado en curso (SPEC-045/AC19).

    Los agentes de un equipo construyen su prompt en código y no leen el cuerpo de su perfil:
    sin esto, editar sus instrucciones no cambiaría nada. En un proyecto empaquetado, o si el
    perfil no trae instrucciones, `prompt` vuelve igual.
    """
    ruta = (_DEL_PROYECTO.get() or {}).get(agent_name)
    if ruta is None:
        return prompt
    partes = ruta.read_text(encoding="utf-8").split("---", 2)
    cabecera = yaml.safe_load(partes[1]) if len(partes) == 3 else None
    instrucciones = (cabecera or {}).get(INSTRUCTIONS_KEY)
    if not instrucciones:
        return prompt
    return f"### Instrucciones de este proyecto:\n{instrucciones}\n\n{prompt}"


@lru_cache(maxsize=None)
def _indice() -> Dict[str, Path]:
    """nombre de agente → ruta de su perfil, sobre todos los proyectos.

    Incluye los `.agent.md` que hay en el directorio del proyecto aunque su
    plantilla no los declare: son agentes personalizados que alguien dejó ahí, y
    dejar de encontrarlos rompería flujos que hoy funcionan. Lo que sí cambia es
    que ya no se siembran como agentes de serie (ver `agents_seed`).
    """
    encontrados: Dict[str, Path] = {}
    # La plantilla por defecto va primero: su perfil es el que vale cuando dos comparten nombre.
    for slug in sorted(loader.available_slugs(), key=lambda s: s != "publicaciones"):
        directorio = loader.PROJECTS_ROOT / slug / "agents"
        if not directorio.is_dir():
            continue
        for fichero in sorted(directorio.glob(f"*{SUFIJO}")):
            encontrados.setdefault(fichero.name[: -len(SUFIJO)], fichero)
    return encontrados


def agents_dir(slug: str = "publicaciones") -> Path:
    """Directorio de perfiles de un proyecto empaquetado."""
    return loader.PROJECTS_ROOT / slug / "agents"


def find(agent_name: str) -> Optional[Path]:
    """Ruta del perfil de `agent_name`, o `None` si no hay ninguno."""
    propios = _DEL_PROYECTO.get()
    if propios is None or (agent_name not in propios and agent_name in AGENTES_DE_PLATAFORMA):
        return _indice().get(agent_name)
    return propios.get(agent_name)


def reset_cache() -> None:
    """Vacía el índice (los tests crean proyectos temporales)."""
    _indice.cache_clear()
    loader.load.cache_clear()
