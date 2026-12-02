"""Estructura de las referencias (SPEC-032 AC2, FW V09 nivel 1).

Determinista y sin LLM. Se evalúa *después* de resolver y enriquecer las fuentes
(AC3): una fuente cuyo DOI se resolvió ya trae autores, año y publicación.
"""
from typing import Any, Iterable

from app.platform.publication_gate.types import CriterionResult, CriterionStatus

CRITERION = "reference_structure"

_EMPTY_VALUES = {"", "n/a", "none", "null", "na"}

# Campo lógico → claves de la fuente que lo pueden aportar.
REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "identifier": ("doi", "url"),
    "authors": ("authors",),
    "year": ("year",),
    "journal": ("journal",),
}


def _val(source: dict, key: str) -> str:
    v = str(source.get(key, "") or "").strip()
    return "" if v.lower() in _EMPTY_VALUES else v


def _has_identifier(source: dict) -> bool:
    if _val(source, "doi"):
        return True
    # Las pseudo-URL internas (local://, synthesis://) no identifican nada.
    return _val(source, "url").lower().startswith(("http://", "https://"))


#: Clase «aportada por el autor» (ADR-0013); es la que `library.source_class` pone en la fuente.
AUTHOR_PROVIDED_CLASS = "author_provided"

#: Estructura mínima de esa clase: sustituye al identificador por el tipo de documento (AC17).
AUTHOR_SUPPLIED_FIELDS: dict[str, tuple[str, ...]] = {
    "authors": ("authors",),
    "year": ("year",),
    "title": ("title", "filename"),
    "document_type": ("document_type",),
}


def is_author_supplied(source: dict) -> bool:
    """¿Es un documento que una persona declaró «aportado por el autor»? (ADR-0013, AC17.)

    Exige la clase **y** la fecha de la declaración —que solo escribe
    `library.declare_author_provided`, con una persona— y que no traiga DOI: un DOI
    declarado se verifica siempre y, si no resuelve, bloquea; no se «lava» con la clase.
    """
    return (
        source.get("source_class") == AUTHOR_PROVIDED_CLASS
        and bool(source.get("author_provided_at"))
        and not _val(source, "doi")
    )


def missing_fields(source: dict) -> list[str]:
    """Campos obligatorios que la fuente no trae, en orden estable."""
    missing = []
    if is_author_supplied(source):
        return [name for name, keys in AUTHOR_SUPPLIED_FIELDS.items()
                if not any(_val(source, k) for k in keys)]
    for name, keys in REQUIRED_FIELDS.items():
        present = _has_identifier(source) if name == "identifier" else any(
            _val(source, k) for k in keys
        )
        if not present:
            missing.append(name)
    return missing


def is_citable(source: dict) -> bool:
    """La síntesis paramétrica del LLM no es una fuente: no se evalúa ni se imprime."""
    return not str(source.get("url", "") or "").startswith("synthesis://")


def check_reference_structure(sources: Iterable[dict[str, Any]]) -> CriterionResult:
    evidence = []
    for index, source in enumerate((s for s in sources or [] if is_citable(s)), start=1):
        missing = missing_fields(source)
        if missing:
            evidence.append(
                {
                    "index": index,
                    "title": _val(source, "title") or _val(source, "filename") or "(sin título)",
                    "missing": missing,
                }
            )
    status = CriterionStatus.FAILED if evidence else CriterionStatus.PASSED
    return CriterionResult(CRITERION, status, evidence)
