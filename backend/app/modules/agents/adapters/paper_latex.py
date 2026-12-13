"""Renderizador determinista a LaTeX y BibTeX (SPEC-044, parte B; T32.4).

Hermano de ``paper_layout.py``: parte del mismo texto formateado (cuerpo en Markdown ya con
las citas convertidas y la bibliografia determinista) y produce un ``.tex`` y un ``.bib``. No
llama a ningun LLM, no abre la red y no compila nada.

Decisiones de diseno (ver bitacora de la tarea #699):

* **Escapado total (AC10).** Todo texto que viene del articulo pasa por :func:`escape_latex`:
  la barra invertida y las llaves se neutralizan, asi que ``\\write18``, ``\\input`` o
  ``\\immediate`` del contenido salen como texto inerte. Los unicos comandos del ``.tex`` son
  los que emite este modulo; la plantilla fija el conjunto de paquetes.
* **Citas sin alterar el texto (AC11).** Las citas del texto ya salieron convertidas por el
  Formateador (``[n]``, autor-ano o superindices). Se conservan **literales** y se envuelven en
  ``\\citeas{refN,...}{<literal>}``, que imprime exactamente ese texto y registra la clave con
  ``\\nocite``. Las claves son ``ref<n>``, con ``n`` el numero de la bibliografia determinista.
  Una cita que no se puede resolver contra una referencia se deja como texto, sin clave.
* **Mismas fuentes que la bibliografia impresa.** El ``.bib`` sale de ``_build_references`` del
  Formateador: misma regla de fuentes incompletas (SPEC-032/AC2), misma deduplicacion y mismo
  numero.
* **Imagenes** solo si el ``asset_resolver`` (almacen del proyecto) las resuelve; nunca se
  descarga nada.
"""
from __future__ import annotations

import base64
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Collection, Dict, List, Optional, Tuple

from app.modules.agents.adapters.paper_layout import _MANUAL_NUMBER_RE, _safe_href
from app.platform.authors import bibtex_name, split_authors
from app.platform.citation_style import AUTHOR_YEAR_STYLES, _author_year_label, _val
from app.platform.publication_gate.export_mode import DRAFT_SUFFIX
from app.platform.projects.output import TemplateEntry
from app.platform.publication_gate.references import is_citable

TEMPLATES = ("generic",)
DEFAULT_TEMPLATE = "generic"
BIB_NAME = "references"

_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    "<": r"\textless{}",
    ">": r"\textgreater{}",
    "|": r"\textbar{}",
    # Evitan que ``\item [x]`` o ``\\ [x]`` lean el texto como argumento opcional.
    "[": "{[}",
    "]": "{]}",
}
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


# La comilla recta ``"`` no es una comilla en LaTeX (#773): se escribe ```` al abrir y ``''`` al cerrar.
_QUOTE_OPENERS = "([{¿¡«“‘—–-/="
_AFTER_CLOSING = ".,;:!?)]}»"


def _quote(text: str, i: int, before: str) -> str:
    """Comilla de apertura o de cierre para el ``"`` de ``text[i]``.

    ``before`` es lo que precede a ``text`` en la linea: la negrita o la cursiva parten el texto en
    trozos, y sin ello la comilla que cierra ``"**asi**"`` pareceria de apertura.
    """
    prev = (before + text[:i]).rstrip("*_")[-1:]
    nxt = text[i + 1:i + 2]
    opens = (not prev or prev.isspace() or prev in _QUOTE_OPENERS or prev == '"') and not (
        nxt and (nxt.isspace() or nxt in _AFTER_CLOSING))
    return "``" if opens else "''"


def _escape(text: str, table: Dict[str, str], before: str) -> str:
    text = _CONTROL_RE.sub("", text or "")
    return "".join(_quote(text, i, before) if ch == '"' else table.get(ch, ch)
                   for i, ch in enumerate(text))


def escape_latex(text: str, *, before: str = "") -> str:
    """Escapa todo caracter con significado especial en LaTeX y descarta los de control."""
    return _escape(text, _ESCAPES, before)


# BibTeX cuenta las llaves sin mirar la barra invertida: ``\{`` descuadraria el campo.
_BIB_ESCAPES = {**_ESCAPES, "{": r"\textbraceleft{}", "}": r"\textbraceright{}"}


def _escape_bib(text: str) -> str:
    return _escape(text, _BIB_ESCAPES, "")


def _safe_latex_url(url: str) -> Optional[str]:
    """URL apta para ``\\href``: esquema permitido y sin caracteres de control de TeX."""
    href = _safe_href(url)
    if not href or re.search(r"[\\{}^|\"<>\s]", href):
        return None
    return href.replace("%", r"\%").replace("#", r"\#").replace("&", r"\&")


# ---------------------------------------------------------------------------
# Referencias y claves
# ---------------------------------------------------------------------------
def cite_key(n: int) -> str:
    return f"ref{n}"


@dataclass
class _Ctx:
    style: str = "ieee"
    refs: Dict[int, Dict[str, Any]] = field(default_factory=dict)   # n -> fuente
    asset_resolver: Optional[Callable[[str], Optional[str]]] = None
    figures: Dict[str, bytes] = field(default_factory=dict)
    label_keys: Dict[str, List[str]] = field(default_factory=dict)  # autor-ano -> claves
    unverified: set = field(default_factory=set)   # numeros de referencias NO verificadas (T27.2)
    language: str = "es"                           # idioma de los rotulos (#803)

    def __post_init__(self) -> None:
        if self.style in AUTHOR_YEAR_STYLES:
            for n, src in self.refs.items():
                label = _author_year_label(self.style, src)
                if label:
                    self.label_keys.setdefault(label, []).append(cite_key(n))


_SUPER_TO_ASCII = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")

# En la forma en que las emite el Formateador (citation_style._render_group).
_NUMERIC_CITE = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\](?!\()")
_VANCOUVER_CITE = re.compile(r"\((\d{1,3}(?:,\d{1,3})*)\)")
_SUPER_CITE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+(?:,[⁰¹²³⁴⁵⁶⁷⁸⁹]+)*")
_PAREN_CITE = re.compile(r"\(([^()]+)\)")


def _citation_regex(style: str) -> "re.Pattern":
    if style in AUTHOR_YEAR_STYLES:
        return _PAREN_CITE
    return {"vancouver": _VANCOUVER_CITE, "nature": _SUPER_CITE}.get(style, _NUMERIC_CITE)


def _citation_keys(match: "re.Match", ctx: _Ctx) -> Optional[List[str]]:
    """Claves de una cita del texto, o ``None`` si no casa con ninguna referencia impresa."""
    if ctx.style in AUTHOR_YEAR_STYLES:
        keys: List[str] = []
        for part in match.group(1).split(";"):
            found = ctx.label_keys.get(part.strip())
            if not found:
                return None
            keys.extend(found)
        return list(dict.fromkeys(keys))
    raw = match.group(0).translate(_SUPER_TO_ASCII) if ctx.style == "nature" else match.group(1)
    nums = [int(x) for x in re.findall(r"\d+", raw)]
    if nums and all(n in ctx.refs for n in nums):
        return [cite_key(n) for n in dict.fromkeys(nums)]
    return None


# ---------------------------------------------------------------------------
# Inline
# ---------------------------------------------------------------------------
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_BOLD2_RE = re.compile(r"__([^_]+)__")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
_CODE_RE = re.compile(r"`([^`]+)`")
_IMG_MIMES = {"image/png": "png", "image/jpeg": "jpg"}


def _figure(alt: str, ref: str, ctx: _Ctx) -> str:
    """Figura solo si el almacen del proyecto la resuelve; jamas se descarga nada."""
    if ctx.asset_resolver is None:
        return ""
    uri = ctx.asset_resolver((ref or "").strip())
    m = re.match(r"^data:(image/[a-z+.-]+);base64,(.+)$", uri or "", re.S)
    if not m or m.group(1) not in _IMG_MIMES:
        return ""
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except ValueError:
        return ""
    name = f"fig-{hashlib.sha1(raw).hexdigest()[:12]}.{_IMG_MIMES[m.group(1)]}"
    ctx.figures[name] = raw
    caption = f"\\caption{{{escape_latex(alt.strip())}}}" if alt.strip() else ""
    return (
        "\\begin{figure}[htbp]\\centering"
        f"\\includegraphics[width=0.8\\linewidth]{{figures/{name}}}{caption}\\end{{figure}}"
    )


def _next_cite(rx: "re.Pattern", text: str, pos: int, ctx: _Ctx) -> Optional["re.Match"]:
    """Primera cita a partir de ``pos`` que casa con una referencia; las demas son texto."""
    m = rx.search(text, pos)
    while m and _citation_keys(m, ctx) is None:
        m = rx.search(text, m.end())
    return m


def _inline(text: str, ctx: _Ctx, *, rich: bool = True) -> str:
    """Markdown en linea a LaTeX. ``rich=False`` (cabeceras) no emite citas, enlaces ni figuras."""
    patterns: List[Tuple[str, "re.Pattern"]] = [
        ("code", _CODE_RE), ("image", _IMAGE_RE), ("link", _LINK_RE), ("bold", _BOLD_RE),
        ("bold", _BOLD2_RE), ("italic", _ITALIC_RE),
    ]
    cite_re = _citation_regex(ctx.style) if rich and ctx.refs else None

    out: List[str] = []
    pos = 0
    while pos < len(text):
        best: Optional[Tuple[int, str, "re.Match"]] = None
        for kind, rx in patterns:
            m = rx.search(text, pos)
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), kind, m)
        if cite_re is not None:
            m = _next_cite(cite_re, text, pos, ctx)
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), "cite", m)
        if best is None:
            out.append(escape_latex(text[pos:], before=text[:pos]))
            break
        start, kind, m = best
        out.append(escape_latex(text[pos:start], before=text[:pos]))
        if kind == "code":
            code = r"\textquotedbl{}".join(escape_latex(part) for part in m.group(1).split('"'))
            out.append(f"\\texttt{{{code}}}")
        elif kind == "image":
            out.append(_figure(m.group(1), m.group(2), ctx) if rich else "")
        elif kind == "link":
            url = _safe_latex_url(m.group(2)) if rich else None
            label = _inline(m.group(1), ctx, rich=rich)
            out.append(f"\\href{{{url}}}{{{label}}}" if url else label)
        elif kind == "bold":
            out.append(f"\\textbf{{{_inline(m.group(1), ctx, rich=rich)}}}")
        elif kind == "italic":
            out.append(f"\\textit{{{_inline(m.group(1), ctx, rich=rich)}}}")
        else:  # cite
            found = _citation_keys(m, ctx) or []
            gone = {cite_key(n) for n in ctx.unverified}
            keep = ",".join(k for k in found if k not in gone)
            literal = escape_latex(m.group(0), before=text[:start])
            # Cita a una referencia fuera de la biblioteca verificada (T27.2): el texto se
            # conserva, no se inventa entrada y la marca queda visible en el PDF.
            cmd = "\\citeunv" if any(k in gone for k in found) else "\\citeas"
            out.append(f"{cmd}{{{keep}}}{{{literal}}}")
        pos = m.end()
    return "".join(out)


# ---------------------------------------------------------------------------
# Bloques
# ---------------------------------------------------------------------------
_SECTION_CMDS = {1: "section", 2: "section", 3: "subsection", 4: "subsubsection",
                 5: "paragraph", 6: "subparagraph"}
_TABLE_SEP_RE = re.compile(r"^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$")


def _split_row(line: str) -> List[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


def _table(header: List[str], aligns: List[str], rows: List[List[str]], ctx: _Ctx) -> str:
    """Tabla Markdown a ``tabular`` (booktabs) con las mismas celdas."""
    n = max([len(header), len(aligns)] + [len(r) for r in rows])

    def pad(r: List[str]) -> List[str]:
        return r + [""] * (n - len(r))

    spec = "".join(a if a in ("c", "r") else "l" for a in pad(aligns))

    def fmt(r: List[str]) -> str:
        return " & ".join(_inline(c, ctx) for c in pad(r)) + r" \\"

    return "\n".join([
        "\\begin{center}\\small",
        f"\\adjustbox{{max width=\\textwidth}}{{\\begin{{tabular}}{{{spec}}}",
        "\\toprule", fmt(header), "\\midrule", *(fmt(r) for r in rows), "\\bottomrule",
        "\\end{tabular}}", "\\end{center}",
    ])


_LIST_ITEM_RE = re.compile(r"^([-*+]|\d+[.)])\s+(.*)$")


def _render_list(items: List[Tuple[int, str, str]], ctx: "_Ctx") -> str:
    """Emite una lista markdown como UN entorno por nivel, con las sublistas anidadas.

    Cada item de mayor sangria que el anterior abre una sublista dentro de ese item; uno de menor
    sangria cierra los niveles que haga falta. Un cambio de tipo al mismo nivel abre otro entorno.
    """
    out: List[str] = []
    stack: List[Tuple[int, str]] = []  # (sangria, entorno) de los entornos abiertos

    def env_of(kind: str) -> str:
        return "itemize" if kind == "ul" else "enumerate"

    for indent, kind, text in items:
        while stack and indent < stack[-1][0]:
            out.append(f"\\end{{{stack.pop()[1]}}}")
        if stack and indent == stack[-1][0] and stack[-1][1] != env_of(kind):
            out.append(f"\\end{{{stack.pop()[1]}}}")
        if not stack or indent > stack[-1][0]:
            stack.append((indent, env_of(kind)))
            out.append(f"\\begin{{{env_of(kind)}}}")
        out.append(f"\\item {_inline(text, ctx)}")
    while stack:
        out.append(f"\\end{{{stack.pop()[1]}}}")
    return "\n".join(out)


def markdown_to_latex(
    md: str,
    *,
    style: str = "ieee",
    refs: Optional[Dict[int, Dict[str, Any]]] = None,
    asset_resolver: Optional[Callable[[str], Optional[str]]] = None,
    figures: Optional[Dict[str, bytes]] = None,
    strip_numbering: bool = True,
    _ctx: Optional[_Ctx] = None,
) -> str:
    """Convierte Markdown (el subconjunto de ``markdown_to_html`` mas tablas) a LaTeX.

    ``refs`` mapea el numero de la bibliografia a su fuente y activa la conversion de las citas
    ya presentes en el texto a ``\\citeas``. ``figures`` recoge ``nombre -> bytes`` de las
    imagenes incluidas. Con ``strip_numbering`` se quita la numeracion manual de las cabeceras
    («3. Metodo»), porque LaTeX numera las secciones (como hace el HTML de ACL).
    """
    if not md:
        return ""
    ctx = _ctx or _Ctx(style=(style or "ieee").lower(), refs=refs or {},
                       asset_resolver=asset_resolver,
                       figures=figures if figures is not None else {})
    lines = md.replace("\r\n", "\n").split("\n")
    parts: List[str] = []
    paragraph: List[str] = []
    # (sangria, tipo, texto) de cada item de la lista en curso; ver _render_list.
    items: List[Tuple[int, str, str]] = []

    def flush_paragraph() -> None:
        if paragraph:
            parts.append(_inline(" ".join(paragraph), ctx))
            paragraph.clear()

    def flush_list() -> None:
        if items:
            parts.append(_render_list(items, ctx))
            items.clear()

    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        i += 1
        if not stripped:
            flush_paragraph()
            # Una linea en blanco entre items no parte la lista: seguiria numerando desde 1.
            nxt = next((ln for ln in lines[i:] if ln.strip()), "")
            if not (items and _LIST_ITEM_RE.match(nxt.strip())):
                flush_list()
            continue

        if "|" in stripped and i < len(lines) and "-" in lines[i] \
                and _TABLE_SEP_RE.match(lines[i].strip()):
            flush_paragraph()
            flush_list()
            header = _split_row(stripped)
            aligns = []
            for c in _split_row(lines[i]):
                aligns.append("c" if c.startswith(":") and c.endswith(":") else
                              "r" if c.endswith(":") else "l")
            i += 1
            rows: List[List[str]] = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_split_row(lines[i]))
                i += 1
            parts.append(_table(header, aligns, rows, ctx))
            continue

        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush_paragraph()
            flush_list()
            level = len(heading.group(1))
            title = heading.group(2)
            if strip_numbering:
                title = _MANUAL_NUMBER_RE.sub("", title)
            parts.append(f"\\{_SECTION_CMDS[level]}{{{_inline(title, ctx, rich=False)}}}")
            continue

        li = _LIST_ITEM_RE.match(stripped)
        if li:
            flush_paragraph()
            indent = len(lines[i - 1].expandtabs(4)) - len(lines[i - 1].expandtabs(4).lstrip())
            items.append((indent, "ul" if li.group(1) in "-*+" else "ol", li.group(2)))
            continue

        flush_list()
        paragraph.append(stripped)

    flush_paragraph()
    flush_list()
    return "\n\n".join(p for p in parts if p.strip())


# ---------------------------------------------------------------------------
# BibTeX
# ---------------------------------------------------------------------------
def _bib_url(value: str) -> Optional[str]:
    v = value.strip()
    if not v or re.search(r"[\\{}\s]", v):
        return None
    return v.replace("%", r"\%").replace("#", r"\#")


def references_to_bibtex(unique_sources: List[Dict[str, Any]],
                         numbers: Optional[List[int]] = None) -> str:
    """Una entrada ``@article``/``@misc`` por fuente de la bibliografia determinista.

    ``unique_sources`` es la lista que imprime el Formateador (ya sin incompletas ni
    duplicadas); la clave es ``ref<n>`` con ``n`` su posicion, igual que el numero de la lista.
    ``numbers`` fija ese ``n`` cuando se omiten referencias (T27.2): la clave no cambia.
    """
    entries: List[str] = []
    nums = numbers if numbers is not None else range(1, len(unique_sources) + 1)
    for n, s in zip(nums, unique_sources):
        title = _val(s, "title") or "Documento sin título"
        journal = _val(s, "journal")
        authors = _val(s, "authors")
        year_raw = _val(s, "year")
        ym = re.search(r"(?<!\d)(\d{4})(?!\d)", year_raw)
        year = ym.group(1) if ym else year_raw
        doi = _bib_url(_val(s, "doi"))
        url_raw = _val(s, "url")
        url = _bib_url(url_raw) if url_raw.lower().startswith(("http://", "https://")) else None

        fields: List[Tuple[str, str]] = []
        if authors:
            names = " and ".join(map(bibtex_name, split_authors(authors)))
            fields.append(("author", "{" + _escape_bib(names) + "}"))
        fields.append(("title", "{{" + _escape_bib(title) + "}}"))
        if journal:
            fields.append(("journal", "{" + _escape_bib(journal) + "}"))
        if year:
            fields.append(("year", "{" + _escape_bib(year) + "}"))
        if doi:
            fields.append(("doi", "{" + doi + "}"))
        if url:
            fields.append(("url", "{" + url + "}"))
        kind = "article" if journal else "misc"
        body = ",\n".join(f"  {k} = {v}" for k, v in fields)
        entries.append(f"@{kind}{{{cite_key(n)},\n{body}\n}}")
    return "\n\n".join(entries) + ("\n" if entries else "")


# ---------------------------------------------------------------------------
# Documento
# ---------------------------------------------------------------------------
_PREAMBLE_HEAD = r"""\documentclass[11pt,a4paper]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage{lmodern}
\usepackage[a4paper,margin=2.5cm]{geometry}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage{adjustbox}
\usepackage[__NATBIB__]{natbib}
\usepackage[hidelinks]{hyperref}
"""

# Lo que toda plantilla recibe de la plataforma tras su preambulo: caracteres Unicode que el cuerpo
# puede emitir y las macros de cita que el renderizador usa. Una plantilla del catalogo (T27.4)
# aporta lo anterior; esto no es suyo y no puede omitirlo ni cambiarlo.
_PREAMBLE_TAIL = r"""\usepackage[__BABEL__,shorthands=off]{babel}
\DeclareUnicodeCharacter{2074}{\textsuperscript{4}}
\DeclareUnicodeCharacter{2075}{\textsuperscript{5}}
\DeclareUnicodeCharacter{2076}{\textsuperscript{6}}
\DeclareUnicodeCharacter{2077}{\textsuperscript{7}}
\DeclareUnicodeCharacter{2078}{\textsuperscript{8}}
\DeclareUnicodeCharacter{2079}{\textsuperscript{9}}
% Imprime la cita tal y como la dejo el Formateador y registra su clave en el .bib.
\newcommand{\citeas}[2]{#2\nocite{#1}}
% Cita a una referencia fuera de la biblioteca verificada: el texto se conserva con una marca visible.
\newcommand{\citeunv}[2]{#2\ifx\relax#1\relax\else\nocite{#1}\fi\textsuperscript{\textbf{[__UNVERIFIED__]}}}
"""
_PREAMBLE = _PREAMBLE_HEAD + _PREAMBLE_TAIL

# Idioma del documento (T767). Sin ``babel`` LaTeX imprime en ingles los textos que pone solo
# («Abstract», «Contents», «References»). El idioma lo da el articulo/proyecto (en la API, el
# ``output_language`` del perfil del Redactor del proyecto: es el idioma en que se escribio el texto);
# si no hay ninguno se usa ``DEFAULT_LANGUAGE``, el mismo que el perfil del Redactor usa por defecto.
# ``shorthands=off`` (#773): solo queremos los rotulos. Con las abreviaturas activas, babel
# reinterpreta el texto del articulo (en español, ``"c`` salia como ``ç``).
DEFAULT_LANGUAGE = "es"
_BABEL = {"es": "spanish", "en": "english", "pt": "portuguese", "fr": "french", "de": "ngerman",
          "it": "italian", "ca": "catalan"}


def normalize_language(language: Optional[str]) -> str:
    """Codigo ISO 639-1 del idioma soportado (``es-MX`` -> ``es``); cualquier otro -> el por defecto."""
    code = re.split(r"[-_]", (language or "").strip().lower(), maxsplit=1)[0]
    return code if code in _BABEL else DEFAULT_LANGUAGE


# Rotulos que pone la plataforma, no el modelo (#803). Siguen el idioma del articulo, nunca el
# estilo de cita: en español si es ``es``; en ingles para cualquier otro.
_LABELS = {
    "es": {"references": "Referencias", "unverified_references": "Referencias sin verificar",
           "unverified": "sin verificar", "draft": "BORRADOR",
           "unverified_note": "Las siguientes fuentes no se pudieron verificar y no figuran en la "
                              "bibliografía verificada."},
    "en": {"references": "References", "unverified_references": "Unverified references",
           "unverified": "unverified", "draft": "DRAFT",
           "unverified_note": "The following sources could not be verified and are not part of the "
                              "verified bibliography."},
}


def labels(language: Optional[str]) -> Dict[str, str]:
    return _LABELS["es" if normalize_language(language) == "es" else "en"]


# Marca de borrador (SPEC-039 / AC4). Texto fijo: nada del articulo entra aqui, asi que no hay
# nada que escapar. En el .bib todo lo que queda fuera de una entrada es comentario para BibTeX.
DRAFT_TEX_HEADER = "% BORRADOR - este articulo no esta aprobado o su compuerta de publicacion tiene bloqueantes.\n"
OMITTED_BIB_HEADER = "% Referencias omitidas por no estar verificadas (SPEC-032): {keys}\n\n"
_UNVERIFIED_FLAG = "__unverified__"
DRAFT_BIB_HEADER = "% BORRADOR - bibliografia de un articulo no aprobado; no es la version final.\n\n"
_DRAFT_WATERMARK = (
    "\\usepackage{draftwatermark}\n"
    "\\SetWatermarkText{__DRAFT__}\n"
    "\\SetWatermarkLightness{0.85}\n"
)


_ABSTRACT_HEAD = re.compile(
    r"^(#{1,6})[ \t]*(?:\d+[.)][ \t]*)?(?:resumen|abstract|resumo)"
    # «Resumen (Abstract)»: el Redactor suele poner las dos palabras (#830).
    r"(?:[ \t]*[(/][ \t]*(?:resumen|abstract|resumo)[ \t]*\)?)?[ \t]*:?[ \t]*$", re.IGNORECASE)
_ANY_HEAD = re.compile(r"^(#{1,6})[ \t]+\S")


def _norm_title(text: str) -> str:
    # Sin tildes, mayusculas ni puntuacion (T747): "Programacion" y "PROGRAMACIÓN" son el mismo titulo.
    plain = "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c))
    return re.sub(r"\W+", " ", plain.casefold()).strip()


def split_front_matter(body: str, title: str) -> Tuple[str, str]:
    """Quita del cuerpo lo que el .tex ya pone en los comandos title y abstract (T742).

    El texto formateado abre con ``# <titulo>`` y una seccion ``## Resumen``; como seccion el
    titulo salia dos veces y el resumen no era un entorno ``abstract``. Devuelve
    ``(cuerpo_sin_eso, resumen_extraido)``. Solo se quita un H1 inicial que coincida con el titulo y
    la primera seccion llamada Resumen/Abstract/Resumo; el resto del texto no se toca.
    """
    lines = (body or "").replace("\r\n", "\n").split("\n")
    first = next((i for i, ln in enumerate(lines) if ln.strip()), None)
    if first is not None and _norm_title(title):
        m = re.match(r"^#[ \t]+(.*?)[ \t]*#*[ \t]*$", lines[first].strip())
        if m and _norm_title(_MANUAL_NUMBER_RE.sub("", m.group(1))) == _norm_title(title):
            del lines[first]
    abstract = ""
    for i, ln in enumerate(lines):
        m = _ABSTRACT_HEAD.match(ln.strip())
        if not m:
            continue
        level, end = len(m.group(1)), len(lines)
        for j in range(i + 1, len(lines)):
            h = _ANY_HEAD.match(lines[j].strip())
            if h and len(h.group(1)) <= level:
                end = j
                break
        abstract = "\n".join(lines[i + 1:end]).strip()
        del lines[i:end]
        break
    return "\n".join(lines).strip(), abstract


# Estilos numericos (#782): el texto cita con el numero ``n`` del Formateador, pero ``unsrtnat``
# numera por orden de aparicion y no deja hueco por las referencias omitidas. ``natbib`` suma uno a
# ``NAT@ctr`` en cada entrada, asi que antes de cada una se deja el contador en ``n - 1``. Se anade al
# preambulo despues del de la plantilla, asi que vale tambien para las del catalogo.
_PIN_NUMBERS = r"""\makeatletter
__NUMBERS__
\let\platform@lbibitem\@lbibitem
\def\@lbibitem[#1]#2{\@ifundefined{platform@num@#2}{}{\global\c@NAT@ctr=\numexpr\@nameuse{platform@num@#2}-1\relax}\platform@lbibitem[{#1}]{#2}}
\makeatother"""


def _pin_reference_numbers(numbers: List[int]) -> str:
    """LaTeX que hace que la entrada ``ref<n>`` de la bibliografia lleve el numero ``n``."""
    defs = "\n".join(rf"\@namedef{{platform@num@{cite_key(n)}}}{{{n}}}" for n in numbers)
    return _PIN_NUMBERS.replace("__NUMBERS__", defs) + "\n"


# Estilo elegido en «Vista previa» (SPEC-022). Cada valor se **busca** en una tabla cerrada: nada de
# lo que llega se interpola en el .tex. Sin eleccion, el documento sale igual que siempre.
_THEME_FONT_TEX = {
    "times": "\\usepackage{mathptmx}",
    "palatino": "\\usepackage{mathpazo}",
    "georgia": "\\usepackage{charter}",
    "helvetica": "\\usepackage{helvet}\n\\renewcommand{\\familydefault}{\\sfdefault}",
    "arial": "\\usepackage{helvet}\n\\renewcommand{\\familydefault}{\\sfdefault}",
    "verdana": "\\usepackage{helvet}\n\\renewcommand{\\familydefault}{\\sfdefault}",
}
_THEME_ACCENT_HEX = {
    "blue": "0176D3", "violet": "6B4FE3", "green": "2E844A",
    "amber": "C47D04", "red": "BA0517", "teal": "06A59A",
}                                                       # "ink" es el negro de siempre
_ACCENT_TEX = r"""\usepackage{xcolor}
\definecolor{accent}{HTML}{__HEX__}
\makeatletter
\renewcommand\section{\@startsection{section}{1}{\z@}{-3.5ex plus -1ex minus -.2ex}{2.3ex plus .2ex}{\normalfont\Large\bfseries\color{accent}}}
\renewcommand\subsection{\@startsection{subsection}{2}{\z@}{-3.25ex plus -1ex minus -.2ex}{1.5ex plus .2ex}{\normalfont\large\bfseries\color{accent}}}
\makeatother
"""


def _apply_theme(preamble: str, theme: Optional[Dict[str, Any]]) -> str:
    """Columnas, tipografia y color de acento sobre el preambulo de ``generic``."""
    theme = theme or {}
    if theme.get("columns") == 2:
        preamble = (preamble.replace("[11pt,a4paper]{article}", "[10pt,a4paper,twocolumn]{article}")
                    .replace("[a4paper,margin=2.5cm]{geometry}", "[a4paper,margin=1.8cm]{geometry}"))
    font = _THEME_FONT_TEX.get(str(theme.get("font")))
    if font:
        preamble += font + "\n"
    accent = _THEME_ACCENT_HEX.get(str(theme.get("accent_color")))
    if accent:
        preamble += _ACCENT_TEX.replace("__HEX__", accent)
    return preamble


@dataclass
class LatexExport:
    tex: str
    bib: str
    bib_name: str = BIB_NAME
    figures: Dict[str, bytes] = field(default_factory=dict)   # nombre -> bytes (figures/<nombre>)
    # Ficheros .sty/.cls de la plantilla elegida (T27.4): nombre -> bytes, en la raiz del paquete.
    # Vacio para `generic`, asi que su zip no cambia.
    template_files: Dict[str, bytes] = field(default_factory=dict)
    # Fuente unica de las referencias exportadas (T27.2): (n, fuente) de la biblioteca verificada,
    # de la que salen el .bib y el CSL JSON. `omitted` son los n que quedaron fuera por no estar
    # verificados (el .tex los cita con `\citeunv`, nunca con una entrada inventada).
    references: List[Tuple[int, Dict[str, Any]]] = field(default_factory=list)
    omitted: List[int] = field(default_factory=list)
    draft: bool = False
    # Todas las referencias impresas (n -> fuente), verificadas o no: el exportador .docx (T27.3)
    # resuelve las citas del texto con ellas, igual que el .tex, sin repetir la preparacion.
    all_refs: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    # Idioma del articulo: el .docx pone sus rotulos en el mismo (#803).
    language: str = DEFAULT_LANGUAGE


def _unverified_section(omitted: List[int], refs: Dict[int, Dict[str, Any]], language: str,
                        has_verified: bool) -> str:
    """Seccion visible con las referencias que no entraron en el .bib (T754).

    Cada una va marcada «sin verificar»; nunca se imprime como verificada. Texto plano escapado.
    """
    text_of = labels(language)
    heading = text_of["unverified_references" if has_verified else "references"]
    note, mark = text_of["unverified_note"], text_of["unverified"]
    items = []
    for n in omitted:
        src = refs[n]
        parts = [_val(src, "authors"), _val(src, "year"), _val(src, "title"), _val(src, "journal")]
        text = ". ".join(escape_latex(x.rstrip(".")) for x in parts if x) or escape_latex("Documento sin título")
        items.append(rf"\item[{{[{n}]}}] {text}. \textbf{{[{mark}]}}")
    return (rf"\section*{{{heading}}}" + "\n" + escape_latex(note) + "\n"
            + r"\begin{description}" + "\n" + "\n".join(items) + "\n" + r"\end{description}")


def _author_block(authors: List[Dict[str, Any]]) -> str:
    cells = []
    for a in authors or []:
        name = (a.get("name") or "").strip()
        if not name:
            continue
        lines = [escape_latex(name)]
        for raw in ((a.get("affiliation") or ""), (a.get("email") or "")):
            lines += [f"{{\\small {escape_latex(x.strip())}}}" for x in raw.splitlines() if x.strip()]
        cells.append(" \\\\ ".join(lines))
    return " \\and ".join(cells)


def build_latex_export(
    *,
    draft: bool = False,
    title: str,
    authors: List[Dict[str, Any]],
    abstract: str,
    body_markdown: str,
    scientific_format: str,
    sources: Optional[List[Dict[str, Any]]] = None,
    asset_resolver: Optional[Callable[[str], Optional[str]]] = None,
    date: str = "",
    template: Any = DEFAULT_TEMPLATE,
    unverified_indexes: Optional[Collection[int]] = None,
    language: Optional[str] = None,
    theme: Optional[Dict[str, Any]] = None,
) -> LatexExport:
    """Ensambla el ``.tex`` (plantilla ``generic`` o del catalogo del proyecto) y el ``.bib`` de un articulo, sin LLM.

    ``body_markdown`` es el texto formateado: cuerpo con las citas ya convertidas y la lista de
    referencias impresa. ``sources`` son las fuentes del articulo; se filtran con la misma regla
    que el Formateador, de modo que el ``.bib`` tiene una entrada por cada referencia impresa.

    ``unverified_indexes`` (SPEC-039 / T27.2) son las posiciones, entre las fuentes citables y en el
    orden del informe de la compuerta, que **no** quedaron resueltas por ``reference_existence``.
    ``None`` es solo renderizado (sin filtro, para llamadores sin compuerta); el router lo pasa
    siempre. Una fuente no verificada, o que comparte URL con una no verificada, no entra en el
    ``.bib`` ni en el CSL JSON, pero conserva su numero: las claves ``ref<n>`` no se mueven.

    ``language`` (T767) elige el paquete ``babel`` (``es`` -> ``spanish``); ``None`` o un idioma no
    soportado -> ``DEFAULT_LANGUAGE`` (``es``).

    ``draft=True`` (SPEC-039 / AC4) produce un **borrador**: marca de agua «BORRADOR» en cada
    pagina del ``.tex`` (paquete ``draftwatermark``, de ``texlive-latex-extra``, que el Dockerfile ya
    instala; el PDF la hereda), comentario ``% BORRADOR`` al inicio del ``.bib`` y bibliografia
    ``references-borrador`` para que el nombre del fichero lo diga y aun asi compile tal cual.
    """
    # `template`: `"generic"` (incorporada) o una `TemplateEntry` ya validada al cargar el proyecto
    # (T27.4). Un id suelto que no sea `generic` se rechaza: este modulo no lee ficheros de plantilla.
    entry = template if isinstance(template, TemplateEntry) else None
    if entry is None and template not in TEMPLATES:
        raise ValueError(f"Plantilla LaTeX desconocida: {template!r}")
    if entry is not None and not entry.selectable:
        raise ValueError(f"La plantilla {entry.id!r} no incluye contenido (solo enlaza a la oficial)")
    from app.modules.agents.adapters.formateador import _build_references
    from app.platform.manuscript import split_references_section

    style = (scientific_format or "apa").lower()
    lang = normalize_language(language)
    srcs: List[Dict[str, Any]] = []
    bad_urls = set()
    citable = 0
    for s in sources or []:
        if is_citable(s):
            citable += 1
            if unverified_indexes is not None and citable in set(unverified_indexes):
                s = {**s, _UNVERIFIED_FLAG: True}
                if s.get("url"):
                    bad_urls.add(s["url"])
        srcs.append(s)
    unique, _by_doc, _issues = _build_references({"sources": srcs}, lambda *a, **k: None)
    refs = {n: s for n, s in enumerate(unique, start=1)}
    omitted = [n for n, s in refs.items() if s.get(_UNVERIFIED_FLAG) or (s.get("url") and s["url"] in bad_urls)]
    verified = [(n, {k: v for k, v in s.items() if k != _UNVERIFIED_FLAG})
                for n, s in refs.items() if n not in omitted]
    ctx = _Ctx(style=style, refs=refs, asset_resolver=asset_resolver, unverified=set(omitted))

    # La lista impresa se sustituye por \bibliography; lo que haya tras ella (apendice) se conserva.
    if refs:
        before, after = split_references_section(body_markdown or "")
    else:
        before, after = (body_markdown or ""), ""
    before, body_abstract = split_front_matter(before, title)
    body = markdown_to_latex(before, _ctx=ctx)
    tail = markdown_to_latex(after, _ctx=ctx) if after else ""

    bib = references_to_bibtex([s for _n, s in verified], [n for n, _s in verified])
    bib_name = BIB_NAME + (DRAFT_SUFFIX if draft else "")
    if omitted:
        bib = OMITTED_BIB_HEADER.format(keys=" ".join(cite_key(n) for n in omitted)) + bib
    if draft:
        bib = DRAFT_BIB_HEADER + bib
    biblio = ""
    # En estilos numericos, orden y numero de la bibliografia los manda el Formateador (#782).
    pin_numbers, cite_in_order = "", []
    if verified:
        heading = labels(lang)["references"]
        keys = ",".join(cite_key(n) for n, _s in verified)
        bst = "plainnat" if style in AUTHOR_YEAR_STYLES else "unsrtnat"
        biblio = (
            f"\\renewcommand{{\\refname}}{{{heading}}}\n\\nocite{{{keys}}}\n"
            f"\\bibliographystyle{{{bst}}}\n\\bibliography{{{bib_name}}}"
        )
        if style not in AUTHOR_YEAR_STYLES:
            # El \\nocite inicial lista las entradas en orden de numero y no de aparicion.
            cite_in_order = [f"\\nocite{{{keys}}}"]
            pin_numbers = _pin_reference_numbers([n for n, _s in verified])

    natbib_opt = "authoryear" if style in AUTHOR_YEAR_STYLES else "numbers"
    # El estilo elegido solo toca `generic`: una plantilla del catalogo trae su propio aspecto.
    builtin = entry is None or entry.builtin
    preamble = _apply_theme(_PREAMBLE, theme) if builtin else entry.preamble + _PREAMBLE_TAIL
    head = (preamble.replace("__NATBIB__", natbib_opt).replace("__BABEL__", _BABEL[lang])
            .replace("__UNVERIFIED__", labels(lang)["unverified"]) + pin_numbers)
    if draft:
        head = DRAFT_TEX_HEADER + head + _DRAFT_WATERMARK.replace("__DRAFT__", labels(lang)["draft"])
    head += f"\\title{{{escape_latex((title or 'Untitled').strip())}}}\n"
    head += f"\\author{{{_author_block(authors)}}}\n"
    head += f"\\date{{{escape_latex((date or '').strip())}}}\n"

    doc: List[str] = ["\\begin{document}", *cite_in_order, "\\maketitle"]
    if (abstract or "").strip():
        doc.append(f"\\begin{{abstract}}\n{_inline(abstract.strip(), ctx)}\n\\end{{abstract}}")
    elif body_abstract:
        doc.append(f"\\begin{{abstract}}\n{markdown_to_latex(body_abstract, _ctx=ctx)}\n\\end{{abstract}}")
    doc.append("\\tableofcontents\n\\newpage")
    unverified_section = _unverified_section(omitted, refs, lang, bool(verified)) if omitted else ""
    for chunk in (body, biblio, unverified_section, tail):
        if chunk.strip():
            doc.append(chunk)
    if omitted:
        doc.append("% Referencias fuera de la biblioteca verificada (sin entrada en el .bib): "
                   + " ".join(cite_key(n) for n in omitted))
    doc.append("\\end{document}")

    return LatexExport(tex=head + "\n".join(doc) + "\n", bib=bib, bib_name=bib_name,
                       figures=dict(ctx.figures),
                       template_files=dict(entry.files) if entry is not None and not entry.builtin else {},
                       references=verified, omitted=omitted, draft=draft, language=lang,
                       all_refs={n: {k: v for k, v in s.items() if k != _UNVERIFIED_FLAG}
                                 for n, s in refs.items()})
