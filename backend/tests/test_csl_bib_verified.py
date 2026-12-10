"""CSL JSON y .bib desde la biblioteca verificada (SPEC-039 / AC1, AC4, AC5; T27.2).

"Verificada" = la fuente que `reference_existence` (SPEC-032) resolvio. El .bib y el CSL JSON
salen del mismo `LatexExport.references`; una cita a una fuente no verificada se queda fuera de
ambos y el .tex la marca. Sin red, sin LLM, sin motor TeX.
"""
import io
import json
import re
import zipfile

import pytest
from fastapi import HTTPException

from app.models import ArticleStatus
from app.modules.agents.adapters.csl_json import references_to_csl
from app.modules.agents.adapters.paper_latex import build_latex_export, references_to_bibtex
from app.routers import articles as router
from app.routers.articles import (
    _unverified_indexes, get_article_exports, get_article_paper_bib, get_article_paper_csl,
    get_article_paper_zip,
)
from tests.test_article_latex_export_api import (  # noqa: F401  (fixture autouse + helpers)
    ADMIN, _Article, _gate_sources, _Report, _Session, _formats,
)


def _src(i, **kw):
    base = {"doc_id": f"d{i}", "title": f"Titulo {i}", "authors": "Autor, A.", "year": "2020",
            "journal": "Revista", "doi": f"10.1000/x{i}", "url": f"https://doi.org/10.1000/x{i}"}
    base.update(kw)
    return base


SRC3 = [_src(1), _src(2), _src(3)]
BODY3 = "## 1. Intro\n\nUno [1]. Dos [2]. Ambas [1, 2]. Tres [3].\n\n## Referencias\n\n[1] a\n[2] b\n[3] c\n"


def _export(sources=SRC3, unverified=None, draft=False, body=BODY3, language=None):
    return build_latex_export(draft=draft, language=language, title="T", authors=[], abstract="", body_markdown=body,
                              scientific_format="ieee", sources=sources, unverified_indexes=unverified)


def _keys(bib):
    return re.findall(r"^@\w+\{(ref\d+),", bib, re.M)


# ------------------------------ AC1: solo la biblioteca verificada -----------------------------
def test_el_bib_solo_trae_las_verificadas_y_las_claves_no_se_mueven():
    e = _export(unverified={2})
    assert _keys(e.bib) == ["ref1", "ref3"]
    assert [n for n, _s in e.references] == [1, 3] and e.omitted == [2]
    assert "ref2" in e.bib.splitlines()[0]                      # cabecera: que se omitio
    assert "Titulo 2" not in e.bib


def test_toda_clave_del_tex_existe_en_el_bib_y_la_omitida_se_marca():
    e = _export(unverified={2})
    cited = set(re.findall(r"ref\d+", " ".join(re.findall(r"\\(?:citeas|citeunv)\{([^}]*)\}", e.tex)
                                              + re.findall(r"\\nocite\{([^}]*)\}", e.tex))))
    assert cited and cited <= set(_keys(e.bib))
    assert r"\citeunv{}{{[}2{]}}" in e.tex                       # sin clave, con marca visible
    assert r"\citeunv{ref1}{{[}1, 2{]}}" in e.tex                # la parte verificada conserva su clave
    assert r"\citeas{ref3}{{[}3{]}}" in e.tex                    # lo verificado no cambia
    assert "% Referencias fuera de la biblioteca verificada" in e.tex


def test_sin_filtro_el_renderizado_no_cambia():
    e = _export(unverified=None)
    assert _keys(e.bib) == ["ref1", "ref2", "ref3"] and e.omitted == [] and r"\citeunv{" not in e.tex.split("begin{document}")[1]


def test_una_url_compartida_con_una_no_verificada_tambien_se_omite():
    srcs = [_src(1), _src(2, url="https://doi.org/10.1000/x1")]
    e = _export(sources=srcs, unverified={2}, body="## 1. I\n\nUno [1].\n\n## Referencias\n\n[1] a\n")
    assert _keys(e.bib) == [] and e.omitted == [1]


def test_nada_verificado_no_emite_entradas_ni_bibliography():
    e = _export(unverified={1, 2, 3})
    assert _keys(e.bib) == [] and r"\bibliography{" not in e.tex and json.loads(references_to_csl(e.references)) == []


def test_unverified_indexes_del_informe():
    class R:
        sources = SRC3 + [{"url": "synthesis://llm", "title": "x"}]
        criteria = {"criteria": [{"criterion": "reference_existence", "status": "not_verified",
                                  "evidence": [{"index": 2, "status": "not_verified"}]}]}
    assert _unverified_indexes(R()) == {2}
    R.criteria = {"criteria": [{"criterion": "reference_existence", "status": "passed", "evidence": []}]}
    assert _unverified_indexes(R()) == set()
    R.criteria = {"passed": True}                                # sin criterio: nada verificado
    assert _unverified_indexes(R()) == {1, 2, 3}
    R.criteria = {"criteria": [{"criterion": "reference_existence", "status": "failed", "evidence": []}]}
    assert _unverified_indexes(R()) == {1, 2, 3}                 # no paso y no dice cuales
    assert _unverified_indexes(None) == set()


# ------------------------------ endpoints: un solo camino --------------------------------------
def _with_report(monkeypatch, evidence, status="not_verified", passed=True):
    class R(_Report):
        sources = SRC3
        criteria = {"passed": passed, "criteria": [{"criterion": "reference_existence", "status": status,
                                                    "evidence": evidence}]}

    async def latest(_s, _i):
        return R()
    monkeypatch.setattr("app.platform.publication_gate.service.latest_report", latest)
    return R


@pytest.mark.asyncio
async def test_bib_csl_y_zip_salen_del_mismo_camino(monkeypatch):
    R = _with_report(monkeypatch, [{"index": 3, "status": "not_verified"}], passed=False)
    body = BODY3
    monkeypatch.setattr(R, "text_sha256", __import__("app.platform.publication_gate.service",
                        fromlist=["text_sha256"]).text_sha256(body))
    s = _Session(_Article(body=body))
    bib = await get_article_paper_bib("a1", ADMIN, s, draft=True)
    csl = await get_article_paper_csl("a1", ADMIN, s, draft=True)
    zp = await get_article_paper_zip("a1", ADMIN, s, draft=True)
    assert csl.headers["content-type"].startswith("application/vnd.citationstyles.csl+json")
    assert csl.headers["content-disposition"] == 'attachment; filename="references-borrador.csl.json"'
    assert csl.headers["x-export-omitted-references"] == "1"
    ids = [i["id"] for i in json.loads(csl.body)]
    assert ids == _keys(bib.body.decode()) == ["ref1", "ref2"]
    z = zipfile.ZipFile(io.BytesIO(zp.body))
    assert z.read("references-borrador.csl.json") == csl.body and z.read("references-borrador.bib") == bib.body
    man = json.loads(z.read("MANIFEST.json"))
    assert man["omitted_references"] == ["ref3"] and man["csl_json"] == "references-borrador.csl.json"
    assert man["files"]["references-borrador.csl.json"]


@pytest.mark.asyncio
async def test_csl_sigue_la_regla_de_borradores_y_es_determinista():
    s = _Session(_Article(status=ArticleStatus.DRAFT))
    with pytest.raises(HTTPException) as e:
        await get_article_paper_csl("a1", ADMIN, s)
    assert e.value.status_code == 409 and e.value.detail["code"] == "draft_only"
    d = await get_article_paper_csl("a1", ADMIN, s, draft=True)
    assert all("BORRADOR" in i["note"] for i in json.loads(d.body))
    final = _Session(_Article())
    a = await get_article_paper_csl("a1", ADMIN, final)
    b = await get_article_paper_csl("a1", ADMIN, final)
    assert a.body == b.body and a.headers["content-disposition"] == 'attachment; filename="references.csl.json"'
    assert all("note" not in i for i in json.loads(a.body))


@pytest.mark.asyncio
async def test_csl_exige_latex_en_output_formats(monkeypatch):
    _formats(monkeypatch, ["html"])
    with pytest.raises(HTTPException) as e:
        await get_article_paper_csl("a1", ADMIN, _Session(_Article()))
    assert e.value.status_code == 404


@pytest.mark.asyncio
async def test_exports_lista_csl():
    out = await get_article_exports("a1", ADMIN, _Session(_Article()))
    assert "csl" in out["formats"]


def test_csl_no_cambia_el_esquema_output():
    # `csl` se deriva de `latex`, como `zip`: no es un valor nuevo de `output.formats`.
    from app.platform.projects.output import FORMATOS_SOPORTADOS
    assert "csl" not in FORMATOS_SOPORTADOS and "zip" not in FORMATOS_SOPORTADOS
    assert router.get_article_paper_csl is get_article_paper_csl


# ------------------------------ AC5: referencias hostiles --------------------------------------
HOSTILE = {
    "doc_id": "h", "title": "\\input{/etc/passwd} } { @article{x, \\write18{rm} 100% $a_b$ \x00 caf\u00e9 \u4e2d\u6587 \"q\"",
    "authors": "O'Brien, {J.}; \\immediate\\write18{x}, A.; Nu\u00f1ez, M.", "year": "2021",
    "journal": "Rev, ista} @misc{evil,", "doi": "10.1000/a}b\\c", "url": "https://x.org/a b\\{c}",
}


def _balanced(text):
    depth = 0
    for ch in re.sub(r"\\[{}]", "", text):
        depth += (ch == "{") - (ch == "}")
        assert depth >= 0
    return depth == 0


def test_bibtex_hostil_queda_inerte():
    bib = references_to_bibtex([HOSTILE])
    assert len(re.findall(r"^@", bib, re.M)) == 1 and _keys(bib) == ["ref1"]   # el '@' del titulo queda dentro de llaves: no abre una entrada
    assert "\\input" not in bib and "\\write18" not in bib and "\\immediate" not in bib
    assert "\x00" not in bib and _balanced(bib)
    assert "doi" not in bib and "url" not in bib.lower().replace("textbraceleft", "")  # DOI/URL con `\\`/`{` se descartan
    assert "caf\u00e9" in bib and "\u4e2d\u6587" in bib


def test_csl_hostil_es_json_valido_y_no_inventa_estructura():
    raw = references_to_csl([(1, HOSTILE)])
    item = json.loads(raw)[0]
    assert item["id"] == "ref1" and "\x00" not in item["title"] and "caf\u00e9" in item["title"]
    assert "DOI" not in item and "URL" not in item
    assert {"family": "O'Brien", "given": "{J.}"} not in item["author"]    # 'given' no son iniciales: literal
    assert item["author"][0] == {"literal": "O'Brien, {J.}"}
    assert item["author"][2] == {"family": "Nu\u00f1ez", "given": "M."}
    assert raw == references_to_csl([(1, HOSTILE)]) and raw.endswith("\n")


def test_export_completo_con_fuente_hostil_no_filtra_comandos():
    e = build_latex_export(title="T", authors=[], abstract="", body_markdown="## 1. I\n\nUno [1].\n\n## Referencias\n\n[1] a\n",
                           scientific_format="ieee", sources=[HOSTILE], unverified_indexes=set())
    assert "\\input{/etc" not in e.bib and "\\input{/etc" not in e.tex
    assert [n for n, _ in e.references] == [1]


# ------------------------- T754: seccion visible de referencias sin verificar -------------------
def test_sin_verificadas_el_tex_lleva_seccion_de_referencias_marcadas():
    e = _export(unverified={1, 2, 3}, draft=True, language="en")
    doc = e.tex.split("begin{document}")[1]
    assert r"\section*{References}" in doc and doc.count(r"\textbf{[unverified]}") == 3
    assert "Titulo 2" in doc and r"\bibliography{" not in doc      # nada impreso como verificado
    assert _keys(e.bib) == []


def test_con_verificadas_la_seccion_solo_lista_las_no_verificadas():
    e = _export(unverified={2}, language="en")
    doc = e.tex.split("begin{document}")[1]
    assert r"\bibliography{" in doc and r"\section*{Unverified references}" in doc
    assert doc.count(r"\textbf{[unverified]}") == 1 and "Titulo 2" in doc
    assert "Titulo 1" not in doc.split(r"\section*{Unverified references}")[1]
    assert "ref2" not in e.bib.split("\n\n", 1)[-1]


def test_todo_verificado_no_añade_seccion():
    assert r"\section*{" not in _export(unverified=set()).tex.split("begin{document}")[1].split(r"\bibliography")[-1]
