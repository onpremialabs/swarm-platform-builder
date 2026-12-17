"""Tipo de paper, descripción y componentes de una ejecución (SPEC-046 / T34.2).

Decide con qué corre el pipeline a partir del artículo, la plantilla y la petición, y qué se
guarda en el artículo. No nombra ningún tipo ni ningún agente: los tipos salen de
`paper_types` y los redactores del catálogo del proyecto.

`articles.paper_type` es `NULL` para el tipo por defecto, también cuando se elige a propósito:
así un artículo previo y uno con el tipo por defecto son el mismo caso (AC3).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from app.models import ArticleStatus
from app.models.agent_run import MAX_COMPONENTS, MAX_COMPONENT_NAME
from app.platform import proposal_tables
from app.platform.projects.paper_types import PaperTypes

#: Estados que describen un texto aprobado o a la espera de aprobación.
_AWAITING_OR_APPROVED = (ArticleStatus.IN_REVIEW, ArticleStatus.APPROVED, ArticleStatus.PUBLISHED)


class PaperRunError(Exception):
    """La ejecución no se puede lanzar; `status` es el código HTTP."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

    @property
    def detail(self) -> Dict[str, str]:
        return {"code": self.code, "message": self.message}


@dataclass(frozen=True)
class RunPaper:
    #: Identificador efectivo; `None` si el proyecto no declara tipos.
    effective_type: Optional[str]
    #: Lo que va a `articles.paper_type`.
    stored_type: Optional[str]
    type_changed: bool
    description: str
    components: List[Dict[str, str]]

    def writer_missing(
        self, sequence: Sequence[str], writers: Sequence[str], body: Optional[str],
    ) -> Optional[PaperRunError]:
        """Un texto ya redactado no cambia de tipo sin volver a redactarse (AC13)."""
        if not self.type_changed or not (body or "").strip() or set(sequence) & set(writers):
            return None
        return PaperRunError(
            409, "paper_type_needs_writer",
            "El artículo ya está redactado: para cambiar su tipo de paper el flujo debe "
            "incluir un agente que lo redacte",
        )

    def apply_to(self, article: Any) -> None:
        """Guarda la ejecución en el artículo; con otro tipo, la aprobación deja de valer."""
        article.paper_type = self.stored_type
        article.run_description = self.description or article.run_description
        article.components = self.components or None
        if not self.type_changed:
            return
        article.approved_by = None
        article.approved_at = None
        article.approved_text_sha256 = None
        article.self_approved = False
        article.published_at = None
        if article.status in _AWAITING_OR_APPROVED:
            article.status = ArticleStatus.DRAFT


def resolve(article: Any, types: Optional[PaperTypes], req: Any, resume: bool) -> RunPaper:
    """Tipo, descripción y componentes de la ejecución pedida. `PaperRunError` si no se puede."""
    requested = req.paper_type
    stored = article.paper_type
    declared = None

    if types is None:
        if requested is not None:
            raise PaperRunError(422, "unknown_paper_type", "El proyecto no declara tipos de paper")
        effective, new_stored, changed = None, stored, False
    else:
        current = stored or types.default
        effective = current if requested is None else requested
        try:
            declared = types.get(effective)
        except KeyError:
            raise PaperRunError(
                422, "unknown_paper_type",
                f"El proyecto no declara el tipo de paper '{effective}'",
            ) from None
        changed = effective != current
        if resume and changed:
            raise PaperRunError(
                409, "paper_type_changed_on_resume",
                "Una reanudación usa el tipo de la ejecución; para cambiarlo, vuelve a ejecutar",
            )
        new_stored = None if effective == types.default else effective

    if req.components is None or resume:
        components = list(article.components or [])
    else:
        components = [c.model_dump() for c in req.components]
    if declared is not None and declared.requires_components and not components:
        raise PaperRunError(
            422, "components_required",
            f"El tipo '{declared.name}' necesita la lista de componentes con su estado "
            "antes de ejecutar",
        )

    # Solo un tipo distinto del por defecto recupera la descripción guardada: sin tipo, el
    # pipeline recibe lo mismo que antes (AC3).
    description = req.context_description
    if new_stored is not None:
        saved = article.run_description or ""
        description = (saved or description) if resume else (description or saved)
        # Las secciones del autor salen de lo que él aporte (AC20): la descripción o la propuesta
        # subida (T34.10).
        if not description.strip() and not (getattr(article, "proposal_text", None) or "").strip():
            raise PaperRunError(
                422, "description_required",
                f"El tipo '{declared.name}' necesita una descripción de lo que se propone o "
                "se describe antes de ejecutar",
            )

    # AC22: más de 20 tablas o 2 000 celdas por revisar impiden ejecutar hasta descartar las que sobran.
    too_many = proposal_tables.limit_problem(proposal_tables.load(article))
    if too_many is not None:
        raise PaperRunError(422, too_many[0], too_many[1])

    return RunPaper(effective, new_stored, changed, description, components)


def catalog(types: Optional[PaperTypes]) -> Dict[str, Any]:
    """Lo que la interfaz necesita para pedir el tipo, la descripción y los componentes (T34.5).

    Sin `paper_types` el proyecto no tiene tipos y la lista va vacía. Las reglas son las de
    `resolve`: un tipo distinto del por defecto pide descripción, y `requires_components` pide
    la lista; así la interfaz las avisa antes de lanzar y el 422 queda como red de seguridad."""
    limits = {"max_components": MAX_COMPONENTS, "max_component_name": MAX_COMPONENT_NAME}
    if types is None:
        return {"default": None, "types": [], **limits}
    return {
        "default": types.default,
        "types": [
            {
                "id": t.id,
                "name": t.name,
                "requires_components": t.requires_components,
                "requires_description": t.id != types.default,
            }
            for t in types.types
        ],
        **limits,
    }
