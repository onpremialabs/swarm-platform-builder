"""Lo que el tipo de paper cambia en una ejecución (SPEC-046 / T34.3).

El Investigador, el Redactor, el Revisor, la composición del manuscrito y la compuerta leen
de aquí. Nada nombra un tipo ni una sección concretos: todo sale de `paper_types` en
`template.yaml`. El tipo por defecto (y un proyecto sin tipos) es `None`: cada quien hace
lo de siempre (AC3).
"""
from __future__ import annotations

import re
from typing import Any, List, Mapping, Optional

from app.platform.projects.paper_types import ORIGIN_LITERATURE, PaperSection, PaperType

ORIGIN_AUTHOR = "author"
ORIGIN_SUMMARY = "summary"
ORIGIN_BIBLIOGRAPHY = "bibliography"

#: Rótulo de la cabecera que declara el tipo en el manuscrito (AC6).
_DECLARATION_LABELS = {"es": "Tipo de paper", "en": "Paper type"}
_DECLARATION = re.compile(r"^\s*[*_]{0,2}(?:Tipo de paper|Paper type)\s*:", re.IGNORECASE)
_SECTION_HEADING = re.compile(r"^ {0,3}#{2,6}\s")
_TITLE_HEADING = re.compile(r"^ {0,3}#\s")


def full_type(package: Any, type_id: Optional[str]) -> Optional[PaperType]:
    """El tipo que cambia el comportamiento, o `None` si es el de por defecto o no hay tipos.

    `KeyError` si `type_id` no está declarado.
    """
    types = getattr(package, "paper_types", None)
    if types is None or type_id is None or type_id == types.default:
        return None
    return types.get(type_id)


def type_of_state(state: Mapping[str, Any]) -> Optional[PaperType]:
    """El tipo de la ejecución (`AgentState.paper_type`), resuelto contra su plantilla."""
    if not state.get("paper_type"):
        return None
    from app.modules.agents.domain import pipeline_templates  # perezoso: evita un ciclo de imports
    from app.platform.projects.resolution import slug_from_state

    return full_type(pipeline_templates.package(slug_from_state(state)), state["paper_type"])


def title(section: PaperSection, language: str) -> str:
    """Título con el que se escribe la sección en ese idioma."""
    return (section.titles.get(language) or section.titles["es"])[0]


def written_sections(paper_type: PaperType) -> List[PaperSection]:
    """Las que escribe el Redactor: todas menos la bibliografía, que añade el sistema."""
    return [s for s in paper_type.sections if s.origin != ORIGIN_BIBLIOGRAPHY]


def literature_sections(paper_type: PaperType) -> List[PaperSection]:
    return [s for s in paper_type.sections if s.origin == ORIGIN_LITERATURE]


def declaration_line(paper_type: PaperType, language: str = "es") -> str:
    label = _DECLARATION_LABELS.get(language, _DECLARATION_LABELS["es"])
    return f"**{label}:** {paper_type.name}"


def _header_end(lines: List[str]) -> int:
    """Primera línea de sección (`##`): lo anterior es la cabecera del manuscrito."""
    return next((i for i, l in enumerate(lines) if _SECTION_HEADING.match(l)), len(lines))


def declares_type(text: str, paper_type: PaperType) -> bool:
    lines = (text or "").split("\n")
    accepted = {declaration_line(paper_type, lang).replace("*", "").strip().lower()
                for lang in _DECLARATION_LABELS}
    return any(l.replace("*", "").strip().lower() in accepted for l in lines[:_header_end(lines)])


def declare_type(text: str, paper_type: PaperType, language: str = "es") -> str:
    """Pone la declaración del tipo en la cabecera, tras el título si lo hay. Idempotente.

    Sustituye cualquier declaración que hubiera en la cabecera: la pone el sistema, no el modelo.
    """
    lines = (text or "").split("\n")
    end = _header_end(lines)
    head = [l for l in lines[:end] if not _DECLARATION.match(l)]
    rest = head + lines[end:]
    at = next((i + 1 for i, l in enumerate(head) if _TITLE_HEADING.match(l)), 0)
    before, after = rest[:at], rest[at:]
    while after and not after[0].strip():
        after = after[1:]
    while before and not before[-1].strip():
        before = before[:-1]
    block = (before + [""] if before else []) + [declaration_line(paper_type, language), ""]
    return "\n".join(block + after)


def output_language(state: Mapping[str, Any]) -> str:
    """El idioma en que escribe el Redactor (#803)."""
    config = (state.get("agent_settings") or {}).get("redactor") or {}
    return (config.get("output_language") or "es").lower()


def review_frame(paper_type: PaperType) -> str:
    """Lo que se le dice al Revisor del tipo: estructura, criterios propios y que no puntúa resultados.

    Los criterios salen de `review_criteria` de la plantilla (SPEC-046/AC19): en un tipo sin
    resultados se juzga lo que el tipo declara y nada de lo que un estudio empírico exigiría.
    """
    sections = ", ".join(
        title(s, "es") + (" (optional)" if s.optional else "") for s in paper_type.sections
    )
    forbidden = ", ".join(title(f, "es") for f in paper_type.forbidden_sections)
    text = f"Paper type: {paper_type.name}. Sections, in this order: {sections}."
    if forbidden:
        text += f" It must NOT have these sections, so do not ask for them: {forbidden}."
    if paper_type.review_criteria:
        text += (
            " Judge the draft on these criteria for this type: "
            + " ".join(f"({i}) {c.strip()}" for i, c in enumerate(paper_type.review_criteria, 1))
        )
    if paper_type.forbidden_sections:
        text += (
            " This type reports no results: do not score results, do not penalise their absence "
            "and do not ask for experiments, measurements or statistics that the author did not give."
        )
    return text
