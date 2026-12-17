"""Estructura del manuscrito (SPEC-032 AC11, FW V03).

IMRaD por defecto: Introducción, Métodos, Resultados, Discusión y Referencias, en
ese orden y cada una en su sección. Los títulos aceptados salen de un diccionario
por idioma que declara el proyecto (`gate.structure`): el Redactor genera
«Metodología», y otro proyecto puede exigir otra estructura sin tocar este módulo.
"""
import re
import unicodedata
from typing import Mapping, Optional, Sequence

from app.platform import paper_type_rules
from app.platform.projects.paper_types import PaperType
from app.platform.publication_gate.types import CriterionResult, CriterionStatus

CRITERION = "imrad_structure"

_HEADING = re.compile(r"(?m)^[ \t]*#{1,6}[ \t]+(.+?)[ \t#]*$")
#: Una línea entera en negrita también hace de encabezado: no sirve para esquivar una sección
#: prohibida escribiéndola sin `#`.
_BOLD_LINE = re.compile(r"(?m)^[ \t]*(?:\*\*|__)([^*_\n]{1,80})(?:\*\*|__)[ \t]*:?[ \t]*$")


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"^[\d.\s)\-]+", "", t)  # «3. Resultados» → «resultados»
    return re.sub(r"[^a-z0-9 ]+", " ", t).strip()


def _check_language(
    headings: list[tuple[int, str]], sections: Sequence[str], titles: Mapping[str, Sequence[str]]
) -> list[dict]:
    accepted = {s: {_norm(t) for t in titles.get(s, ())} for s in sections}
    first: dict[str, int] = {}
    issues: list[dict] = []
    fused: set[str] = set()
    for index, heading in headings:
        for section in sections:
            if heading in accepted[section]:
                first.setdefault(section, index)
        # Un solo encabezado que nombra dos secciones («Resultados y Discusión»).
        partes = re.split(r"\s+(?:y|and)\s+", heading)
        if len(partes) > 1:
            hit = [s for s in sections if any(p.strip() in accepted[s] for p in partes)]
            if len(hit) > 1:
                issues.append({"section": " + ".join(hit), "problem": "fused"})
                fused.update(hit)
    for section in sections:
        if section not in first and section not in fused:
            issues.append({"section": section, "problem": "missing"})
    presentes = [s for s in sections if s in first]
    for previa, actual in zip(presentes, presentes[1:]):
        if first[actual] < first[previa]:
            issues.append({"section": actual, "problem": "out_of_order", "before": previa})
    return issues


def check_structure(
    text: str, sections: Sequence[str], titles_by_language: Mapping[str, Mapping[str, Sequence[str]]]
) -> CriterionResult:
    """Pasa si el texto cumple la estructura en **alguno** de los idiomas declarados;
    si no, informa del idioma con menos incumplimientos."""
    headings = [(m.start(), _norm(m.group(1))) for m in _HEADING.finditer(text or "")]
    mejor: Optional[tuple[str, list[dict]]] = None
    for language, titles in titles_by_language.items():
        issues = _check_language(headings, sections, titles)
        if not issues:
            return CriterionResult(CRITERION, CriterionStatus.PASSED, [])
        if mejor is None or len(issues) < len(mejor[1]):
            mejor = (language, issues)
    if mejor is None:
        # Sin diccionario no se puede comprobar: lo que no se comprueba no se aprueba.
        return CriterionResult(
            CRITERION, CriterionStatus.NOT_VERIFIED, [{"problem": "no_structure_declared"}]
        )
    return CriterionResult(
        CRITERION, CriterionStatus.FAILED, [{**i, "language": mejor[0]} for i in mejor[1]]
    )


def check_type_structure(text: str, paper_type: PaperType) -> CriterionResult:
    """Estructura de un tipo de paper (SPEC-046/AC6).

    Las secciones del tipo, en orden; una opcional puede faltar, pero no ir fuera de sitio.
    Ninguna prohibida, en ningún idioma. Y la cabecera declara el tipo.
    """
    ids = [s.id for s in paper_type.sections]
    optional = {s.id for s in paper_type.sections if s.optional}
    headings = [(m.start(), _norm(m.group(1).strip("*_ "))) for m in _HEADING.finditer(text or "")]

    best: Optional[tuple[str, list[dict]]] = None
    for language in paper_type.sections[0].titles:
        # Una opcional se reconoce en cualquier idioma: si no, fuera de sitio no se vería.
        titles = {
            s.id: [t for lang, ts in s.titles.items() if s.optional or lang == language for t in ts]
            for s in paper_type.sections
        }
        issues = [
            i for i in _check_language(headings, ids, titles)
            if not (i["problem"] == "missing" and i["section"] in optional)
        ]
        if best is None or len(issues) < len(best[1]):
            best = (language, issues)
    language, issues = best
    issues = [{**i, "language": language} for i in issues]

    bold = [(m.start(), _norm(m.group(1))) for m in _BOLD_LINE.finditer(text or "")]
    found = [heading for _, heading in headings + bold]
    for section in paper_type.forbidden_sections:
        banned = {_norm(t) for ts in section.titles.values() for t in ts}
        if any(
            part.strip() in banned
            for heading in found for part in [heading, *re.split(r"\s+(?:y|and)\s+", heading)]
        ):
            issues.append({"section": section.id, "problem": "forbidden"})

    if not paper_type_rules.declares_type(text, paper_type):
        issues.append({"section": paper_type.id, "problem": "type_not_declared"})

    status = CriterionStatus.FAILED if issues else CriterionStatus.PASSED
    return CriterionResult(CRITERION, status, issues)
