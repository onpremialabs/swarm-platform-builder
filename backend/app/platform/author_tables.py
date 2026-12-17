"""Tablas del autor en el manuscrito, sin pasar por el modelo (SPEC-046 / T34.8, AC15 y AC18).

Las tablas que la persona revisó (`proposal_tables.py`) se insertan en el borrador **después** de
que el Redactor lo escriba, con las mismas filas, columnas y celdas, en la sección que eligió. El
modelo no las ve como contenido que copiar: solo sabe que existen y que la plataforma las inserta
(`prompt_block`), igual que con la tabla de estado de componentes (`component_status.py`).

Qué pasa con cada tabla:

* confirmada, legible y con sección que existe en el borrador: se inserta al final de esa sección;
* marcada «mediciones» y el tipo tiene sección de mediciones (`measurements: true` en la plantilla):
  va ahí, y esa sección se crea si el modelo no la escribió; sin ninguna tabla así, la sección no
  existe (se quita si el modelo la escribió);
* sin confirmar (PDF), sin poder leerse, sin sección elegida, con una sección que el tipo no tiene
  o que el borrador no trae: **no se inserta** y se avisa. Nunca se sustituye por una versión
  redactada.

No nombra ningún tipo ni ninguna sección: salen de `paper_types` y de `gate.structure`.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from app.platform import proposal_tables as pt
from app.platform.manuscript import split_references_section
from app.platform.publication_gate.unsourced_figures import register_origin_provider

#: Motivos por los que una tabla no se inserta (son las claves de la interfaz y del aviso).
UNCONFIRMED = "unconfirmed"
UNREADABLE = "unreadable"
NO_SECTION = "no_section"
UNKNOWN_SECTION = "unknown_section"
SECTION_NOT_IN_DRAFT = "section_not_in_draft"

_LABELS = {"es": "Tabla", "en": "Table"}
_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t#]*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_LABELED_CAPTION = re.compile(r"^\s*(?:tabla|table|tab\.)\s*[\w.\-]*\s*[:.\-–—]", re.IGNORECASE)
_ROW = re.compile(r"^\s*\|")


@dataclass(frozen=True)
class TargetSection:
    id: str
    titles: Mapping[str, Tuple[str, ...]]
    optional: bool = False
    measurements: bool = False

    def title(self, language: str) -> str:
        return (self.titles.get(language) or self.titles.get("es") or next(iter(self.titles.values())))[0]


@dataclass
class Composition:
    text: str
    inserted: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[Dict[str, Any]] = field(default_factory=list)
    removed_sections: List[str] = field(default_factory=list)

    def report(self) -> Dict[str, Any]:
        return {"inserted": self.inserted, "warnings": self.warnings, "removed_sections": self.removed_sections}


def _norm(title: str) -> str:
    t = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"^[\d.\s)\-]+", "", t)
    return re.sub(r"[^a-z0-9 ]+", " ", t).strip()


# ── Secciones a las que puede ir una tabla ──────────────────────────────────

def target_sections(package: Any, type_id: Optional[str]) -> List[TargetSection]:
    """Las secciones del tipo en el orden del manuscrito, sin resumen ni referencias.

    Con un tipo propio son las de `paper_types`; con el tipo por defecto (o un proyecto sin tipos)
    son las de `gate.structure`. `KeyError` si el tipo no está declarado.
    """
    types = getattr(package, "paper_types", None)
    if types is not None and type_id is not None and type_id != types.default:
        return [
            TargetSection(s.id, dict(s.titles), s.optional, s.measurements)
            for s in types.get(type_id).sections
            if s.origin not in ("bibliography", "summary")
        ]
    gate = getattr(package, "gate", None)
    if gate is None:
        return []
    titles = getattr(gate, "titles", None) or {}
    result = []
    for key in getattr(gate, "sections", ()) or ():
        if key == "references":
            continue
        by_language = {lang: tuple(per.get(key) or ()) for lang, per in titles.items()}
        if any(by_language.values()):
            result.append(TargetSection(key, {l: v for l, v in by_language.items() if v}))
    return result


def measurements_section(sections: Sequence[TargetSection]) -> Optional[TargetSection]:
    return next((s for s in sections if s.measurements), None)


def suggest_section(heading: str, sections: Sequence[TargetSection]) -> Optional[str]:
    """La sección cuyo título coincide con el encabezado donde estaba la tabla, si alguna."""
    wanted = _norm(heading or "")
    if not wanted:
        return None
    for section in sections:
        if any(_norm(t) == wanted for titles in section.titles.values() for t in titles):
            return section.id
    return None


# ── Tabla en Markdown ───────────────────────────────────────────────────────

def _escape(cell: str) -> str:
    return " ".join(str(cell).split()).replace("|", "\\|")


def render(table: Mapping[str, Any], language: str, number: int) -> str:
    """Título en negrita y tabla Markdown con exactamente las celdas guardadas."""
    label = _LABELS.get(language, _LABELS["es"])
    caption = " ".join(str(table.get("caption") or "").split())
    if not caption:
        title = f"{label} {number}"
    elif _LABELED_CAPTION.match(caption):
        title = caption
    else:
        title = f"{label}: {caption}"
    header = table["header"]
    lines = [
        "| " + " | ".join(_escape(c) for c in header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    lines += ["| " + " | ".join(_escape(c) for c in row) + " |" for row in table["rows"]]
    return f"**{title.replace('**', '')}**\n\n" + "\n".join(lines)


def _signature(header: Sequence[str], rows: Sequence[Sequence[str]]) -> Tuple:
    return (tuple(_norm_cell(c) for c in header), tuple(tuple(_norm_cell(c) for c in r) for r in rows))


def _norm_cell(cell: str) -> str:
    return " ".join(str(cell).replace("\\|", "|").replace("*", "").split())


def _row_cells(line: str) -> List[str]:
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


# ── Composición ─────────────────────────────────────────────────────────────

def _blocks(lines: List[str]) -> List[Dict[str, Any]]:
    """Encabezados `#` del borrador (fuera de bloques de código) con su posición y nivel."""
    found, fence = [], None
    for index, line in enumerate(lines):
        mark = _FENCE.match(line)
        if mark:
            fence = None if fence == mark.group(1)[0] else (fence or mark.group(1)[0])
            continue
        if fence:
            continue
        m = _HEADING.match(line)
        if m:
            found.append({"line": index, "level": len(m.group(1)), "title": m.group(2)})
    return found


def _section_range(lines: List[str], headings: List[Dict[str, Any]], section: TargetSection) -> Optional[Tuple[int, int]]:
    """`(línea del encabezado, línea donde acaba la sección)` o `None` si el borrador no la trae."""
    accepted = {_norm(t) for titles in section.titles.values() for t in titles}
    for pos, h in enumerate(headings):
        if h["level"] >= 2 and _norm(h["title"]) in accepted:
            end = next((o["line"] for o in headings[pos + 1:] if o["level"] <= h["level"]), len(lines))
            return h["line"], end
    return None


def _strip_copies(text: str, tables: Sequence[Mapping[str, Any]]) -> str:
    """Quita del borrador las tablas idénticas a las del autor (y su título) para no duplicarlas:
    el modelo puede haberlas reproducido, o la composición puede repetirse tras un bucle."""
    wanted = {_signature(t["header"], t["rows"]) for t in tables}
    lines = text.split("\n")
    out: List[str] = []
    i = 0
    while i < len(lines):
        if _ROW.match(lines[i]):
            j = i
            while j < len(lines) and _ROW.match(lines[j]):
                j += 1
            block = lines[i:j]
            if len(block) >= 2 and re.match(r"^\s*\|?[\s:\-|]+$", block[1]):
                sig = _signature(_row_cells(block[0]), [_row_cells(r) for r in block[2:]])
                if sig in wanted:
                    while out and not out[-1].strip():
                        out.pop()
                    if out and re.match(r"^\s*\*\*[^*]+\*\*\s*$", out[-1]):
                        out.pop()
                    i = j
                    while i < len(lines) and not lines[i].strip():
                        i += 1
                    continue
            out.extend(block)
            i = j
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def _classify(
    tables: Sequence[Mapping[str, Any]], sections: Sequence[TargetSection],
) -> Tuple[List[Tuple[int, Mapping[str, Any], TargetSection]], List[Dict[str, Any]]]:
    """Qué tablas se pueden insertar y a qué sección, y avisos de las que no."""
    by_id = {s.id: s for s in sections}
    destination = measurements_section(sections)
    usable: List[Tuple[int, Mapping[str, Any], TargetSection]] = []
    warnings: List[Dict[str, Any]] = []

    def warn(number: int, table: Mapping[str, Any], reason: str) -> None:
        warnings.append({"id": table.get("id"), "number": number, "caption": table.get("caption") or "",
                         "reason": reason})

    for number, table in enumerate(tables, start=1):
        if table.get("status") == pt.DISCARDED:
            continue
        if not table.get("readable"):
            warn(number, table, UNREADABLE)
        elif table.get("status") != pt.CONFIRMED:
            warn(number, table, UNCONFIRMED)
        elif table.get("measurements") and destination is not None:
            usable.append((number, table, destination))
        elif not table.get("section"):
            warn(number, table, NO_SECTION)
        elif table["section"] not in by_id:
            warn(number, table, UNKNOWN_SECTION)
        else:
            usable.append((number, table, by_id[table["section"]]))
    return usable, warnings


def has_measurements(tables: Optional[Sequence[Mapping[str, Any]]], sections: Sequence[TargetSection]) -> bool:
    """¿Hay alguna tabla usable que vaya a la sección de mediciones del tipo? Sin ella no existe."""
    destination = measurements_section(sections)
    usable, _ = _classify(list(tables or []), sections)
    return destination is not None and any(s.id == destination.id for _, _, s in usable)


def compose(
    draft: str, tables: Optional[Sequence[Mapping[str, Any]]],
    sections: Sequence[TargetSection], language: str = "es",
) -> Composition:
    """Inserta las tablas usables en sus secciones; sin LLM. Idempotente."""
    tables = list(tables or [])
    destination = measurements_section(sections)
    if not tables and destination is None:
        return Composition(draft)
    usable, warnings = _classify(tables, sections)
    result = Composition(draft, warnings=warnings)

    text = _strip_copies(draft, [t for _, t, _ in usable])
    if destination is not None and not any(s.id == destination.id for _, _, s in usable):
        # Sin mediciones del autor la sección de mediciones no existe (AC18).
        lines = text.split("\n")
        rng = _section_range(lines, _blocks(lines), destination)
        if rng:
            text = "\n".join(lines[:rng[0]] + lines[rng[1]:]).rstrip() + "\n"
            result.removed_sections.append(destination.id)

    by_section: Dict[str, List[Tuple[int, Mapping[str, Any]]]] = {}
    for number, table, section in usable:
        by_section.setdefault(section.id, []).append((number, table))
    order = {s.id: i for i, s in enumerate(sections)}
    placed: List[Dict[str, Any]] = []

    for section_id in sorted(by_section, key=lambda k: order.get(k, 0)):
        section = next(s for s in sections if s.id == section_id)
        lines = text.split("\n")
        headings = _blocks(lines)
        rng = _section_range(lines, headings, section)
        rendered = "\n\n".join(render(t, language, n) for n, t in by_section[section_id])
        if rng is None and section.measurements:
            # La sección de mediciones se crea en su lugar: antes de la siguiente que exista.
            later = {_norm(t) for s in sections[order[section.id] + 1:]
                     for titles in s.titles.values() for t in titles}
            at = next((h["line"] for h in headings if h["level"] == 2 and _norm(h["title"]) in later), None)
            block = f"## {section.title(language)}\n\n{rendered}\n"
            if at is not None:
                text = "\n".join(lines[:at]).rstrip() + "\n\n" + block + "\n" + "\n".join(lines[at:])
            else:
                before, after = split_references_section(text.rstrip())
                text = (before.rstrip() + "\n\n" + block + ("\n" + after + "\n" if after else ""))
        elif rng is None:
            for number, table in by_section[section_id]:
                result.warnings.append({"id": table.get("id"), "number": number,
                                        "caption": table.get("caption") or "", "reason": SECTION_NOT_IN_DRAFT})
            continue
        else:
            start, end = rng
            body = "\n".join(lines[start:end]).rstrip()
            rest = "\n".join(lines[end:])
            text = "\n".join(lines[:start]) + ("\n" if start else "") + body + "\n\n" + rendered + "\n" \
                + ("\n" + rest if rest.strip() else "")
        placed += [{"id": t.get("id"), "number": n, "section": section_id} for n, t in by_section[section_id]]

    result.text = text.rstrip() + "\n"
    result.inserted = sorted(placed, key=lambda p: p["number"])
    result.warnings.sort(key=lambda w: w["number"])
    return result


def warning_text(warning: Mapping[str, Any], language: str = "es") -> str:
    """Frase del aviso de una tabla que no se insertó (para el registro de la ejecución)."""
    reasons = {
        "es": {
            UNCONFIRMED: "no está confirmada",
            UNREADABLE: "no se pudo leer",
            NO_SECTION: "no tiene sección elegida",
            UNKNOWN_SECTION: "su sección no existe en este tipo de paper",
            SECTION_NOT_IN_DRAFT: "su sección no está en el borrador",
        },
        "en": {
            UNCONFIRMED: "is not confirmed",
            UNREADABLE: "could not be read",
            NO_SECTION: "has no section chosen",
            UNKNOWN_SECTION: "its section does not exist in this paper type",
            SECTION_NOT_IN_DRAFT: "its section is not in the draft",
        },
    }
    lang = language if language in reasons else "es"
    name = warning.get("caption") or f"{_LABELS[lang]} {warning.get('number')}"
    tail = "no se insertó" if lang == "es" else "was not inserted"
    return f"«{name}» {reasons[lang].get(warning.get('reason'), warning.get('reason'))}: {tail}."


def prompt_block(
    tables: Optional[Sequence[Mapping[str, Any]]], sections: Sequence[TargetSection], language: str,
) -> str:
    """Aviso para el Redactor: existen tablas del autor que inserta la plataforma. Sin tablas, vacío.

    Solo da título, columnas y sección: las celdas no son contenido que copiar.
    """
    usable, _ = _classify(list(tables or []), sections)
    if not usable:
        return ""
    es = language == "es"
    items = "\n".join(
        f"- {n}. {t.get('caption') or ('Tabla ' + str(n) if es else 'Table ' + str(n))} "
        f"({' | '.join(t['header'])}) → {s.title(language)}"
        for n, t, s in usable
    ).replace("<<<", "").replace(">>>", "")
    if es:
        return ("### Tablas del autor (las inserta la plataforma tal cual en la sección indicada):\n"
                f"{items}\nNo las copies, no las rehagas ni las resumas en forma de tabla: puedes "
                "remitir a ellas en el texto, sin repetir sus cifras.")
    return ("### Author tables (the platform inserts them verbatim in the section shown):\n"
            f"{items}\nDo not copy, rebuild or summarise them as a table: you may refer to them in "
            "the text without repeating their figures.")


def origin_texts(article: Any) -> List[str]:
    """Textos de las tablas **confirmadas** del autor, para la compuerta de cifras sin origen (T34.9).

    Una cifra que sale de una tabla que la persona revisó y confirmó tiene origen: es de ella. Las
    pendientes (un PDF aún sin confirmar) y las descartadas no cuentan, igual que no se insertan.
    """
    out: List[str] = []
    for table in pt.load(article):
        if table.get("status") != pt.CONFIRMED:
            continue
        out.append(str(table.get("caption") or ""))
        out.append(" ".join(str(c) for c in table.get("header") or []))
        out.extend(" ".join(str(c) for c in row) for row in table.get("rows") or [])
    return [t for t in out if t.strip()]


# La compuerta no conoce las tablas: se registran como proveedor de orígenes al cargar este módulo
# (lo importa `routers/articles.py` al arrancar, antes de que ningún pipeline evalúe nada).
register_origin_provider(origin_texts)

