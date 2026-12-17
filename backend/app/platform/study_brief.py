"""Ficha del estudio (brief) de un artículo: validación contra el catálogo del proyecto (SPEC-033 / T21.3).

La ficha pide tipo de estudio, guía de reporte y pregunta; la hipótesis y el congreso/revista
objetivo son opcionales. Lo que se puede elegir sale del catálogo `reporting_guides` de la
plantilla **del proyecto del artículo** (T21.2): un tipo de estudio que ningún guía declara, o una
guía que no aplica a ese tipo, se rechaza con un 422 de código estable. Los ítems de la guía
elegida se guardan en la ficha (`guide_items`, refs `<guía>:<sección>`), calculados aquí y nunca
recibidos del cliente.

Un proyecto sin catálogo no tiene brief: no exige ficha para lanzar ni admite guardarla
(Publicaciones sigue como estaba). La ficha solo se exige al **lanzar**, no al reanudar.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

from app.platform.projects.guides import (
    ReportingGuide, guides_for_study_type, items_of, study_type_options,
)

MAX_QUESTION = 1000
MAX_HYPOTHESIS = 2000
MAX_VENUE = 255


class BriefError(Exception):
    """La ficha no es válida o no aplica; `status` es el código HTTP."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

    @property
    def detail(self) -> Dict[str, str]:
        return {"code": self.code, "message": self.message}


def _text(value: Any, field: str, limit: int, required: bool) -> Optional[str]:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise BriefError(422, f"brief_{field}_required", f"La ficha necesita '{field}'")
        return None
    if not isinstance(value, str):
        raise BriefError(422, f"brief_{field}_invalid", f"'{field}' debe ser un texto")
    value = value.strip()
    if len(value) > limit:
        raise BriefError(422, f"brief_{field}_too_long", f"'{field}' supera {limit} caracteres")
    return value


def catalog(guides: Iterable[ReportingGuide]) -> Dict[str, Any]:
    """Lo que la interfaz ofrece: tipos de estudio y, por cada uno, sus guías aplicables."""
    guides = tuple(guides)
    return {
        "enabled": bool(guides),
        "study_types": [
            {"id": t, "guides": [{"id": g.id, "name": g.name, "reference": g.reference}
                                 for g in guides_for_study_type(guides, t)]}
            for t in study_type_options(guides)
        ],
        "limits": {"max_question": MAX_QUESTION, "max_hypothesis": MAX_HYPOTHESIS,
                   "max_target_venue": MAX_VENUE},
    }


def validate(raw: Dict[str, Any], guides: Iterable[ReportingGuide]) -> Dict[str, Any]:
    """Ficha normalizada lista para guardar, o `BriefError`."""
    guides = tuple(guides)
    if not guides:
        raise BriefError(422, "brief_unsupported", "El proyecto no declara guías de reporte: no usa ficha")
    question = _text(raw.get("question"), "question", MAX_QUESTION, True)
    study_type = _text(raw.get("study_type"), "study_type", 64, True)
    guide_id = _text(raw.get("reporting_guide"), "reporting_guide", 64, True)
    if study_type not in study_type_options(guides):
        raise BriefError(422, "brief_study_type_unknown",
                         f"El tipo de estudio '{study_type}' no está en el catálogo del proyecto")
    applicable = {g.id: g for g in guides_for_study_type(guides, study_type)}
    if guide_id not in applicable:
        known = any(g.id == guide_id for g in guides)
        raise BriefError(
            422, "brief_guide_not_applicable" if known else "brief_guide_unknown",
            f"La guía '{guide_id}' no aplica al tipo de estudio '{study_type}'" if known
            else f"La guía '{guide_id}' no está en el catálogo del proyecto",
        )
    return {
        "question": question,
        "study_type": study_type,
        "reporting_guide": guide_id,
        "hypothesis": _text(raw.get("hypothesis"), "hypothesis", MAX_HYPOTHESIS, False),
        "target_venue": _text(raw.get("target_venue"), "target_venue", MAX_VENUE, False),
        "guide_items": [i.ref for i in items_of(applicable[guide_id])],
    }


def require_for_run(article: Any, guides: Iterable[ReportingGuide]) -> None:
    """AC1 en backend: no se lanza sin ficha en un proyecto con catálogo de guías."""
    if not tuple(guides):
        return
    brief = getattr(article, "study_brief", None)
    if not isinstance(brief, dict) or not all(brief.get(k) for k in ("question", "study_type", "reporting_guide")):
        raise BriefError(
            422, "brief_required",
            "Completa la ficha del estudio (tipo de estudio, guía de reporte y pregunta) antes de ejecutar",
        )
