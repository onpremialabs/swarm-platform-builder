"""Tablas de la propuesta del autor: extracción y revisión (SPEC-046 / T34.8, AC15, AC16, AC22).

Las tablas se **extraen sin modelo** del archivo que la persona sube (LaTeX, Markdown o PDF) y se
guardan en el artículo (`articles.proposal_tables`) para que las revise antes de ejecutar:
corregir celdas, descartarla, elegir la sección del tipo donde va y marcarla como «mediciones».
La revisión es parte del artículo, así que se puede dejar a medias y retomar.

Qué se usa al componer el manuscrito (`author_tables.py`) lo decide solo esto: una tabla se usa si
está **confirmada** y es **legible**. LaTeX y Markdown se leen con exactitud, así que nacen
confirmadas (la persona puede descartarlas o corregirlas); una tabla de PDF sale de una heurística
sobre el texto con su disposición, así que nace `pending` y no se usa hasta que la confirma.

Lo que no se sabe leer no se arregla en silencio: la tabla queda `readable = false` con su
`problem`, con lo que se pudo leer y el texto original (`raw`), y no se usa hasta que la persona la
transcribe. Nunca se sustituye por una versión redactada.

Límites (AC22): más de 20 tablas o 2 000 celdas **sin descartar** impiden ejecutar. Para acotar lo
que se guarda, un archivo con más de 200 tablas o 20 000 celdas se rechaza al subirlo.
"""
from __future__ import annotations

import io
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

PENDING, CONFIRMED, DISCARDED = "pending", "confirmed", "discarded"
STATUSES = (PENDING, CONFIRMED, DISCARDED)

#: AC22: lo que se puede ejecutar. Se cuentan las tablas que no se han descartado.
MAX_TABLES = 20
MAX_CELLS = 2_000
#: Lo que se guarda como máximo (por encima, la propuesta se rechaza al subirla).
MAX_STORED_TABLES = 200
MAX_STORED_CELLS = 20_000

MAX_CAPTION = 300
MAX_CELL_CHARS = 1_000
MAX_COLUMNS = 40
MAX_ROWS = 500
RAW_CHARS = 2_000

#: Problemas por los que una tabla no se pudo leer (`problem`).
RAGGED = "ragged_rows"
UNSUPPORTED_LATEX = "unsupported_latex"
EMPTY = "empty"
CELL_TOO_LONG = "cell_too_long"
TOO_LARGE = "too_large"

_SECTION_ID = re.compile(r"^[a-z][a-z0-9_]{0,49}$")
_CAPTION_LABEL = re.compile(r"^\s*(?:tabla|table|tab\.)\s*[\w.\-]*\s*[:.\-–—]?\s*", re.IGNORECASE)


class TablesError(Exception):
    """La revisión no es válida; `status` es el código HTTP."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

    @property
    def detail(self) -> Dict[str, str]:
        return {"code": self.code, "message": self.message}


# ── Cuadrícula ──────────────────────────────────────────────────────────────

def _cell(value: Any) -> str:
    """Una celda es una línea de texto: los saltos y espacios repetidos se reducen a uno."""
    return " ".join(str(value if value is not None else "").split())


def grid_problem(header: List[str], rows: List[List[str]]) -> Optional[str]:
    """Por qué la cuadrícula no es una tabla utilizable, o `None` si lo es."""
    if not header or not rows:
        return EMPTY
    if len(header) > MAX_COLUMNS or len(rows) > MAX_ROWS:
        return TOO_LARGE
    if any(len(r) != len(header) for r in rows):
        return RAGGED
    if any(len(c) > MAX_CELL_CHARS for c in header) or any(len(c) > MAX_CELL_CHARS for r in rows for c in r):
        return CELL_TOO_LONG
    if not any(header) and not any(c for r in rows for c in r):
        return EMPTY
    return None


def cell_count(table: Mapping[str, Any]) -> int:
    return len(table.get("header") or []) + sum(len(r) for r in table.get("rows") or [])


def _new_table(
    index: int, source: str, caption: str, header: List[str], rows: List[List[str]],
    *, heading: str = "", page: Optional[int] = None, raw: str = "", problem: Optional[str] = None,
) -> Dict[str, Any]:
    header = [_cell(c) for c in header]
    rows = [[_cell(c) for c in r] for r in rows]
    problem = problem or grid_problem(header, rows)
    readable = problem is None
    return {
        "id": f"t{index}",
        "source": source,
        "caption": _cell(caption)[:MAX_CAPTION],
        "header": header,
        "rows": rows,
        "heading": _cell(heading)[:200],
        "page": page,
        "readable": readable,
        "problem": problem,
        # Lo que no se leyó bien se conserva tal cual para que la persona lo transcriba.
        "raw": "" if readable else raw[:RAW_CHARS],
        # Markdown y LaTeX se leen con exactitud: nacen confirmadas. PDF no (heurística).
        "status": CONFIRMED if readable and source != "pdf" else PENDING,
        "section": None,
        "measurements": False,
        "edited": False,
    }


# ── Markdown ────────────────────────────────────────────────────────────────

_MD_DELIM_CELL = re.compile(r"^:?-{1,}:?$")
_MD_HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.*?)\s*#*\s*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_CAPTION_LINE = re.compile(r"^\s*[*_]{0,2}\s*(?:tabla|table|tab\.)\s*[\w.\-]*\s*[:.\-–—]", re.IGNORECASE)


def _md_cells(line: str) -> List[str]:
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    cells, current, escaped = [], [], False
    for ch in body:
        if escaped:
            current.append(ch if ch == "|" else "\\" + ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "|":
            cells.append("".join(current))
            current = []
        else:
            current.append(ch)
    if escaped:
        current.append("\\")
    cells.append("".join(current))
    return [c.strip() for c in cells]


def _is_md_delimiter(line: str) -> bool:
    if "-" not in line or "|" not in line:
        return False
    cells = _md_cells(line)
    return len(cells) >= 1 and all(_MD_DELIM_CELL.match(c) for c in cells)


def _clean_caption(line: str) -> str:
    return _cell(re.sub(r"^[*_]+|[*_]+$", "", line.strip()).strip("*_ "))


def _caption_around(lines: List[str], start: int, end: int) -> str:
    """Rótulo «Tabla N: …» justo antes de la tabla o justo después (con una línea en blanco)."""
    before = [l for l in lines[max(0, start - 3):start]]
    for line in reversed(before):
        if not line.strip():
            continue
        return _clean_caption(line) if _CAPTION_LINE.match(line) else ""
    after = [l for l in lines[end:end + 3] if l.strip()]
    if after and _CAPTION_LINE.match(after[0]):
        return _clean_caption(after[0])
    return ""


def extract_markdown(text: str) -> List[Dict[str, Any]]:
    lines = text.splitlines()
    tables: List[Dict[str, Any]] = []
    heading, fence = "", None
    i = 0
    while i < len(lines):
        line = lines[i]
        mark = _FENCE.match(line)
        if mark:
            if fence is None:
                fence = mark.group(1)[0]
            elif mark.group(1)[0] == fence:
                fence = None
            i += 1
            continue
        if fence is not None:
            i += 1
            continue
        h = _MD_HEADING.match(line)
        if h:
            heading = h.group(1)
        if ("|" in line and i + 1 < len(lines) and _is_md_delimiter(lines[i + 1])
                and len(_md_cells(line)) == len(_md_cells(lines[i + 1]))):
            header = _md_cells(line)
            j = i + 2
            rows: List[List[str]] = []
            while j < len(lines) and lines[j].strip() and "|" in lines[j]:
                rows.append(_md_cells(lines[j]))
                j += 1
            tables.append(_new_table(
                len(tables) + 1, "markdown", _caption_around(lines, i, j), header, rows,
                heading=heading, raw="\n".join(lines[i:j]),
            ))
            i = j
            continue
        i += 1
    return tables


# ── LaTeX ───────────────────────────────────────────────────────────────────

_TEX_ENVS = ("tabular", "tabularx", "tabular*", "longtable", "array")
_TEX_BEGIN = re.compile(r"\\begin\{(tabular\*?|tabularx|longtable)\}")
_TEX_SECTION = re.compile(r"\\(?:sub)*section\*?\s*(?:\[[^\]]*\])?\s*\{")
_TEX_RULES = re.compile(
    r"\\(?:hline|toprule|midrule|bottomrule|endhead|endfirsthead|endfoot|endlastfoot|noalign)\b"
    r"|\\(?:cline|cmidrule)\s*(?:\([^)]*\))?\s*\{[^}]*\}"
    r"|\\label\{[^}]*\}"
)
_TEX_WRAP = re.compile(r"\\(?:textbf|textit|emph|texttt|textrm|textsf|textsc|underline|mbox)\s*\{([^{}]*)\}")
_TEX_MULTI = re.compile(r"\\multicolumn\s*\{(\d+)\}\s*\{[^{}]*\}\s*\{((?:[^{}]|\{[^{}]*\})*)\}")
_TEX_ESCAPES = {"\\%": "%", "\\&": "&", "\\_": "_", "\\#": "#", "\\$": "$", "\\{": "{", "\\}": "}"}


def _balanced(text: str, start: int) -> Tuple[str, int]:
    """Contenido del grupo `{...}` que abre en `start` y la posición tras su cierre."""
    assert text[start] == "{"
    depth, i = 0, start
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i], i + 1
        i += 1
    return text[start + 1:], len(text)


def _strip_comments(text: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", line) for line in text.splitlines())


def _tex_clean(cell: str) -> Tuple[str, bool]:
    """Texto de una celda y si quedó algo que no se supo convertir."""
    prev = None
    while prev != cell:
        prev = cell
        cell = _TEX_WRAP.sub(r"\1", cell)
    for tex, plain in _TEX_ESCAPES.items():
        cell = cell.replace(tex, plain)
    cell = cell.replace("~", " ").replace("\\,", " ").replace("\\ ", " ")
    outside_math = re.sub(r"\$[^$]*\$", "", cell)
    residue = bool(re.search(r"\\[A-Za-z]+|[{}]", outside_math))
    return _cell(cell), residue


def _split_unescaped(text: str, sep: str) -> List[str]:
    parts, current, i = [], [], 0
    while i < len(text):
        if text.startswith(sep, i):
            parts.append("".join(current))
            current = []
            i += len(sep)
            continue
        if text[i] == "\\" and i + 1 < len(text):
            current.append(text[i:i + 2])
            i += 2
            continue
        current.append(text[i])
        i += 1
    parts.append("".join(current))
    return parts


def _tex_headings(text: str) -> List[Tuple[int, str]]:
    found = []
    for m in _TEX_SECTION.finditer(text):
        title, _ = _balanced(text, m.end() - 1)
        found.append((m.start(), _cell(_TEX_WRAP.sub(r"\1", title))))
    return found


def extract_latex(text: str) -> List[Dict[str, Any]]:
    src = _strip_comments(text)
    headings = _tex_headings(src)
    envs = [(m.start(), m.end(), m.group(1)) for m in _TEX_BEGIN.finditer(src)]
    floats = [(m.start(), m.end()) for m in re.finditer(r"\\begin\{table\*?\}.*?\\end\{table\*?\}", src, re.S)]
    tables: List[Dict[str, Any]] = []
    consumed_until = 0
    for start, after_begin, env in envs:
        if start < consumed_until:
            continue  # anidada: forma parte de la tabla exterior, que ya quedó sin leer
        end_tag = f"\\end{{{env}}}"
        end = src.find(end_tag, after_begin)
        if end < 0:
            continue
        body = src[after_begin:end]
        # Argumentos: `[pos]`, y las llaves del tipo de tabla (1; `tabularx` y `tabular*` llevan 2).
        stripped = body.lstrip()
        pos = len(body) - len(stripped)
        if stripped.startswith("["):
            pos += stripped.index("]") + 1 if "]" in stripped else 0
        for _ in range(2 if env in ("tabularx", "tabular*") else 1):
            while pos < len(body) and body[pos].isspace():
                pos += 1
            if pos < len(body) and body[pos] == "{":
                _, pos = _balanced(body, pos)
        content = body[pos:]
        consumed_until = end + len(end_tag)
        nested = bool(_TEX_BEGIN.search(content))
        # Rótulo: el `\caption` de la tabla flotante que la contiene, o el propio del longtable.
        caption = ""
        container = next((f for f in floats if f[0] < start and end < f[1]), None)
        scope = src[container[0]:container[1]] if container else content
        cm = re.search(r"\\caption\s*(?:\[[^\]]*\])?\s*\{", scope)
        if cm:
            raw_caption, _ = _balanced(scope, cm.end() - 1)
            caption = _tex_clean(raw_caption)[0]
        while True:  # un `\caption` dentro del cuerpo (longtable) no es una fila
            m = re.search(r"\\caption\s*(?:\[[^\]]*\])?\s*\{", content)
            if not m:
                break
            _, after = _balanced(content, m.end() - 1)
            content = content[:m.start()] + content[after:]
        content = _TEX_RULES.sub("", content)
        content = re.sub(r"\\\\\s*(?:\[[^\]]*\]|\*)?", "\\\\\\\\", content)
        raw_rows = [r for r in _split_unescaped(content, "\\\\") if r.strip()]
        unsupported = nested
        parsed: List[List[str]] = []
        for row in raw_rows:
            cells = []
            for piece in _split_unescaped(row, "&"):
                multi = _TEX_MULTI.fullmatch(piece.strip())
                if multi:
                    unsupported = True
                    cells.append(multi.group(2))
                    cells.extend([""] * (int(multi.group(1)) - 1))
                    continue
                if re.search(r"\\multirow|\\begin\{", piece):
                    unsupported = True
                value, residue = _tex_clean(piece)
                unsupported = unsupported or residue
                cells.append(value)
            parsed.append(cells)
        heading = next((t for p, t in reversed(headings) if p < start), "")
        header, rows = (parsed[0], parsed[1:]) if parsed else ([], [])
        tables.append(_new_table(
            len(tables) + 1, "latex", caption, header, rows, heading=heading,
            raw=src[start:consumed_until], problem=UNSUPPORTED_LATEX if unsupported else None,
        ))
    return tables


# ── PDF ─────────────────────────────────────────────────────────────────────

_PDF_GAP = re.compile(r"\s{2,}")
_PDF_NUMBERED_HEADING = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s+\S[^.]{0,70}$")
_PDF_MIN_ROWS = 3


def _pdf_pages(raw: bytes) -> List[str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw))
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text(extraction_mode="layout") or "")
        except Exception:
            pages.append("")
    return pages


def extract_pdf(raw: bytes) -> List[Dict[str, Any]]:
    """Tablas de un PDF por heurística sobre el texto con su disposición.

    Una tabla es una racha de al menos tres líneas seguidas cuyas celdas se separan por dos o más
    espacios. No hay detección de líneas ni de celdas vacías: una racha cuyas líneas no tienen todas
    el mismo número de celdas se guarda **sin leer** (`ragged_rows`), no se adivina.
    """
    tables: List[Dict[str, Any]] = []
    heading = ""
    for page_number, page in enumerate(_pdf_pages(raw), start=1):
        lines = [l.rstrip() for l in page.splitlines()]
        i = 0
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            cells = [c for c in _PDF_GAP.split(line.strip()) if c]
            is_row = len(cells) >= 2 and not _CAPTION_LINE.match(line)
            if not is_row:
                if _PDF_NUMBERED_HEADING.match(line) and not _CAPTION_LINE.match(line):
                    heading = line.strip()
                i += 1
                continue
            j = i
            block: List[List[str]] = []
            while j < len(lines):
                row = [c for c in _PDF_GAP.split(lines[j].strip()) if c]
                if len(row) < 2 or _CAPTION_LINE.match(lines[j]):
                    break
                block.append(row)
                j += 1
            if len(block) < _PDF_MIN_ROWS:
                i = j
                continue
            caption = ""
            prev = next((l for l in reversed(lines[max(0, i - 2):i]) if l.strip()), "")
            nxt = next((l for l in lines[j:j + 2] if l.strip()), "")
            if _CAPTION_LINE.match(prev):
                caption = prev
            elif _CAPTION_LINE.match(nxt):
                caption = nxt
            widths = [len(r) for r in block]
            raw_text = "\n".join(lines[i:j])
            tables.append(_new_table(
                len(tables) + 1, "pdf", _clean_caption(caption), block[0], block[1:],
                heading=heading, page=page_number, raw=raw_text,
                problem=RAGGED if len(set(widths)) > 1 else None,
            ))
            i = j
    return tables


# ── Entrada ─────────────────────────────────────────────────────────────────

def extract(filename: str, raw: bytes, text: str) -> List[Dict[str, Any]]:
    """Las tablas de la propuesta según su formato. `TablesError` si son demasiadas para guardarlas."""
    name = (filename or "").lower()
    try:
        if name.endswith(".pdf"):
            tables = extract_pdf(raw)
        elif name.endswith(".tex"):
            tables = extract_latex(text)
        else:
            tables = extract_markdown(text)
    except Exception:  # un extractor roto no impide guardar la propuesta: se dice que no hay tablas
        tables = []
    if len(tables) > MAX_STORED_TABLES or sum(cell_count(t) for t in tables) > MAX_STORED_CELLS:
        raise TablesError(
            422, "proposal_too_many_tables",
            f"La propuesta tiene demasiadas tablas (máx. {MAX_STORED_TABLES} tablas y "
            f"{MAX_STORED_CELLS} celdas): divídela o quita las que no aporten",
        )
    return tables


# ── Revisión ────────────────────────────────────────────────────────────────

def load(article: Any) -> List[Dict[str, Any]]:
    value = getattr(article, "proposal_tables", None)
    return [dict(t) for t in value] if isinstance(value, list) else []


def counts(tables: List[Mapping[str, Any]]) -> Dict[str, int]:
    """Tablas y celdas que cuentan para el límite: las que no se han descartado."""
    active = [t for t in tables if t.get("status") != DISCARDED]
    return {
        "total": len(tables),
        "active": len(active),
        "cells": sum(cell_count(t) for t in active),
        "pending": sum(1 for t in active if t.get("status") == PENDING),
        "unreadable": sum(1 for t in active if not t.get("readable")),
    }


def limit_problem(tables: List[Mapping[str, Any]]) -> Optional[Tuple[str, str]]:
    """`(código, mensaje)` si hay tablas de más para ejecutar (AC22), o `None`."""
    c = counts(tables)
    if c["active"] > MAX_TABLES:
        return (
            "too_many_tables",
            f"La propuesta tiene {c['active']} tablas por revisar y el máximo para ejecutar es "
            f"{MAX_TABLES}: descarta las que sobran antes de ejecutar",
        )
    if c["cells"] > MAX_CELLS:
        return (
            "too_many_cells",
            f"Las tablas de la propuesta suman {c['cells']} celdas y el máximo para ejecutar es "
            f"{MAX_CELLS}: descarta las que sobran antes de ejecutar",
        )
    return None


def _invalid(message: str, code: str = "table_invalid") -> TablesError:
    return TablesError(422, code, message)


def update(article: Any, table_id: str, patch: Mapping[str, Any]) -> Dict[str, Any]:
    """Aplica la revisión de la persona a una tabla y la guarda. `TablesError` si no vale.

    Solo se tocan las claves presentes en `patch`. Corregir la cuadrícula la hace legible si ahora
    lo es; confirmar una tabla que sigue sin poder leerse se rechaza.
    """
    tables = load(article)
    index = next((i for i, t in enumerate(tables) if t.get("id") == table_id), None)
    if index is None:
        raise TablesError(404, "table_not_found", "No existe esa tabla en la propuesta")
    table = tables[index]

    if "caption" in patch:
        caption = _cell(patch["caption"])
        if len(caption) > MAX_CAPTION:
            raise _invalid(f"El título de la tabla admite hasta {MAX_CAPTION} caracteres")
        table["caption"] = caption
    if "header" in patch or "rows" in patch:
        header = patch.get("header", table["header"])
        rows = patch.get("rows", table["rows"])
        if not isinstance(header, list) or not isinstance(rows, list) or any(not isinstance(r, list) for r in rows):
            raise _invalid("La tabla debe ser una lista de columnas y una lista de filas")
        header = [_cell(c) for c in header]
        rows = [[_cell(c) for c in r] for r in rows]
        problem = grid_problem(header, rows)
        if problem is not None:
            raise _invalid(
                "Todas las filas deben tener tantas celdas como columnas y la tabla no puede estar "
                "vacía ni superar los límites de tamaño",
                code=f"table_{problem}",
            )
        if header != table["header"] or rows != table["rows"]:
            table["edited"] = True
        table["header"], table["rows"] = header, rows
        table["readable"], table["problem"], table["raw"] = True, None, ""
    if "section" in patch:
        section = patch["section"]
        if section is not None and not (isinstance(section, str) and _SECTION_ID.match(section)):
            raise _invalid("La sección no es válida")
        table["section"] = section
    if "measurements" in patch:
        if not isinstance(patch["measurements"], bool):
            raise _invalid("«mediciones» debe ser verdadero o falso")
        table["measurements"] = patch["measurements"]
    if "status" in patch:
        status = patch["status"]
        if status not in STATUSES:
            raise _invalid("El estado de la tabla no es válido")
        if status == CONFIRMED and not table.get("readable"):
            raise TablesError(
                422, "table_unreadable",
                "Esta tabla no se pudo leer: corrígela celda a celda antes de confirmarla",
            )
        table["status"] = status
    tables[index] = table
    article.proposal_tables = tables
    return table


def public(table: Mapping[str, Any]) -> Dict[str, Any]:
    return dict(table)
