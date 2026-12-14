"""A qué plantilla pertenece un proyecto (T27.6c, #713).

Hasta T27.6 el motor leía `pipeline_templates.package()` en todas partes: la compuerta, el
bucle de revisión, la abstención del Investigador, las reglas del Flow Designer, el
planificador y la exportación. Un proyecto «Paper científico» tenía sus perfiles y su
flujo, pero esas piezas seguían siendo las de Publicaciones.

Aquí se resuelve la pregunta una sola vez: dado un proyecto (o un artículo, que
siempre pertenece a uno), **¿qué plantilla le toca?** La respuesta sale de su
`use_case_type`, que casa con el `use_case_type` que declara cada `template.yaml`.
Los proyectos sin plantilla propia (custom, desarrollo…) y los artículos sin proyecto
caen en Publicaciones: es lo que hacían antes, y no cambia nada para ellos.

Un proyecto **generado** (SPEC-045) tiene su plantilla en la base y no cae en ninguna: si no
se puede cargar, se lanza `GeneratedTemplateError`.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any, Mapping, Optional

from sqlalchemy import select

from app.platform.projects import generated, loader

logger = logging.getLogger(__name__)

#: Plantilla por defecto: la que se aplicaba a todos antes de #713.
DEFAULT_SLUG = "publicaciones"
_GENERATED = "generated"


def slug_for_use_case(use_case_type: Any) -> str:
    """Slug de la plantilla de un `use_case_type`, con Publicaciones como respaldo."""
    valor = getattr(use_case_type, "value", use_case_type)
    if valor is None:
        return DEFAULT_SLUG
    if str(valor) == _GENERATED:
        raise generated.GeneratedTemplateError(
            "La plantilla de un proyecto generado se resuelve por proyecto, no por tipo"
        )
    try:
        return loader.slug_for_use_case(str(valor)) or DEFAULT_SLUG
    except Exception as error:   # una plantilla rota no debe tumbar la petición
        logger.warning("No se pudo resolver la plantilla de '%s': %s", valor, error)
        return DEFAULT_SLUG


async def slug_for_project(session, project_id: Optional[uuid.UUID]) -> str:
    """Plantilla del proyecto `project_id` (sesión abierta del llamador)."""
    if project_id is None:
        return DEFAULT_SLUG
    from app.models import ProjectModel

    tipo = (await session.execute(
        select(ProjectModel.use_case_type).where(ProjectModel.id == project_id)
    )).scalar_one_or_none()
    if str(getattr(tipo, "value", tipo)) == _GENERATED:
        return await generated.load_for_project(session, project_id)
    return slug_for_use_case(tipo)


async def slug_for_article(session, article) -> str:
    """Plantilla del proyecto del artículo."""
    return await slug_for_project(session, getattr(article, "project_id", None))


async def slug_for_project_id(project_id: Optional[uuid.UUID]) -> str:
    """Como `slug_for_project`, abriendo su propia sesión (para el orquestador)."""
    if project_id is None:
        return DEFAULT_SLUG
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        return await slug_for_project(session, project_id)


def slug_from_state(state: Optional[Mapping[str, Any]]) -> str:
    """Plantilla de una ejecución: la que el orquestador dejó en `project_slug`."""
    return (state or {}).get("project_slug") or DEFAULT_SLUG
