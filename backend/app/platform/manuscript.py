"""Estructura de un manuscrito Markdown y verificación de que un reescrito no pierde contenido.

SPEC-044 (parte A, AC1/AC2/AC5/AC6). El Formateador solo puede cambiar las marcas de cita y
añadir la bibliografía; todo lo demás debe salir idéntico. En vez de fiarse del modelo, este
módulo **comprueba** que el texto antes y después coincide bloque a bloque una vez retiradas las
marcas de cita, y trocea el manuscrito sin perder un solo carácter para no enviar nunca a un
modelo más de lo que cabe en su ventana.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Tuple

_HEADING = re.compile(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+\S")
_HEADING_LEVEL = re.compile(r"(?m)^[ \t]{0,3}(#{1,6})[ \t]+\S")
_BLANK = re.compile(r"\n[ \t]*\n")
_REF_HEADING = re.compile(
    # También «**Referencias:**»: los modelos pequeños escriben su lista en negrita (#748).
    r"(?im)^[ \t]*(#{0,6})[ \t]*[*_]{0,3}[ \t]*(referencias|references|bibliograf[ií]a|bibliography)"
    r"[ \t]*:?[*_]{0,3}[ \t:]*$"
)

_SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_UPPER = "A-ZÁÉÍÓÚÜÑ"

# Marcas de cita que un reescrito legítimo puede cambiar. Se retiran de AMBOS textos antes de
# compararlos: lo que quede tiene que ser idéntico. Los números de 1-3 cifras evitan tragarse años.
_CITATION_MARKS = (
    re.compile(r"\[\s*F\d+(?:\s*[,;]\s*F\d+)*\s*\]"),                       # [F1], [F1, F3]
    re.compile(r"\[\s*\d{1,3}(?:\s*[,;–-]\s*\d{1,3})*\s*\]"),               # [1], [1, 3], [1-3]
    re.compile(r"\(\s*\d{1,3}(?:\s*[,;–-]\s*\d{1,3})*\s*\)"),               # (1,3)
    re.compile(rf"[{_SUPERSCRIPTS}]+(?:,[{_SUPERSCRIPTS}]+)*"),            # superíndices
    # (Smith, 2020), (Smith & Lee 2020; Ruiz et al., 2021a)
    re.compile(
        rf"\(\s*[{_UPPER}][^()]*?[ ,](?:19|20)\d{{2}}[a-z]?"
        rf"(?:\s*;\s*[{_UPPER}][^()]*?[ ,](?:19|20)\d{{2}}[a-z]?)*\s*\)"
    ),
)


# Un marcador `[F#]` (o grupo `[F1, F3]`) del Redactor. Mismo patrón que la primera marca de arriba.
_F_MARKER = r"\[\s*F\d+(?:\s*[,;]\s*F\d+)*\s*\]"
# «[F2] y [F2]», «[F2], [F2]», «[F2] [F2]»: el mismo marcador dos veces seguidas (#766).
_REPEATED_MARKER = re.compile(
    rf"({_F_MARKER})(?:[ \t]*(?:,|;|&|\by\b|\band\b|\be\b)[ \t]*|[ \t]+)\1"
)
# «**[F1] Título [F1]**»: la misma cita antes y después del título en una línea (lista de estudios).
_DOUBLE_CITED_TITLE = re.compile(
    rf"(?m)^([ \t]*(?:[-*+]|\d+[.)])?[ \t]*[*_]{{0,3}}[ \t]*)({_F_MARKER})([ \t]+[^\n\[\]]*?)[ \t]*\2"
    rf"(?=[ \t]*[*_]{{0,3}}[ \t]*[.;:,]?[ \t]*$)"
)


def collapse_repeated_markers(text: str) -> str:
    """Colapsa marcadores `[F#]` idénticos contiguos y la doble cita de un título (#766).

    Solo toca marcadores iguales entre sí; el resto del texto queda como está. Los normaliza
    también `is_lossless`, así que quitar el duplicado (y su «y») no cuenta como pérdida.
    """
    out = text or ""
    prev = None
    while prev != out:
        prev = out
        out = _REPEATED_MARKER.sub(lambda m: m.group(1), out)
    return _DOUBLE_CITED_TITLE.sub(lambda m: m.group(1) + m.group(2) + m.group(3), out)


def strip_citation_marks(text: str) -> str:
    """Retira las marcas de cita (`[F1]`, `[1]`, `(1,3)`, superíndices, `(Autor, 2020)`)."""
    out = text or ""
    for pattern in _CITATION_MARKS:
        out = pattern.sub("", out)
    return out


def _normalize(block: str) -> str:
    block = strip_citation_marks(collapse_repeated_markers(block))
    block = re.sub(r"\s+", " ", block).strip()
    return re.sub(r"\s+([.,;:!?])", r"\1", block)


def normalized_blocks(text: str) -> List[str]:
    """Bloques (párrafos y cabeceras) del texto, sin marcas de cita ni espacios sobrantes."""
    blocks = (_normalize(b) for b in _BLANK.split(text or ""))
    return [b for b in blocks if b]


@dataclass(frozen=True)
class LosslessCheck:
    ok: bool
    reason: str = ""
    original_blocks: int = 0
    candidate_blocks: int = 0


def is_lossless(original: str, candidate: str) -> LosslessCheck:
    """¿Es `candidate` el mismo texto que `original` salvo las marcas de cita?

    Compara bloque a bloque y en orden. No acepta más ni menos bloques, ni una palabra cambiada:
    un modelo que resume, omite o reordena una sección no pasa, mida lo que mida su salida.
    """
    a, b = normalized_blocks(original), normalized_blocks(candidate)
    if a == b:
        return LosslessCheck(True, "", len(a), len(b))
    if len(a) != len(b):
        reason = f"el texto tenía {len(a)} bloque(s) y el resultado {len(b)}"
    else:
        i = next(i for i, (x, y) in enumerate(zip(a, b)) if x != y)
        reason = f"el bloque {i + 1} cambia: «{a[i][:60]}…»"
    return LosslessCheck(False, reason, len(a), len(b))


def structure_counts(text: str) -> Tuple[int, int]:
    """`(cabeceras, párrafos)` del texto. Para la traza de explicabilidad (AC7)."""
    headings = paragraphs = 0
    for block in _BLANK.split(text or ""):
        if not block.strip():
            continue
        if _HEADING.match(block.strip()):
            headings += 1
        else:
            paragraphs += 1
    return headings, paragraphs


def split_references_section(text: str) -> Tuple[str, str]:
    """Separa el manuscrito en `(antes, después)` de su lista de referencias (AC6).

    Se quita solo el bloque de referencias: desde la última cabecera «Referencias» hasta la
    siguiente cabecera de igual o mayor nivel (o, si la cabecera no es Markdown, hasta la
    siguiente cabecera). Lo que vaya detrás —un apéndice, por ejemplo— se conserva en `después`.
    Sin cabecera de referencias, todo el texto es `antes`.
    """
    if not text:
        return "", ""
    matches = list(_REF_HEADING.finditer(text))
    if not matches:
        return text.strip(), ""
    m = matches[-1]
    level = len(m.group(1))
    before = text[: m.start()].rstrip()
    rest = text[m.end():]
    for h in _HEADING_LEVEL.finditer(rest):
        if level == 0 or len(h.group(1)) <= level:
            return before, rest[h.start():].strip()
    return before, ""


@dataclass(frozen=True)
class Chunk:
    text: str
    sendable: bool  # False: un solo párrafo mayor que el límite; no debe enviarse a un modelo


def split_chunks(text: str, max_chars: int) -> List[Chunk]:
    """Trocea el manuscrito por secciones sin perder ni un carácter (AC5).

    `"".join(c.text for c in split_chunks(t, n)) == t` siempre. Cada trozo enviable mide como
    mucho `max_chars`; un párrafo que por sí solo lo supera se devuelve aparte y marcado como no
    enviable, para dejarlo como está en vez de mandarlo recortado.
    """
    if not text:
        return []
    cuts = [0] + [m.start() for m in _HEADING.finditer(text) if m.start() > 0] + [len(text)]
    chunks: List[Chunk] = []
    for a, b in zip(cuts, cuts[1:]):
        section = text[a:b]
        if len(section) <= max_chars:
            chunks.append(Chunk(section, True))
            continue
        pieces, pos = [], 0
        for m in _BLANK.finditer(section):
            pieces.append(section[pos:m.end()])
            pos = m.end()
        if pos < len(section):
            pieces.append(section[pos:])
        acc = ""
        for piece in pieces:
            if len(piece) > max_chars:
                if acc:
                    chunks.append(Chunk(acc, True))
                    acc = ""
                chunks.append(Chunk(piece, False))
                continue
            if acc and len(acc) + len(piece) > max_chars:
                chunks.append(Chunk(acc, True))
                acc = ""
            acc += piece
        if acc:
            chunks.append(Chunk(acc, True))
    return chunks
