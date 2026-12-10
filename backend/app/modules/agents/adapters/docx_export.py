"""Exportador `.docx` del manuscrito (SPEC-039 / AC2, AC3, AC4, AC5; T27.3).

Genera el OOXML (WordprocessingML) **a mano** con ``zipfile``: sin ``python-docx`` ni otra
dependencia nueva (SPEC-020: la cadena de suministro no crece por un exportador). Eso ademas hace
el resultado determinista byte a byte, cosa que ``python-docx`` no garantiza (escribe fechas y
ordena partes segun su version).

No repite el trabajo del exportador LaTeX: parte del mismo ``LatexExport`` (``all_refs``,
``omitted``), asi que las citas del texto se resuelven con el mismo ``_Ctx`` y la regla de
referencias verificadas es una sola (T27.2): una cita a una referencia no verificada conserva su
texto y lleva la marca «[sin verificar]»; no se inventa entrada.

Contenido del paquete, en orden fijo::

    [Content_Types].xml, _rels/.rels, word/document.xml, word/styles.xml,
    word/_rels/document.xml.rels, word/header1.xml (solo borrador),
    docProps/core.xml, docProps/app.xml, docProps/custom.xml (version sha256 y modo)

Plantillas (T27.4): el catalogo de ``output.templates`` es de TeX (``.tex``/``.pdf``/``.zip``) y **no
aplica** al .docx: este exportador usa siempre sus estilos basicos propios. ``template`` solo se anota en
``docProps/custom.xml`` (``ExportTemplate``) como la identidad del proyecto, no como estilo aplicado.

Estructura (AC2): titulo (estilo Title), autores, resumen, y el cuerpo con las cabeceras del
Markdown como estilos Heading 1..6 de Word (la estructura IMRaD es la que trae el manuscrito).
La lista de referencias es la que imprimio el Formateador en el estilo de cita elegido.

Determinismo (AC3): fechas fijas (1980-01-01) en el zip y en ``docProps``, permisos y sistema
creador fijos, DEFLATE nivel 9, sin identificadores aleatorios, orden de partes fijo. El hash de
version es el de ``latex_package.version_hash`` (una sola identidad de version para el .zip y el
.docx) y viaja en ``docProps/custom.xml``.

Seguridad (AC5): todo texto del articulo entra por :func:`xml_text`, que **descarta** los
caracteres que XML 1.0 no admite (NUL, controles, sustitutos sueltos, U+FFFE/U+FFFF) y escapa
``& < > " '``. Nunca se interpola texto del articulo en un nombre de etiqueta, atributo ni ruta:
las rutas de las partes son constantes.

Limites de fidelidad (documentados, no silenciosos):

* **Figuras: quedan fuera.** Cada imagen se sustituye por un parrafo ``[Figura: <texto alternativo>]``.
  Incrustarlas exige leer sus dimensiones y gestionar relaciones y tipos por imagen; el ``.zip``
  (T27.1) si las lleva. ``X-Docx-Figures-Omitted`` lo dice en la descarga.
* Listas: se emiten como parrafos con vineta/numero en texto, sin ``numbering.xml``.
* Enlaces: se imprime el texto y la URL entre parentesis (si el esquema es permitido); no son
  hipervinculos activos.
* Tablas: bordes simples, primera fila en negrita; sin anchos de columna ni celdas combinadas.
* Sin tabla de contenido, numeracion de secciones, pies de pagina ni plantilla por revista (AC6).
* Ecuaciones: el texto LaTeX se conserva como texto; no hay OMML.
"""
from __future__ import annotations

import io
import re
import zipfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.modules.agents.adapters.paper_latex import (
    LatexExport, _CODE_RE, _BOLD_RE, _BOLD2_RE, _ITALIC_RE, _IMAGE_RE, _LINK_RE, _TABLE_SEP_RE,
    _Ctx, _citation_regex, _next_cite, _split_row, _citation_keys, cite_key, labels,
)
from app.modules.agents.adapters.paper_layout import _MANUAL_NUMBER_RE, _safe_href
from app.platform.manuscript import split_references_section

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_FIXED_DATE = (1980, 1, 1, 0, 0, 0)
_FIXED_ISO = "1980-01-01T00:00:00Z"
_FILE_MODE = (0o100644) << 16
# Rotulos propios del .docx; los comunes con el .tex salen de ``paper_latex.labels`` (#803).
_DOCX_LABELS = {
    "es": {"lang": "es-ES", "abstract": "Resumen", "figure": "Figura",
           "outside": "Referencias fuera de la biblioteca verificada: ",
           "draft_note": "BORRADOR - este articulo no esta aprobado o su compuerta de publicacion "
                         "tiene bloqueantes. No es la version final."},
    "en": {"lang": "en-US", "abstract": "Abstract", "figure": "Figure",
           "outside": "References outside the verified library: ",
           "draft_note": "DRAFT - this article is not approved or its publication gate has "
                         "blockers. This is not the final version."},
}


def _docx_labels(language: str) -> Dict[str, str]:
    return {**labels(language), **_DOCX_LABELS["es" if language == "es" else "en"]}

_NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'

# Lo que XML 1.0 admite como caracter (produccion Char). Todo lo demas se descarta.
_XML_INVALID_RE = re.compile("[^\u0009\u000a\u000d -퟿-�\U00010000-\U0010ffff]")
_WS_RE = re.compile(r"[\t\n\r]")
_ESC = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;"}


def xml_text(text: Any) -> str:
    """Texto seguro para un nodo o atributo XML: sin caracteres ilegales y con ``&<>"'`` escapados."""
    s = _XML_INVALID_RE.sub("", "" if text is None else str(text))
    s = _WS_RE.sub(" ", s)
    return "".join(_ESC.get(ch, ch) for ch in s)


# --------------------------------------------------------------------------- #
# Runs y parrafos
# --------------------------------------------------------------------------- #
def _run(text: str, fmt: frozenset = frozenset(), *, br_before: bool = False) -> str:
    if not text and not br_before:
        return ""
    props = ""
    if "code" in fmt:
        props += '<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New" w:cs="Courier New"/>'
    if "b" in fmt:
        props += "<w:b/>"
    if "i" in fmt:
        props += "<w:i/>"
    if "sup" in fmt:
        props += '<w:vertAlign w:val="superscript"/>'
    rpr = f"<w:rPr>{props}</w:rPr>" if props else ""
    br = "<w:br/>" if br_before else ""
    t = f'<w:t xml:space="preserve">{xml_text(text)}</w:t>' if text else ""
    return f"<w:r>{rpr}{br}{t}</w:r>"


def _para(runs: str, style: Optional[str] = None, extra_ppr: str = "") -> str:
    ppr = ""
    if style:
        ppr += f'<w:pStyle w:val="{style}"/>'
    ppr += extra_ppr
    return f"<w:p>{'<w:pPr>' + ppr + '</w:pPr>' if ppr else ''}{runs}</w:p>"


def _inline(text: str, ctx: _Ctx, *, rich: bool = True, fmt: frozenset = frozenset()) -> str:
    """Markdown en linea a runs. Misma gramatica y misma resolucion de citas que ``paper_latex._inline``."""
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
            out.append(_run(text[pos:], fmt))
            break
        start, kind, m = best
        out.append(_run(text[pos:start], fmt))
        if kind == "code":
            out.append(_run(m.group(1), fmt | {"code"}))
        elif kind == "image":
            alt = (m.group(1) or "").strip()
            # Figuras fuera del .docx (ver docstring del modulo): marcador visible, nunca ruta.
            figure = _docx_labels(ctx.language)["figure"]
            out.append(_run(f"[{figure}: {alt}]" if alt else f"[{figure}]", fmt | {"i"}))
        elif kind == "link":
            label = _inline(m.group(1), ctx, rich=rich, fmt=fmt)
            href = _safe_href(m.group(2)) if rich else None
            out.append(label)
            if href and href.lower().startswith(("http://", "https://", "mailto:")):
                out.append(_run(f" ({href})", fmt))
        elif kind == "bold":
            out.append(_inline(m.group(1), ctx, rich=rich, fmt=fmt | {"b"}))
        elif kind == "italic":
            out.append(_inline(m.group(1), ctx, rich=rich, fmt=fmt | {"i"}))
        else:  # cite: el texto tal cual lo dejo el Formateador
            found = _citation_keys(m, ctx) or []
            gone = {cite_key(n) for n in ctx.unverified}
            out.append(_run(m.group(0), fmt))
            if any(k in gone for k in found):
                out.append(_run(_unverified_mark(ctx), fmt | {"b", "sup"}))
        pos = m.end()
    return "".join(out)


def _unverified_mark(ctx: _Ctx) -> str:
    return f"[{labels(ctx.language)['unverified']}]"


# --------------------------------------------------------------------------- #
# Bloques
# --------------------------------------------------------------------------- #
def _table(header: List[str], rows: List[List[str]], ctx: _Ctx) -> str:
    n = max([len(header)] + [len(r) for r in rows]) or 1

    def row(cells: List[str], bold: bool) -> str:
        cells = cells + [""] * (n - len(cells))
        tcs = "".join(
            "<w:tc><w:tcPr/>"
            + _para(_inline(c, ctx, fmt=frozenset({"b"}) if bold else frozenset()))
            + "</w:tc>"
            for c in cells)
        return f"<w:tr>{tcs}</w:tr>"

    borders = "".join(f'<w:{e} w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
                      for e in ("top", "left", "bottom", "right", "insideH", "insideV"))
    grid = "".join('<w:gridCol w:w="2000"/>' for _ in range(n))
    return (f'<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>{borders}</w:tblBorders>'
            f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid>'
            + row(header, True) + "".join(row(r, False) for r in rows) + "</w:tbl>"
            + _para(""))   # un parrafo tras la tabla: Word exige uno antes de otra tabla o del fin


def _blocks(md: str, ctx: _Ctx) -> List[str]:
    """Markdown (el subconjunto del exportador LaTeX) a parrafos/tablas WordprocessingML."""
    if not md:
        return []
    lines = md.replace("\r\n", "\n").split("\n")
    out: List[str] = []
    para: List[Tuple[str, bool]] = []   # (texto, termina en salto duro: dos espacios)
    items: List[str] = []
    list_type: Optional[str] = None

    def flush_paragraph() -> None:
        if not para:
            return
        runs = []
        for idx, (txt, _hard) in enumerate(para):
            prev_hard = idx > 0 and para[idx - 1][1]
            piece = _inline(txt, ctx)
            if idx > 0:
                piece = (_run("", br_before=True) if prev_hard else _run(" ")) + piece
            runs.append(piece)
        out.append(_para("".join(runs)))
        para.clear()

    def flush_list() -> None:
        nonlocal list_type
        for k, it in enumerate(items, start=1):
            mark = "• " if list_type == "ul" else f"{k}. "
            out.append(_para(_run(mark) + _inline(it, ctx), "ListParagraph"))
        items.clear()
        list_type = None

    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        i += 1
        if not stripped:
            flush_paragraph()
            flush_list()
            continue
        if "|" in stripped and i < len(lines) and "-" in lines[i] and _TABLE_SEP_RE.match(lines[i].strip()):
            flush_paragraph()
            flush_list()
            header = _split_row(stripped)
            i += 1
            rows: List[List[str]] = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_split_row(lines[i]))
                i += 1
            out.append(_table(header, rows, ctx))
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush_paragraph()
            flush_list()
            title = _MANUAL_NUMBER_RE.sub("", heading.group(2))
            # Igual que el .tex: `#` y `##` son secciones (Heading 1); `###` es su subseccion.
            level = max(1, len(heading.group(1)) - 1)
            out.append(_para(_inline(title, ctx, rich=False), f"Heading{level}"))
            continue
        ul = re.match(r"^[-*+]\s+(.*)$", stripped)
        ol = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if ul or ol:
            flush_paragraph()
            new_type = "ul" if ul else "ol"
            if list_type and list_type != new_type:
                flush_list()
            list_type = new_type
            items.append((ul or ol).group(1))
            continue
        flush_list()
        para.append((stripped, raw.endswith("  ")))
    flush_paragraph()
    flush_list()
    return out


def _split_body(body: str, has_refs: bool) -> Tuple[str, str, str]:
    """``(antes, lista de referencias impresa, despues)``; la lista incluye su cabecera."""
    body = body or ""
    if not has_refs:
        return body, "", ""
    before, after = split_references_section(body)
    end = len(body.rstrip()) - len(after)
    return before, body[len(before):end].strip(), after


def _reference_list(section: str, ctx: _Ctx, omitted: Sequence[int]) -> List[str]:
    """La lista impresa por el Formateador (estilo de cita ya aplicado), una entrada por parrafo."""
    if not section.strip():
        return []
    lines = [ln.strip() for ln in section.replace("\r\n", "\n").split("\n") if ln.strip()]
    heading = re.match(r"^#{1,6}\s+(.*)$", lines[0])
    out = [_para(_inline(heading.group(1) if heading else lines[0], ctx, rich=False), "Heading1")]
    entries = lines[1:]
    # Entrada i = referencia i+1 solo si la lista tiene una entrada por referencia impresa.
    aligned = len(entries) == len(ctx.refs)
    gone = set(omitted)
    for idx, entry in enumerate(entries, start=1):
        runs = _inline(entry, ctx, rich=False)
        if aligned and idx in gone:
            runs += _run(" " + _unverified_mark(ctx), frozenset({"b"}))
        out.append(_para(runs, "Reference"))
    if omitted and not aligned:
        out.append(_para(_run(_docx_labels(ctx.language)["outside"]
                              + ", ".join(cite_key(n) for n in omitted) + ".", frozenset({"i"})), "Reference"))
    return out


# --------------------------------------------------------------------------- #
# Partes fijas del paquete
# --------------------------------------------------------------------------- #
_CONTENT_TYPES = (
    _XML_DECL + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '__HEADER_OVERRIDE__'
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
    '<Override PartName="/docProps/custom.xml" ContentType="application/vnd.openxmlformats-officedocument.custom-properties+xml"/>'
    "</Types>"
)
_HEADER_OVERRIDE = ('<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-'
                    'officedocument.wordprocessingml.header+xml"/>')

_ROOT_RELS = (
    _XML_DECL + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
    '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
    '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties" Target="docProps/custom.xml"/>'
    "</Relationships>"
)

_DOC_RELS = (
    _XML_DECL + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    '__HEADER_REL__'
    "</Relationships>"
)
_HEADER_REL = ('<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
               'relationships/header" Target="header1.xml"/>')


def _style(kind: str, sid: str, name: str, ppr: str = "", rpr: str = "", based: str = "Normal",
           nxt: str = "Normal", extra: str = "") -> str:
    return (f'<w:style w:type="{kind}" w:styleId="{sid}"><w:name w:val="{name}"/>'
            + (f'<w:basedOn w:val="{based}"/>' if based else "")
            + (f'<w:next w:val="{nxt}"/>' if nxt else "") + extra
            + (f"<w:pPr>{ppr}</w:pPr>" if ppr else "") + (f"<w:rPr>{rpr}</w:rPr>" if rpr else "")
            + "</w:style>")


def _styles_xml(lang: str) -> str:
    heads = ""
    sizes = {1: 32, 2: 28, 3: 26, 4: 24, 5: 22, 6: 22}
    for lvl in range(1, 7):
        heads += _style(
            "paragraph", f"Heading{lvl}", f"heading {lvl}",
            ppr=f'<w:keepNext/><w:spacing w:before="240" w:after="80"/><w:outlineLvl w:val="{lvl - 1}"/>',
            rpr=f'<w:b/><w:sz w:val="{sizes[lvl]}"/>', extra="<w:qFormat/>")
    return (
        _XML_DECL + f'<w:styles xmlns:w="{_NS_W}"><w:docDefaults><w:rPrDefault><w:rPr>'
        '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman" w:eastAsia="Times New Roman"/>'
        '<w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="__LANG__"/></w:rPr></w:rPrDefault>'
        '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
        "</w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
        + heads
        + _style("paragraph", "Title", "Title", '<w:jc w:val="center"/><w:spacing w:before="240" w:after="240"/>',
                 '<w:b/><w:sz w:val="40"/>', extra="<w:qFormat/>")
        + _style("paragraph", "Author", "Author", '<w:jc w:val="center"/>', "", extra="<w:qFormat/>")
        + _style("paragraph", "Abstract", "Abstract", '<w:ind w:left="567" w:right="567"/><w:jc w:val="both"/>',
                 "<w:i/>", extra="<w:qFormat/>")
        + _style("paragraph", "ListParagraph", "List Paragraph", '<w:ind w:left="720" w:hanging="360"/>', "",
                 extra="<w:qFormat/>")
        + _style("paragraph", "Reference", "Reference", '<w:ind w:left="567" w:hanging="567"/>', "",
                 extra="<w:qFormat/>")
        + _style("paragraph", "DraftBanner", "Draft Banner", '<w:jc w:val="center"/>',
                 '<w:b/><w:color w:val="C00000"/>')
        + _style("paragraph", "Header", "header", '<w:jc w:val="center"/>', '<w:b/><w:color w:val="C00000"/>')
        + "</w:styles>").replace("__LANG__", lang)


def _header_xml(draft_label: str) -> str:
    return (_XML_DECL + f'<w:hdr xmlns:w="{_NS_W}" xmlns:r="{_NS_R}">'
            + _para(_run(draft_label), "Header") + "</w:hdr>")


def _core_xml(title: str, authors: List[str], draft: bool, draft_label: str) -> str:
    creator = "; ".join(authors)
    return (_XML_DECL + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f"<dc:title>{xml_text(title)}</dc:title><dc:creator>{xml_text(creator)}</dc:creator>"
            + (f"<cp:keywords>{draft_label}</cp:keywords>" if draft else "")
            + f'<dcterms:created xsi:type="dcterms:W3CDTF">{_FIXED_ISO}</dcterms:created>'
            f'<dcterms:modified xsi:type="dcterms:W3CDTF">{_FIXED_ISO}</dcterms:modified>'
            "</cp:coreProperties>")


_APP_XML = (_XML_DECL + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
            "<Application>swarm-platform-builder</Application></Properties>")


def _custom_xml(version: str, draft: bool, template: str) -> str:
    def prop(pid: int, name: str, value: str) -> str:
        return (f'<property fmtid="{{D5CDD505-2E9C-101B-9397-08002B2CF9AE}}" pid="{pid}" name="{xml_text(name)}">'
                f"<vt:lpwstr>{xml_text(value)}</vt:lpwstr></property>")
    return (_XML_DECL + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
            'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
            + prop(2, "ExportVersionSha256", version)
            + prop(3, "ExportMode", "draft" if draft else "final")
            + prop(4, "ExportTemplate", template)
            + prop(5, "ExportFormat", "swarm-manuscript-docx/1")
            + "</Properties>")


def _entry(zf: zipfile.ZipFile, name: str, data: str) -> None:
    info = zipfile.ZipInfo(name, date_time=_FIXED_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = _FILE_MODE
    zf.writestr(info, data.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
def build_docx(
    export: LatexExport,
    *,
    title: str,
    authors: List[Dict[str, Any]],
    abstract: str,
    body_markdown: str,
    scientific_format: str,
    date: str = "",
    version: str,
    template: str = "generic",
    draft: bool = False,
) -> bytes:
    """Bytes del ``.docx``. Mismas entradas -> mismos bytes (AC3).

    ``export`` es el ``LatexExport`` del mismo articulo (fuente unica de referencias y de las
    omitidas). ``version`` es ``latex_package.version_hash(...)``. ``draft`` pone el banner, la
    cabecera «BORRADOR» en cada pagina y la palabra clave del documento (AC4). Los rotulos van
    en ``export.language`` (#803).
    """
    text_of = _docx_labels(export.language)
    style = (scientific_format or "apa").lower()
    ctx = _Ctx(style=style, refs=dict(export.all_refs), unverified=set(export.omitted),
               language=export.language)
    before, ref_section, after = _split_body(body_markdown, bool(ctx.refs))

    body: List[str] = []
    if draft:
        body.append(_para(_run(text_of["draft_note"]), "DraftBanner"))
    body.append(_para(_run((title or "Untitled").strip()), "Title"))
    names = []
    for a in authors or []:
        name = (a.get("name") or "").strip()
        if not name:
            continue
        names.append(name)
        detail = [x.strip() for raw in ((a.get("affiliation") or ""), (a.get("email") or ""))
                  for x in raw.splitlines() if x.strip()]
        body.append(_para(_run(name, frozenset({"b"})), "Author"))
        for d in detail:
            body.append(_para(_run(d, frozenset({"i"})), "Author"))
    if (date or "").strip():
        body.append(_para(_run(date.strip()), "Author"))
    if (abstract or "").strip():
        body.append(_para(_run(text_of["abstract"]), "Heading1"))
        body.append(_para(_inline(abstract.strip(), ctx), "Abstract"))
    body += _blocks(before, ctx)
    body += _reference_list(ref_section, ctx, export.omitted)
    body += _blocks(after, ctx)
    if export.omitted and not ref_section:
        body.append(_para(_run(text_of["outside"]
                               + ", ".join(cite_key(n) for n in export.omitted) + ".", frozenset({"i"}))))

    header_ref = f'<w:headerReference w:type="default" r:id="rId2"/>' if draft else ""
    sect = (f"<w:sectPr>{header_ref}<w:pgSz w:w=\"11906\" w:h=\"16838\"/>"
            '<w:pgMar w:top="1417" w:right="1417" w:bottom="1417" w:left="1417" w:header="709" w:footer="709" w:gutter="0"/>'
            "</w:sectPr>")
    document = (_XML_DECL + f'<w:document xmlns:w="{_NS_W}" xmlns:r="{_NS_R}"><w:body>'
                + "".join(body) + sect + "</w:body></w:document>")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        _entry(zf, "[Content_Types].xml", _CONTENT_TYPES.replace("__HEADER_OVERRIDE__", _HEADER_OVERRIDE if draft else ""))
        _entry(zf, "_rels/.rels", _ROOT_RELS)
        _entry(zf, "word/document.xml", document)
        _entry(zf, "word/styles.xml", _styles_xml(text_of["lang"]))
        _entry(zf, "word/_rels/document.xml.rels", _DOC_RELS.replace("__HEADER_REL__", _HEADER_REL if draft else ""))
        if draft:
            _entry(zf, "word/header1.xml", _header_xml(text_of["draft"]))
        _entry(zf, "docProps/core.xml", _core_xml(title or "Untitled", names, draft, text_of["draft"]))
        _entry(zf, "docProps/app.xml", _APP_XML)
        _entry(zf, "docProps/custom.xml", _custom_xml(version, draft, template))
    return buf.getvalue()
