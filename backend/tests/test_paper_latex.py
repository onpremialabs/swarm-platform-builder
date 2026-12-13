"""Renderizador LaTeX/BibTeX (SPEC-044 parte B, T32.4: AC8, AC9, AC10, AC11, AC14)."""
import base64
import re

import pytest

from app.modules.agents.adapters import paper_latex
from app.modules.agents.adapters.paper_latex import (
    build_latex_export, escape_latex, markdown_to_latex, references_to_bibtex, split_front_matter,
)

PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 20
GIF = b"GIF89a" + b"\x00" * 20


def _src(n, **kw):
    s = {"doc_id": n, "title": f"Title {n}", "authors": f"Smith{n} J, Lee K",
         "year": "2020", "journal": f"Journal {n}", "url": f"https://example.org/{n}"}
    s.update(kw)
    return s


def _data_uri(raw, mime="image/png"):
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


# ---- texto de comparacion (AC9) -------------------------------------------
_UNESCAPE = {r"\textbackslash{}": "\\", r"\&": "&", r"\%": "%", r"\$": "$", r"\#": "#",
             r"\_": "_", r"\{": "{", r"\}": "}", r"\textasciitilde{}": "~",
             r"\textasciicircum{}": "^", r"\textless{}": "<", r"\textgreater{}": ">",
             r"\textbar{}": "|", "{[}": "[", "{]}": "]"}


def strip_latex(tex: str) -> str:
    """Contenido del .tex tras retirar los comandos LaTeX."""
    for k, v in _UNESCAPE.items():
        tex = tex.replace(k, "\x00" + str(ord(v)) + "\x01")
    tex = re.sub(r"\\citeas\{[^}]*\}", "", tex)
    tex = re.sub(r"\\href\{[^}]*\}", "", tex)
    tex = re.sub(r"\\(?:begin|end)\{[^}]*\}", " ", tex)
    tex = re.sub(r"\\[A-Za-z]+\*?", "", tex)
    tex = tex.replace("{", "").replace("}", "").replace("&", " ").replace("\\", " ")
    tex = re.sub(r"\x00(\d+)\x01", lambda m: chr(int(m.group(1))), tex)
    return re.sub(r"\s+", " ", tex).strip()


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# ---- AC9 -------------------------------------------------------------------
MD = """## Introduccion

Primer parrafo con **negrita**, *cursiva* y `codigo` & 100% de $5 #1 a_b.

Segundo parrafo [1, 2] con una cita.

### Metodo

- item uno
- item dos

Ultimo parrafo ~ ^ { } \\ fin.
"""


def test_ac9_headings_and_paragraphs_in_order():
    refs = {1: _src(1), 2: _src(2)}
    tex = markdown_to_latex(MD, refs=refs)
    assert tex.index("Introduccion") < tex.index("Primer") < tex.index("Segundo") \
        < tex.index("Metodo") < tex.index("item uno") < tex.index("Ultimo")
    expected = ("Introduccion Primer parrafo con negrita, cursiva y codigo & 100% de $5 #1 a_b. "
                "Segundo parrafo [1, 2] con una cita. Metodo item uno item dos "
                "Ultimo parrafo ~ ^ { } \\ fin.")
    assert norm(strip_latex(tex)) == expected


def test_ac9_full_document_contains_every_block():
    text = MD + "\n## Referencias\n\n[1] x  \n[2] y\n\n## Apendice\n\nTexto del apendice.\n"
    ex = build_latex_export(title="T", authors=[], abstract="Resumen.", body_markdown=text,
                            scientific_format="ieee", sources=[_src(1), _src(2)])
    for needle in ("Introduccion", "Metodo", "Segundo parrafo", "Texto del apendice", "Resumen."):
        assert needle in ex.tex
    assert ex.tex.index("Segundo") < ex.tex.index(r"\bibliography{") < ex.tex.index("apendice")
    assert r"\tableofcontents" in ex.tex and r"\section{Introduccion}" in ex.tex
    assert r"\subsection{Metodo}" in ex.tex
    # La lista impresa la sustituye BibTeX: el texto "[1] x" no se duplica.
    assert "[1] x" not in ex.tex


def test_manual_heading_numbers_are_dropped_not_text():
    assert markdown_to_latex("## 3. Arquitectura") == r"\section{Arquitectura}"


# ---- AC10 ------------------------------------------------------------------
HOSTILE = [
    r"\write18{rm -rf /}", r"\input{/etc/passwd}", r"\include{secret}",
    r"\immediate\write18{id}", r"\openin1=/etc/passwd", r"\catcode`\^^M=13",
    r"\def\x{\input{a}}", "^^5cwrite18{x}", r"}\end{document}\input{x}", r"$\write18{x}$",
    r"\usepackage{shellesc}", r"\verb|x|",
]
_ALLOWED = {"maketitle", "begin", "end", "tableofcontents", "newpage", "section", "subsection",
            "subsubsection", "paragraph", "subparagraph", "textbf", "textit", "texttt", "href",
            "item", "citeas", "toprule", "midrule", "bottomrule", "small", "adjustbox", "centering",
            "includegraphics", "caption", "renewcommand", "refname", "nocite", "bibliographystyle",
            "bibliography", "textbackslash", "textasciitilde", "textasciicircum", "textless",
            "textgreater", "textbar", "textwidth", "linewidth", "and"}
_DANGEROUS = re.compile(r"\\(write|input|include|immediate|openin|openout|read|catcode|def|"
                        r"usepackage|verb|csname|endinput|newwrite|special)\b")


def test_ac10_all_special_characters_are_escaped():
    out = escape_latex("& % $ # _ { } ~ ^ \\")
    assert out == (r"\& \% \$ \# \_ \{ \} \textasciitilde{} \textasciicircum{} \textbackslash{}")


@pytest.mark.parametrize("payload", HOSTILE)
def test_ac10_hostile_content_is_inert_everywhere(payload):
    ex = build_latex_export(
        title=payload, authors=[{"name": payload, "affiliation": payload, "email": payload}],
        abstract=payload,
        body_markdown=f"## {payload}\n\n{payload} **{payload}** [{payload}](https://a.b/{payload})\n\n"
                      f"- {payload}\n\n| {payload} | b |\n|---|---|\n| {payload} | {payload} |\n"
                      f"\n![{payload}](asset:x)\n\n## References\n\n[1] z",
        scientific_format="ieee",
        sources=[_src(1, title=payload, authors=payload, journal=payload)],
    )
    # Lo que el contenido aporta no puede formar un comando peligroso ni una barra suelta.
    body = ex.tex.split(r"\begin{document}", 1)[1]
    assert not _DANGEROUS.search(body), _DANGEROUS.search(body)
    names = set(re.findall(r"\\([A-Za-z]+)", body))
    assert names <= _ALLOWED, names - _ALLOWED
    residue = re.sub(r"\\(?:[A-Za-z]+|[&%$#_{}]|\\)", "", body)
    assert "\\" not in residue
    assert not _DANGEROUS.search(ex.bib)
    assert "^^" not in re.sub(r"\\textasciicircum\{\}", "", body)
    # el unico documento: no se puede cerrar antes de tiempo
    assert body.count(r"\end{document}") == 1


def test_ac10_template_has_no_input_or_shell_escape():
    ex = build_latex_export(title="T", authors=[], abstract="", body_markdown="Hola",
                            scientific_format="apa")
    assert not re.search(r"\\(input|include|write|immediate|openin)\b", ex.tex)


@pytest.mark.parametrize("url", ["javascript:alert(1)", "https://a.b/{x}", "https://a.b/\\input",
                                 "https://a.b/ x", "file:///etc/passwd"])
def test_ac10_unsafe_links_lose_the_anchor_keep_the_text(url):
    out = markdown_to_latex(f"[etiqueta]({url})")
    assert r"\href" not in out and "etiqueta" in out


def test_ac10_href_percent_and_hash_escaped():
    out = markdown_to_latex("[x](https://a.b/p%20q#frag)")
    assert r"\href{https://a.b/p\%20q\#frag}{x}" == out


def test_ac10_bib_braces_cannot_unbalance():
    bib = references_to_bibtex([_src(1, title="} @article{evil, \\input{x} {")])
    assert bib.count("{") == bib.count("}")
    assert r"\input" not in bib.replace(r"\textbackslash{}input", "")


# ---- AC11 ------------------------------------------------------------------
def test_ac11_one_entry_per_printed_reference_and_incomplete_not_emitted():
    sources = [_src(1), _src(2, authors=""), _src(3), _src(4, url="synthesis://x"),
               _src(5, url="https://example.org/1", doc_id=5)]   # duplicada por URL de la 1
    ex = build_latex_export(title="T", authors=[], abstract="", body_markdown="Texto [1] y [2].",
                            scientific_format="ieee", sources=sources)
    keys = re.findall(r"^@\w+\{(ref\d+),", ex.bib, re.M)
    assert keys == ["ref1", "ref2"]                          # 2 incompleta, 4 sintesis, 5 duplicada
    assert "Title 3" in ex.bib and "Title 2" not in ex.bib and "Title 4" not in ex.bib
    assert r"\citeas{ref1}{{[}1{]}}" in ex.tex
    assert r"\citeas{ref2}{{[}2{]}}" in ex.tex


def test_ac11_keys_match_printed_numbering_via_formateador():
    from app.modules.agents.adapters.formateador import _build_references
    sources = [_src(1), _src(2, journal=""), _src(3)]
    unique, _, _ = _build_references({"sources": sources}, lambda *a, **k: None)
    keys = re.findall(r"^@\w+\{(ref\d+),", references_to_bibtex(unique), re.M)
    assert keys == [f"ref{i}" for i in range(1, len(unique) + 1)]


def test_ac11_citation_text_is_unchanged_and_unresolved_stays_plain():
    refs = {1: _src(1), 2: _src(2)}
    out = markdown_to_latex("Ver [1, 2] y [9] y [texto](https://a.b) y [1](https://a.b).", refs=refs)
    assert r"\citeas{ref1,ref2}{{[}1, 2{]}}" in out
    assert r"{[}9{]}" in out and r"\citeas{ref9" not in out
    assert strip_latex(out).startswith("Ver [1, 2] y [9] y texto")


def test_ac11_author_year_and_superscript_and_vancouver():
    refs = {1: _src(1, authors="Smith, J.", year="2020"), 2: _src(2, authors="Lee, K.", year="2019")}
    out = markdown_to_latex("Dato (Smith, 2020; Lee, 2019) y (otro texto).", style="apa", refs=refs)
    assert r"\citeas{ref1,ref2}{(Smith, 2020; Lee, 2019)}" in out
    assert "citeas{ref" not in out.split("y")[-1]
    out = markdown_to_latex("Dato¹,² y ⁹.", style="nature", refs=refs)
    assert r"\citeas{ref1,ref2}{¹,²}" in out and r"\citeas{ref9" not in out
    out = markdown_to_latex("Dato (1,2) y (7).", style="vancouver", refs=refs)
    assert r"\citeas{ref1,ref2}{(1,2)}" in out and "ref7" not in out


def test_ac11_bib_fields_and_types():
    bib = references_to_bibtex([_src(1, doi="10.1/a_b%c"), _src(2, journal="")])
    assert "@article{ref1," in bib and "@misc{ref2," in bib
    assert "doi = {10.1/a_b\\%c}" in bib
    assert "title = {{Title 1}}" in bib and "year = {2020}" in bib


def test_bibliography_block_uses_style():
    ex = build_latex_export(title="T", authors=[], abstract="", body_markdown="x\n\n## References\n\n[1] a",
                            scientific_format="apa", sources=[_src(1)])
    assert r"\bibliographystyle{plainnat}" in ex.tex and "authoryear" in ex.tex
    assert r"\renewcommand{\refname}{Referencias}" in ex.tex
    assert r"\nocite{ref1}" in ex.tex


# ---- AC14 ------------------------------------------------------------------
def test_ac14_table_same_cells():
    md = "| A | B & C |\n|:--|--:|\n| 1 | 50% |\n| x_y |\n\nDespues."
    out = markdown_to_latex(md)
    assert r"\begin{tabular}{lr}" in out
    assert r"\toprule" in out and r"\midrule" in out and r"\bottomrule" in out
    assert r"A & B \& C \\" in out and r"1 & 50\% \\" in out and r"x\_y &  \\" in out
    assert out.index("Despues.") > out.index(r"\end{center}")


def test_ac14_image_only_if_stored_never_downloaded(monkeypatch):
    import socket
    import httpx

    def boom(*a, **k):
        raise AssertionError("no network allowed")
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(httpx.Client, "send", boom)
    monkeypatch.setattr(httpx.AsyncClient, "send", boom)

    calls = []

    def resolver(ref):
        calls.append(ref)
        return _data_uri(PNG) if ref == "asset:ok" else (_data_uri(GIF, "image/gif") if ref == "asset:gif" else None)

    figs = {}
    out = markdown_to_latex(
        "![Fig uno](asset:ok)\n\n![remota](https://evil.example/x.png)\n\n![gif](asset:gif)\n\n"
        "![sin](asset:missing)", asset_resolver=resolver, figures=figs)
    assert out.count(r"\includegraphics") == 1 and r"\caption{Fig uno}" in out
    (name, raw), = figs.items()
    assert raw == PNG and name.endswith(".png") and f"figures/{name}" in out
    assert "evil.example" not in out
    # sin resolver, ninguna imagen
    assert r"\includegraphics" not in markdown_to_latex("![x](asset:ok)")


# ---- AC8 -------------------------------------------------------------------
def test_ac8_no_llm_is_called(monkeypatch):
    from app.platform import llm
    from app.modules.agents.adapters import formateador

    def forbidden(*a, **k):
        raise AssertionError("call_llm no debe llamarse")
    monkeypatch.setattr(llm, "call_llm", forbidden)
    monkeypatch.setattr(formateador, "call_llm", forbidden)
    ex = build_latex_export(title="T", authors=[{"name": "Ana", "affiliation": "U\nDept"}],
                            abstract="A", body_markdown=MD, scientific_format="ieee",
                            sources=[_src(1)], date="2026-12-01")
    assert ex.tex.startswith(r"\documentclass") and r"\begin{document}" in ex.tex
    assert "Ana" in ex.tex and r"{\small Dept}" in ex.tex
    assert ex.bib.startswith("@article{ref1,")


def test_unknown_template_rejected():
    with pytest.raises(ValueError):
        build_latex_export(title="T", authors=[], abstract="", body_markdown="x",
                           scientific_format="ieee", template="nope")


def test_module_has_no_network_or_llm_imports():
    src = open(paper_latex.__file__, encoding="utf-8").read()
    assert not re.search(r"^\s*(import|from)\s+(httpx|requests|urllib|socket|subprocess)", src, re.M)
    assert "call_llm" not in src


# ---- T742: el .tex es un paper (titulo, resumen, bibliografia) ---------------
FORMATTED = (
    "# Un titulo de prueba\n\n## Resumen\n\nResumen del trabajo con 100% de cobertura.\n\n"
    "## 1. Introduccion\n\nTexto [1].\n\n## Referencias\n\n[1] x\n"
)


def test_t742_title_is_title_not_section_and_resumen_becomes_abstract():
    ex = build_latex_export(title="Un titulo de prueba", authors=[{"name": "Ana Autora"}], abstract="",
                            body_markdown=FORMATTED, scientific_format="ieee", sources=[_src(1)])
    assert r"\title{Un titulo de prueba}" in ex.tex
    assert r"\section{Un titulo de prueba}" not in ex.tex
    assert r"\section{Resumen}" not in ex.tex
    assert ("\\begin{abstract}\nResumen del trabajo con 100\\% de cobertura.\n\\end{abstract}") in ex.tex
    assert r"\author{Ana Autora}" in ex.tex
    assert r"\section{Introduccion}" in ex.tex
    assert r"\bibliography{references}" in ex.tex and "@article{ref1" in ex.bib


def test_t742_explicit_abstract_wins_and_body_resumen_is_not_duplicated():
    ex = build_latex_export(title="Un titulo de prueba", authors=[], abstract="Resumen propio.",
                            body_markdown=FORMATTED, scientific_format="ieee", sources=[_src(1)])
    assert ex.tex.count(r"\begin{abstract}") == 1
    assert "Resumen propio." in ex.tex and "Resumen del trabajo" not in ex.tex


def test_t742_only_matching_h1_and_abstract_section_are_removed():
    body = "# Otro encabezado\n\n## Resumen ejecutivo\n\nTexto.\n"
    ex = build_latex_export(title="Un titulo", authors=[], abstract="", body_markdown=body,
                            scientific_format="apa")
    assert r"\section{Otro encabezado}" in ex.tex and r"\section{Resumen ejecutivo}" in ex.tex
    assert r"\begin{abstract}" not in ex.tex


def test_t747_h1_equals_title_ignoring_accents_case_and_punctuation():
    from app.modules.agents.adapters.paper_latex import split_front_matter
    title = "Aprendizaje activo en cursos universitarios de programacion"
    body = "# Aprendizaje Activo en Cursos Universitarios de Programación.\n\n## Introducción\n\nTexto."
    rest, _ = split_front_matter(body, title)
    assert rest.startswith("## Introducción")
    assert "Aprendizaje" not in rest


def test_t747_different_h1_stays_a_section():
    from app.modules.agents.adapters.paper_latex import split_front_matter
    body = "# Otro tema distinto\n\nTexto."
    rest, _ = split_front_matter(body, "Aprendizaje activo")
    assert rest.startswith("# Otro tema distinto")


# --- #753: listas numeradas con subvinetas ----------------------------------------------------
LISTA_ANIDADA = (
    "1. **Retroalimentacion Automatica**\n"
    "   - **Fuente:** Soto, 2024\n"
    "   - **Idea:** corregir al instante\n"
    "2. **Efecto del Aprendizaje Activo**\n"
    "   - **Fuente:** Perez, 2023\n"
    "3. **Tercero**\n"
)


def test_t753_lista_numerada_es_un_solo_enumerate_con_sublistas_anidadas():
    tex = markdown_to_latex(LISTA_ANIDADA)
    assert tex.count(r"\begin{enumerate}") == 1 and tex.count(r"\end{enumerate}") == 1
    assert tex.count(r"\begin{itemize}") == 2 and tex.count(r"\end{itemize}") == 2
    # Los tres \item de primer nivel, y cada itemize dentro de su item (antes del siguiente).
    assert tex.startswith(r"\begin{enumerate}") and tex.endswith(r"\end{enumerate}")
    assert tex.index("Soto") < tex.index("Efecto") < tex.index("Perez") < tex.index("Tercero")
    first = tex.index(r"\begin{itemize}")
    assert tex.index("Retroalimentacion") < first < tex.index("Efecto")


def test_t753_lineas_en_blanco_entre_items_no_parten_la_lista():
    tex = markdown_to_latex("1. a\n\n2. b\n\n3. c\n")
    assert tex.count(r"\begin{enumerate}") == 1 and tex.count(r"\item") == 3


def test_t753_cambio_de_tipo_al_mismo_nivel_abre_otro_entorno():
    tex = markdown_to_latex("1. a\n- b\n")
    assert tex.count(r"\begin{enumerate}") == 1 and tex.count(r"\begin{itemize}") == 1


def test_t753_compila_con_tex_si_hay_motor(tmp_path):
    import shutil
    import subprocess
    if not shutil.which("pdflatex"):
        pytest.skip("sin pdflatex")
    body = markdown_to_latex(LISTA_ANIDADA)
    (tmp_path / "t.tex").write_text(
        "\\documentclass{article}\\begin{document}\n" + body + "\n\\end{document}\n")
    r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "t.tex"],
                       cwd=tmp_path, capture_output=True, timeout=120)
    assert r.returncode == 0, r.stdout[-800:]
    assert (tmp_path / "t.pdf").exists()


# ---------------------------------------------------------------- idioma del documento (T767)
def _tex(language=None, template="generic", style="apa"):
    from app.modules.agents.adapters.paper_latex import build_latex_export
    return build_latex_export(title="T", authors=[{"name": "Ana"}], abstract="Resumen.",
                              body_markdown="## 1. Intro\n\nTexto.\n", scientific_format=style,
                              template=template, language=language).tex


@pytest.mark.parametrize("language,paquete", [
    ("es", "spanish"), ("es-MX", "spanish"), ("ES", "spanish"), ("en", "english"), ("pt", "portuguese"),
    (None, "spanish"), ("", "spanish"), ("xx", "spanish"),   # sin idioma o no soportado: el defecto (es)
])
def test_el_idioma_elige_el_paquete_babel(language, paquete):
    tex = _tex(language)
    assert rf"\usepackage[{paquete},shorthands=off]{{babel}}" in tex
    assert "__BABEL__" not in tex


def test_babel_se_carga_tambien_con_plantilla_de_catalogo():
    from app.modules.agents.adapters.paper_latex import _PREAMBLE_TAIL
    assert "{babel}" in _PREAMBLE_TAIL   # lo aporta la plataforma, no la plantilla


def test_la_bibliografia_sigue_el_idioma():
    from app.modules.agents.adapters.paper_latex import build_latex_export
    src = [{"title": "Un titulo", "authors": ["Autor, A."], "year": 2020, "journal": "Rev",
            "url": "https://doi.org/10.1/x", "doi": "10.1/x"}]
    kw = dict(title="T", authors=[], abstract="", body_markdown="## 1. A\n\nTexto [1].\n\n## Referencias\n\n[1] x\n",
              scientific_format="ieee", sources=src, unverified_indexes=set())
    assert r"\renewcommand{\refname}{Referencias}" in build_latex_export(language="es", **kw).tex
    assert r"\renewcommand{\refname}{References}" in build_latex_export(language="en", **kw).tex


@pytest.mark.asyncio
async def test_idioma_del_articulo_sale_del_perfil_del_redactor_del_proyecto():
    import uuid
    from types import SimpleNamespace
    from app.routers.articles import _article_language

    class _S:
        def __init__(self, valor):
            self.valor = valor

        async def execute(self, _stmt):
            valor = self.valor
            return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: valor))

    con_proyecto = SimpleNamespace(project_id=uuid.uuid4())
    assert await _article_language(_S("en"), con_proyecto) == "en"
    assert await _article_language(_S(None), con_proyecto) is None          # sin perfil: defecto del exportador
    assert await _article_language(_S("en"), SimpleNamespace(project_id=None)) is None


@pytest.mark.parametrize("cabecera", [
    "## Resumen (Abstract)", "## 1. Abstract (Resumen)", "## Resumen / Abstract", "## Resumen",
])
def test_el_resumen_con_dos_nombres_sale_como_abstract(cabecera):
    """#830: no es una seccion numerada ni entra en el indice."""
    body, abstract = split_front_matter(f"{cabecera}\n\nTexto del resumen.\n\n## Método\n\nX.", "T")
    assert abstract == "Texto del resumen."
    assert body == "## Método\n\nX."


@pytest.mark.parametrize("markdown, latex", [
    ('el "computational steering" actual', "el ``computational steering'' actual"),
    ('"Inicio" y ("otro").', "``Inicio'' y (``otro'')."),
    ('la "**negrita**" y la **"interior"**', "la ``\\textbf{negrita}'' y la \\textbf{``interior''}"),
    ('—dijo "sí"—, y "no sé—" fin', "—dijo ``sí''—, y ``no sé—'' fin"),
    ('`print("a")`', "\\texttt{print(\\textquotedbl{}a\\textquotedbl{})}"),
])
def test_comillas_rectas_salen_como_comillas_de_latex(markdown, latex):
    """#773: ``"`` esta reservada en LaTeX; no es una comilla."""
    assert markdown_to_latex(markdown) == latex


def test_comillas_en_el_bib():
    bib = references_to_bibtex([{"title": 'El "steering" computacional'}])
    assert "title = {{El ``steering'' computacional}}" in bib
