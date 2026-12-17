"""Tabla de estado de implementación de los componentes (SPEC-046 / T34.4, AC7).

La tabla sale de la lista que declaró la persona (`AgentState.components`), sin pasar por el
LLM: el modelo no decide qué está hecho y qué no. El Redactor y el Revisor reciben la misma
lista en su prompt, y la tabla se inserta en el borrador después de redactarlo.

Sin lista no hay tabla ni bloque. No nombra ningún tipo de paper: el estado por defecto de lo
listado (`planned`) lo fija el modelo de la petición (`RunComponent`), y la lista llega ya
normalizada.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Sequence

from app.platform.manuscript import split_references_section

IMPLEMENTED = "implemented"
PLANNED = "planned"

_LABELS = {
    "es": {
        "caption": "Tabla: Estado de implementación de los componentes",
        "name": "Componente", "status": "Estado",
        IMPLEMENTED: "Implementado", PLANNED: "Planificado",
    },
    "en": {
        "caption": "Table: Implementation status of the components",
        "name": "Component", "status": "Status",
        IMPLEMENTED: "Implemented", PLANNED: "Planned",
    },
}

_CAPTIONS = tuple(f"**{v['caption']}**" for v in _LABELS.values())
_ROW = re.compile(r"^\s*\|")


def _labels(language: str) -> Dict[str, str]:
    return _LABELS.get((language or "es").lower(), _LABELS["es"])


def normalize(components: Sequence[Mapping[str, Any]] | None) -> List[Dict[str, str]]:
    """Lista limpia: nombre sin saltos de línea y estado válido (`planned` si no lo es)."""
    clean: List[Dict[str, str]] = []
    for c in components or []:
        name = " ".join(str(c.get("name") or "").split())
        if not name:
            continue
        status = c.get("status")
        clean.append({"name": name, "status": status if status == IMPLEMENTED else PLANNED})
    return clean


def render_table(components: Sequence[Mapping[str, Any]] | None, language: str = "es") -> str:
    """Tabla Markdown con su título; cadena vacía si no hay componentes."""
    items = normalize(components)
    if not items:
        return ""
    lab = _labels(language)
    rows = [
        f"| {lab['name']} | {lab['status']} |",
        "| --- | --- |",
    ]
    for c in items:
        rows.append(f"| {c['name'].replace('|', chr(92) + '|')} | {lab[c['status']]} |")
    return f"**{lab['caption']}**\n\n" + "\n".join(rows)


def _strip_previous(text: str) -> str:
    """Quita una tabla de estado ya insertada (o reproducida por el modelo) para no duplicarla."""
    lines = text.split("\n")
    out: List[str] = []
    i = 0
    while i < len(lines):
        if lines[i].strip() in _CAPTIONS:
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or _ROW.match(lines[j])):
                j += 1
            i = j
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def insert_table(draft: str, components: Sequence[Mapping[str, Any]] | None, language: str = "es") -> str:
    """Compone el manuscrito con la tabla: antes de las referencias, o al final si no las hay.

    Idempotente: volver a componer no la duplica. Sin componentes devuelve el borrador igual.
    """
    table = render_table(components, language)
    if not table or not (draft or "").strip():
        return draft
    body = _strip_previous(draft).rstrip()
    before, after = split_references_section(body)
    if not after and before == body.strip():
        # `split_references_section` solo separa si hay cabecera de referencias.
        return f"{body}\n\n{table}\n"
    # Con cabecera de referencias se conserva todo lo que hay desde ella.
    cut = len(before)
    head, tail = body[:cut].rstrip(), body[cut:].lstrip("\n")
    return f"{head}\n\n{table}\n\n{tail}".rstrip() + "\n"


def prompt_block(components: Sequence[Mapping[str, Any]] | None, language: str = "es") -> str:
    """Instrucción para el Redactor o el Revisor; vacía sin componentes."""
    items = normalize(components)
    if not items:
        return ""
    lab = _labels(language)
    listing = "\n".join(f"- {c['name']}: {lab[c['status']]}" for c in items)
    if (language or "es").lower() == "es":
        return (
            "### Estado de implementación de los componentes (lista declarada por el autor):\n"
            f"{listing}\n"
            "La plataforma inserta la tabla de estado en el manuscrito: no la escribas ni la "
            "modifiques. Describe como existente solo lo «Implementado»; lo «Planificado» se "
            "presenta como propuesta o trabajo futuro, nunca como hecho."
        )
    return (
        "### Implementation status of the components (list declared by the author):\n"
        f"{listing}\n"
        "The platform inserts the status table into the manuscript: do not write or alter it. "
        "Describe as existing only what is \"Implemented\"; present what is \"Planned\" as a "
        "proposal or future work, never as done."
    )
