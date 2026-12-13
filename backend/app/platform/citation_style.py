"""Conversión determinista de las citas `[F#]` del borrador al estilo bibliográfico elegido.

SPEC-044 (parte A, AC3/AC4). El Redactor cita con `[F1]`, `[F1, F3]`; el mapa de citas liga cada
marcador a un documento y la bibliografía ya se construye en código. Reescribir las citas del
texto es, por tanto, una sustitución mecánica y no necesita un modelo: un modelo solo añade el
riesgo de que «copie» el manuscrito y se deje trozos.

Una cita que no se puede resolver (marcador desconocido, fuente fuera de la bibliografía, autor
que no se sabe leer) **se deja tal cual y se informa**: no se inventa una referencia.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from app.platform.authors import is_particle, surname_start
from app.platform.citations import CITE_ID_RE, MARKER_RE
from app.platform.manuscript import collapse_repeated_markers

# Valores que una fuente trae como «no hay dato» y no deben tratarse como un autor o un año.
EMPTY_VALUES = {"", "n/a", "none", "null", "na"}

AUTHOR_YEAR_STYLES = ("apa", "chicago", "acl")

_SUPER = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_UPPER = "A-ZÀ-ÖØ-Þ"
_INITIALS = re.compile(rf"^[{_UPPER}]\.?(?:[\s\-]?[{_UPPER}]\.?){{0,3}}$")

# (referencia numerada, fuente) por documento: lo que el Formateador sabe de su bibliografía.
RefsByDoc = Dict[str, Tuple[int, Dict[str, Any]]]


def _is_initials(token: str) -> bool:
    return bool(_INITIALS.match(token.strip()))


def _val(source: Dict[str, Any], key: str) -> str:
    v = str(source.get(key, "") or "").strip()
    return "" if v.lower() in EMPTY_VALUES else v


def _name_to_surname(name: str) -> Optional[str]:
    words = name.replace(",", " ").split()
    if not words:
        return None
    if len(words) >= 2 and _is_initials(words[-1]):          # «Smith J»
        return " ".join(words[:-1]).strip(". ")
    if len(words) >= 2 and _is_initials(words[0]):           # «J. Smith»
        return " ".join(words[1:]).strip(". ")
    return " ".join(words[surname_start(words):]).strip(". ")  # «John Smith» / «Ana San Martín»


def _surnames_from_commas(raw: str, *, bare_names_ok: bool = False) -> Optional[List[str]]:
    """Apellidos de una lista separada por comas, o `None` si el formato es ambiguo.

    `bare_names_ok`: la lista venía separada solo por «and»/«&», sin comas, así que cada palabra
    suelta es un autor («Smith and Lee»).
    """
    tokens = [t.strip() for t in raw.split(",") if t.strip()]
    if not tokens:
        return []
    # «San Martín, Luis Alberto»: lo que abre con partícula es el apellido de un solo autor (#837).
    first = tokens[0].split()
    if not bare_names_ok and len(tokens) == 2 and len(first) > 1 and is_particle(first[0]):
        return [tokens[0].strip(". ")]
    # «Smith, John, Lee, Kate» o «Smith, Lee»: no se sabe si son apellidos o nombres.
    if (not bare_names_ok and len(tokens) > 1 and all(len(t.split()) == 1 for t in tokens)
            and not any(_is_initials(t) for t in tokens)):
        return None
    names: List[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if i + 1 < len(tokens) and _is_initials(tokens[i + 1]) and not _is_initials(tok):
            names.append(tok.strip(". "))                    # «Smith, J.»
            i += 2
            continue
        surname = _name_to_surname(tok)
        if surname:
            names.append(surname)
        i += 1
    return [n for n in names if n]


def surnames(authors: str) -> Optional[List[str]]:
    """Apellidos, en orden, de una cadena de autores; `None` si no se pueden leer con seguridad."""
    raw = re.sub(r"\bet\.?\s+al\.?", "", authors or "", flags=re.I).strip(" ,;.")
    if not raw:
        return None
    if ";" in raw:
        names: List[str] = []
        for part in (p.strip() for p in raw.split(";") if p.strip()):
            if "," in part:
                # «Apellido, Nombre»: con «;» como separador de autores, lo que va antes de la
                # primera coma es el apellido. Pasarlo por el análisis de comas lo daba por
                # ambiguo y dejaba sin convertir toda cita de un autor así (#761).
                surname = part.split(",", 1)[0].strip(". ")
                if not surname:
                    return None
                names.append(surname)
                continue
            got = _surnames_from_commas(re.sub(r"\s+(?:and|&|y)\s+", ", ", part))
            if not got:
                return None
            names.append(got[0])
        return names
    got = _surnames_from_commas(
        re.sub(r"\s+(?:and|&|y)\s+", ", ", raw), bare_names_ok="," not in raw
    )
    return got or None


def _year(source: Dict[str, Any]) -> str:
    m = re.search(r"(?<!\d)(\d{4})(?!\d)", _val(source, "year"))
    return m.group(1) if m else ""


def _author_year_label(style: str, source: Dict[str, Any]) -> Optional[str]:
    names = surnames(_val(source, "authors"))
    year = _year(source)
    if not names or not year:
        return None
    if len(names) == 1:
        who = names[0]
    elif len(names) == 2:
        who = f"{names[0]} & {names[1]}" if style == "apa" else f"{names[0]} and {names[1]}"
    else:
        who = f"{names[0]} et al."
    return f"{who} {year}" if style == "chicago" else f"{who}, {year}"


def _render_group(style: str, refs: List[Tuple[int, Dict[str, Any]]]) -> Optional[str]:
    """La cita de un grupo de referencias, o `None` si alguna no se puede escribir en ese estilo."""
    if style in AUTHOR_YEAR_STYLES:
        labels: List[str] = []
        for _, source in refs:
            label = _author_year_label(style, source)
            if label is None:
                return None
            if label not in labels:
                labels.append(label)
        return "(" + "; ".join(sorted(labels)) + ")"      # orden alfabético, como APA y Chicago
    numbers = sorted({n for n, _ in refs})
    if style == "vancouver":
        return "(" + ",".join(str(n) for n in numbers) + ")"
    if style == "nature":
        return ",".join(str(n).translate(_SUPER) for n in numbers)
    return "[" + ", ".join(str(n) for n in numbers) + "]"       # ieee y por defecto


# «- **Fuente:** Soto, 2024 [F1]»: la línea ya nombra autor y año; convertir el marcador la dejaría
# «Soto, 2024 (Soto, 2024)» (#748).
_SOURCE_LINE = re.compile(
    r"^[ \t]*(?:[-*+][ \t]+|\d+[.)][ \t]+)?[*_]{0,3}(?:Fuentes?|Sources?)[ \t]*:?[*_]{0,3}[ \t]*:?[ \t]*[*_]{0,3}"
    r"[ \t]*(?P<rest>.+?)[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
_YEAR = re.compile(r"\b(?:19|20)\d{2}[a-z]?\b")


def _drop_markers_on_attributed_lines(text: str) -> Tuple[str, int]:
    """Quita los `[F#]` de las líneas «Fuente: autor, año» que ya traen autor y año."""
    removed = 0

    def _line(m: "re.Match") -> str:
        nonlocal removed
        rest = m.group("rest")
        if not MARKER_RE.search(rest):
            return m.group(0)
        written = MARKER_RE.sub("", rest)
        if not (_YEAR.search(written) and re.search(r"[^\W\d_]{2,}", _YEAR.sub("", written))):
            return m.group(0)
        removed += len(MARKER_RE.findall(rest))
        return re.sub(r"[ \t]*" + MARKER_RE.pattern, "", m.group(0))

    return _SOURCE_LINE.sub(_line, text), removed


@dataclass
class Conversion:
    text: str
    converted: int = 0
    unresolved: List[str] = field(default_factory=list)


def convert_citation_markers(
    text: str,
    cite_map: Dict[str, Dict[str, Any]],
    refs_by_doc: RefsByDoc,
    style: str,
) -> Conversion:
    """Sustituye cada `[F#]` por su cita en `style`. Lo que no se puede resolver se deja intacto."""
    unresolved: List[str] = []
    converted = 0

    def _replace(match: "re.Match") -> str:
        nonlocal converted
        ids = CITE_ID_RE.findall(match.group(1))
        # Una cita agrupada convierte los ids que se pueden resolver y deja el marcador de los
        # que no, señalando solo esos (#761): antes un solo id sin resolver dejaba todo el grupo.
        refs: List[Tuple[int, Dict[str, Any]]] = []
        ok_ids: List[str] = []
        bad_ids: List[str] = []
        for cid in ids:
            doc_id = (cite_map.get(cid) or {}).get("doc_id")
            ref = refs_by_doc.get(str(doc_id)) if doc_id is not None else None
            if ref is None or _render_group(style, [ref]) is None:
                bad_ids.append(cid)       # sin documento en la bibliografía, o sin autor/año legible
            else:
                refs.append(ref)
                ok_ids.append(cid)
        if not refs:
            unresolved.extend(ids)
            return match.group(0)
        label = _render_group(style, refs)
        if label is None:   # defensivo: cada ref se renderizó por separado
            unresolved.extend(ids)
            return match.group(0)
        converted += 1
        if bad_ids:
            unresolved.extend(bad_ids)
            return f"{label} [{', '.join(bad_ids)}]"
        return label

    text, dropped = _drop_markers_on_attributed_lines(collapse_repeated_markers(text or ""))
    out = MARKER_RE.sub(_replace, text)
    return Conversion(out, converted + dropped, list(dict.fromkeys(unresolved)))
