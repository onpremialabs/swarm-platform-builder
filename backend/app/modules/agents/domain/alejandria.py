"""AlejandrIA Magazine: puente hacia su plantilla (SPEC-013 / T8.4).

En T8.3 este módulo **era** la definición del proyecto: sus cinco agentes, sus
capacidades y su bucle, escritos en Python. T8.4 los mueve a
`backend/projects/alejandria-magazine/template.yaml`, que es donde tienen que
estar para que crear un proyecto sea copiar un directorio y no editar código.

Lo que queda aquí es la lectura de esa plantilla, con los mismos nombres que
antes para que nada de lo que ya la usaba tenga que cambiar. Con más de un
proyecto, `register_project(slug)` y el parámetro `slug` de cada función eligen la plantilla
del proyecto del artículo (T27.6c); sin `slug`, la de AlejandrIA.
"""
from __future__ import annotations

import logging
from typing import Optional, Tuple

from app.platform.engine.graph import GraphSpec
from app.platform.engine.routing import ReviewLoop
from app.platform.projects import generated, loader

logger = logging.getLogger(__name__)

SLUG = "alejandria-magazine"


def package(slug: Optional[str] = None):
    """Plantilla cargada y validada (se cachea en el *loader*).

    Sin `slug`, la de AlejandrIA. Quien conoce el proyecto de lo que está haciendo
    (un artículo, una ejecución) pasa el suyo: T27.6c.
    """
    if generated.is_generated(slug):
        return generated.get(slug)
    return loader.load(slug or SLUG)


def graph_spec(slug: Optional[str] = None) -> GraphSpec:
    """Secuencia y bucles del proyecto, tal y como los declara su `template.yaml`."""
    return package(slug).graph


def loops(slug: Optional[str] = None) -> Tuple[ReviewLoop, ...]:
    return package(slug).graph.loops


def review_loop(slug: Optional[str] = None) -> ReviewLoop:
    """El bucle editorial (revisor → redactor) del proyecto.

    Se expone aparte porque `use_cases` mantiene `route_after_revisor` y
    `MAX_REVIEW_LOOPS` como alias de compatibilidad.
    """
    bucles = loops(slug)
    if not bucles:
        raise LookupError(f"La plantilla de '{slug or SLUG}' no declara ningún bucle de revisión")
    return bucles[0]


def register_project(slug: Optional[str] = None) -> None:
    """Da de alta los agentes de la plantilla `slug` en el motor. Idempotente."""
    package(slug).register()


def register() -> None:
    """Alias histórico: da de alta los agentes de AlejandrIA."""
    register_project(SLUG)
