"""Extractor y normalizador de cifras de un manuscrito (SPEC-046/AC17; reutilizable por SPEC-033/T21.6).

Determinista y sin LLM. Se comparte el **extractor y el normalizador**, no la regla: qué orígenes
valen para una cifra lo decide cada criterio de la compuerta (`publication_gate/unsourced_figures.py`).

Qué cuenta como cifra: un número del cuerpo, con «%» pegado a él si lo lleva. Dos cifras son la
misma tras unificar el separador decimal y quitar el de miles; **no** se admite redondeo
(«4,5» no es «4,50» redondeado a «5»: «4,5» y «4.50» sí son lo mismo; «4,5» y «5» no).

Qué **no** se examina (AC17): la sección de referencias; los DOI, las URL, los identificadores
arXiv y los correos; las líneas de metadatos del encabezado (autor, filiación, fecha…).
Qué **no** cuenta como cifra: versiones («0.4.0», «v2»), nombres con número («SHA-256», «GPT-4o»,
«H2O»), años de cita («García et al., 2019»), numeración de secciones y de listas, números
que solo numeran («Tabla 2», «Sección 3.1», «[12]») y los enteros del 0 al 12 sin unidad ni «%».
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import FrozenSet, Iterable, List, Optional

from app.platform.manuscript import split_references_section

#: Enteros que, solos, no son una cifra («3 modos», «4 fases»).
SMALL_INTEGER_MAX = 12

_DOI = re.compile(r"(?i)(?:\bdoi\s*:\s*)?\b10\.\d{4,9}/[^\s\"<>)\]]+")
_URL = re.compile(r"(?i)(?:https?://|www\.)[^\s\"<>)\]]+")
_ARXIV = re.compile(r"(?i)\barxiv\s*:\s*[\w./-]+")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

# Línea «Campo: valor» del encabezado (mismo criterio que `manuscript_metadata`).
_META_LINE = re.compile(
    r"^[\s>\-*_#]*(?:autor(?:es|a|as)?|author(?:s)?|afiliaci[oó]n(?:es)?|affiliation(?:s)?|"
    r"instituci[oó]n|institution|fecha|date|correo|e-?mail|tipo de paper|paper type)[\s*_]*[:：]",
    re.IGNORECASE,
)
_H2 = re.compile(r"^\s{0,3}#{2,6}\s")
_MAX_FRONT_LINES = 30

# Numeración que abre una línea: «## 3.2 Diseño», «**4. Plan**», «1. », «2) », «(3) ».
_LINE_NUMBERING = (
    re.compile(r"(?m)^([ \t]{0,3}#{1,6}[ \t]+)\d+(?:\.\d+)*\.?(?=[ \t])"),
    re.compile(r"(?m)^([ \t]*[*_]{1,3})\d+(?:\.\d+)*\.?(?=[ \t])"),
    re.compile(r"(?m)^([ \t]*)\d+[.)](?=[ \t])"),
    re.compile(r"(?m)^([ \t]*)\(\d+\)(?=[ \t])"),
)
# «Tabla 2», «Figura 3.1», «Sección 4», «versión 1.2»: el número rotula, no mide.
_LABELLED = re.compile(
    r"(?i)\b(?:tablas?|tables?|figuras?|figures?|figs?\.?|secci[oó]n(?:es)?|sections?|sec\.|"
    r"apartados?|cap[ií]tulos?|chapters?|ecuaci[oó]n(?:es)?|equations?|eqs?\.?|pasos?|steps?|"
    r"fases?|phases?|anexos?|ap[eé]ndices?|appendix|versi[oó]n|version|release|rev\.?|§)"
    r"[ \t ]*\d+(?:\.\d+)*(?![\d%])"
)
# Cita numérica: «[12]», «[3, 5]», «[2-4]».
_NUMERIC_CITATION = re.compile(r"\[\s*\d+(?:\s*[-–,;]\s*\d+)*\s*\]")

_YEAR = r"(?:1[5-9]|20)\d{2}[a-z]?"
# Un paréntesis o corchete con un nombre propio y un año: «(García et al., 2019; Smith, 2020)».
_CITATION_GROUP = re.compile(
    rf"[(\[][^()\[\]\n]*?[A-ZÁÉÍÓÚÑ][^()\[\]\d\n]*?\b{_YEAR}\b[^()\[\]\n]*[)\]]"
)
# «García et al. (2019)», «García (2019)»: año solo entre paréntesis tras un nombre.
_NARRATIVE_CITATION = re.compile(rf"(?<=[A-Za-zÁ-ú.])[ \t]*\([ \t]*{_YEAR}[ \t]*\)")
# «García et al., 2019», «Smith y Lee, 2020a» sin paréntesis.
_NAME_YEAR = re.compile(
    rf"\b[A-ZÁÉÍÓÚÑ][^\W\d_]+(?:[ \t]+(?:et al\.?|y|and|&)(?:[ \t]+[A-ZÁÉÍÓÚÑ][^\W\d_]+)?)?,[ \t]*{_YEAR}"
)
_YEAR_ONLY = re.compile(rf"\b{_YEAR}\b")

_NUMBER = re.compile(r"(?<![\d.,])\d+(?:[.,]\d+)*")
_UNIT_SPACED = (
    r"%|‰|°[CF]|ms|µs|ns|min|fps|rps|rpm|px|[kMGT]?Hz|[kMGT]i?B|kg|mg|km|cm|mm|"
    r"por ciento|per ?cent|percent|USD|EUR|[smhgmWV]"
)
_UNIT_ATTACHED = _UNIT_SPACED + r"|[dAxX×kKM°]"
_SPACED = re.compile(rf"[   ]?(?:{_UNIT_SPACED})(?![A-Za-zÁ-ú])")
_ATTACHED = re.compile(rf"(?:{_UNIT_ATTACHED})(?![A-Za-zÁ-ú])")
_PERCENT = re.compile(r"[   ]?(?:%|por ciento|per ?cent|percent)(?![A-Za-zÁ-ú])", re.IGNORECASE)
_CURRENCY_BEFORE = re.compile(r"[$€£]\s?$")
_LETTER = re.compile(r"[A-Za-zÁ-ú]")

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡\"“*_(\[])")
MAX_SENTENCE_CHARS = 280


@dataclass(frozen=True)
class Figure:
    """Una cifra del texto: cómo se escribió, su forma canónica y dónde está."""

    text: str
    #: Formas canónicas (más de una solo si el separador es ambiguo, «1.234»).
    canon: FrozenSet[str]
    offset: int
    line: int
    sentence: str = field(compare=False, default="")


def canonical(raw: str, percent: bool = False) -> Optional[FrozenSet[str]]:
    """Forma canónica de un número escrito, o `None` si no es un número (versión, lista).

    Unifica el separador decimal y quita el de miles. «1.234» es ambiguo (1234 en español, 1,234
    en inglés): devuelve **las dos** lecturas y dos cifras coinciden si comparten alguna.
    """
    suffix = "%" if percent else ""
    seps = [m for m in re.finditer(r"[.,]", raw)]
    if not seps:
        return frozenset({_trim(raw) + suffix})
    kinds = {m.group(0) for m in seps}
    groups = re.split(r"[.,]", raw)
    first, rest = groups[0], groups[1:]
    thousands = len(first) <= 3 and all(len(g) == 3 for g in rest)
    if len(kinds) == 2:
        # La última es el decimal; la otra, de miles.
        last = raw[seps[-1].start()]
        other = "," if last == "." else "."
        if raw.count(last) != 1 or not _grouped(raw.split(last)[0], other):
            return None
        whole, frac = raw.split(last)
        return frozenset({_decimal(whole.replace(other, ""), frac) + suffix})
    if len(seps) > 1:
        # «1.234.567» (miles) pero no «0.4.0» (versión).
        return frozenset({"".join(groups).lstrip("0") or "0"}) if thousands else None
    if thousands and first != "0" and first.lstrip("0") != "":
        # «1.234» / «1,234»: miles o decimal.
        return frozenset({first.lstrip("0") + rest[0] + suffix, _decimal(first, rest[0]) + suffix})
    return frozenset({_decimal(first, rest[0]) + suffix})


def _grouped(whole: str, sep: str) -> bool:
    parts = whole.split(sep)
    return len(parts[0]) <= 3 and all(len(p) == 3 for p in parts[1:])


def _trim(digits: str) -> str:
    return digits.lstrip("0") or "0"


def _decimal(whole: str, frac: str) -> str:
    frac = frac.rstrip("0")
    return _trim(whole) + ("." + frac if frac else "")


def numbers(text: str) -> FrozenSet[str]:
    """Todas las formas canónicas de todos los números de `text`, sin excepciones.

    Es lo que vale como **origen**: un origen puede decir «SHA-256» o «v2» y su número sirve.
    """
    found: set = set()
    for m in _NUMBER.finditer(text or ""):
        percent = bool(_PERCENT.match(text, m.end()))
        forms = canonical(m.group(0), percent)
        if forms:
            found |= forms
    return frozenset(found)


def _blank(text: str, pattern: re.Pattern) -> str:
    """Sustituye lo que casa por espacios, conservando posiciones y saltos de línea."""
    return pattern.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def _mask_years(text: str) -> str:
    def years(m: re.Match) -> str:
        return _YEAR_ONLY.sub(lambda y: " " * len(y.group(0)), m.group(0))

    return _NAME_YEAR.sub(years, _NARRATIVE_CITATION.sub(years, _CITATION_GROUP.sub(years, text)))


def _mask_front_metadata(text: str) -> str:
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if i >= _MAX_FRONT_LINES or _H2.match(line):
            break
        if _META_LINE.match(line):
            lines[i] = " " * len(line)
    return "\n".join(lines)


def _examined(text: str) -> str:
    """El texto con todo lo que no se examina sustituido por espacios (mismas posiciones)."""
    before, after = split_references_section(text)
    keep = [False] * len(text)
    for part in (before, after):
        if part:
            start = text.find(part) if part is before else text.rfind(part)
            for i in range(start, start + len(part)):
                keep[i] = True
    masked = "".join(c if k or c == "\n" else " " for c, k in zip(text, keep))
    masked = _mask_front_metadata(masked)
    for pattern in (_URL, _DOI, _ARXIV, _EMAIL, _NUMERIC_CITATION, _LABELLED):
        masked = _blank(masked, pattern)
    for pattern in _LINE_NUMBERING:
        masked = pattern.sub(
            lambda m: m.group(1) + " " * (len(m.group(0)) - len(m.group(1))), masked
        )
    return _mask_years(masked)


def _is_small_integer(forms: FrozenSet[str]) -> bool:
    return len(forms) == 1 and all(
        f.isdigit() and int(f) <= SMALL_INTEGER_MAX for f in forms
    )


def _sentence(text: str, offset: int) -> str:
    start = text.rfind("\n", 0, offset) + 1
    end = text.find("\n", offset)
    end = len(text) if end < 0 else end
    line = text[start:end]
    at = offset - start
    pos = 0
    for m in _SENTENCE_END.finditer(line):
        if at < m.start():
            break
        pos = m.end()
    stop = next((m.start() for m in _SENTENCE_END.finditer(line) if m.start() > at), len(line))
    sentence = " ".join(line[pos:stop].replace("|", " ").split())
    if len(sentence) > MAX_SENTENCE_CHARS:
        sentence = sentence[: MAX_SENTENCE_CHARS - 1].rstrip() + "…"
    return sentence


def figures(text: str) -> List[Figure]:
    """Las cifras del cuerpo del manuscrito, en orden de aparición."""
    text = text or ""
    view = _examined(text)
    out: List[Figure] = []
    for m in _NUMBER.finditer(view):
        start, end = m.span()
        before = view[max(0, start - 2):start]
        # Nombre con número: «H2O», «x86», «SHA-256», «GPT-4o».
        if (before[-1:] and _LETTER.match(before[-1])) or (
            len(before) == 2 and before[1] in "-_–" and _LETTER.match(before[0])
        ):
            continue
        spaced = _PERCENT.match(view, end)
        unit = spaced or _SPACED.match(view, end) or _ATTACHED.match(view, end)
        currency = _CURRENCY_BEFORE.search(view[max(0, start - 2):start])
        if not unit and not currency and end < len(view) and _LETTER.match(view[end]):
            continue  # «3D», «5G», «2FA», «4th»: nombre u ordinal, no medida
        forms = canonical(m.group(0), bool(spaced))
        if forms is None:
            continue  # versión («0.4.0») o lista
        if not unit and not currency and _is_small_integer(forms):
            continue
        written = m.group(0) + ("%" if spaced else "")
        out.append(Figure(
            text=written, canon=forms, offset=start,
            line=text.count("\n", 0, start) + 1, sentence=_sentence(text, start),
        ))
    return out


def origin_forms(texts: Iterable[Optional[str]]) -> FrozenSet[str]:
    """Unión de las formas canónicas de todos los números de unos textos de origen."""
    found: set = set()
    for t in texts:
        if t:
            found |= numbers(t)
    return frozenset(found)
