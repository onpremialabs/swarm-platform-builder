"""Descargas .tex/.bib del articulo (SPEC-044 / T32.7 / AC8).

Se llama a los manejadores con una sesion falsa, como en `test_paper_preview_endpoint.py`:
lo que se comprueba es el contrato (acceso, formatos del proyecto, cabeceras, sin LLM).
"""
import pytest
from fastapi import HTTPException

from app.models import ArticleStatus, ScientificFormat
from app.platform.publication_gate.service import text_sha256
from app.routers import articles as router
from app.routers.articles import (
    _download_name, get_article_exports, get_article_paper_bib, get_article_paper_tex,
)

BODY = "## 1. Introduccion\n\nTexto del articulo.\n\n## Referencias\n\n[1] Autor, A. (2020). Un titulo. Revista.\n"
SOURCES = [{
    "doc_id": "d1", "title": "Un titulo", "authors": "Autor, A.", "year": "2020",
    "journal": "Revista", "doi": "10.1000/xyz", "url": "https://doi.org/10.1000/xyz",
}]


class _Article:
    def __init__(self, **kw):
        self.id = "a1"
        self.title = kw.get("title", 'Ñandú "raro"\r\nX-Evil: 1/../x')
        self.body = kw.get("body", BODY)
        self.abstract = "Resumen."
        self.authors = [{"name": "A. Autor"}]
        self.scientific_format = ScientificFormat.APA
        self.project_id = None
        self.author_id = "owner"
        self.reviewer_id = None
        self.status = kw.get("status", ArticleStatus.PUBLISHED)
        self.created_at = None


class _Session:
    def __init__(self, article):
        self._a = article

    async def execute(self, _stmt):
        a = self._a

        class _R:
            def scalars(self):
                class _S:
                    def first(self_s):
                        return a
                return _S()
        return _R()


class _Report:
    """Informe de compuerta vigente y sin bloqueantes sobre BODY: con un articulo `published`, es
    lo que hace que la descarga sea «final» (SPEC-039 / AC4). Antes bastaba `sources`."""
    sources = SOURCES
    criteria = {"passed": True, "criteria": [{"criterion": "reference_existence", "status": "passed", "evidence": []}]}
    text_sha256 = text_sha256(BODY)


@pytest.fixture(autouse=True)
def _gate_sources(monkeypatch):
    async def latest(_session, _id):
        return _Report()
    monkeypatch.setattr("app.platform.publication_gate.service.latest_report", latest)


def _formats(monkeypatch, formats):
    monkeypatch.setattr(router, "_declared_formats", lambda slug=None: tuple(formats))


ADMIN = {"role": "admin", "user_id": "x"}
LECTOR = {"role": "lector", "user_id": "y"}


@pytest.mark.asyncio
async def test_tex_and_bib_are_served_with_download_headers():
    s = _Session(_Article())
    tex = await get_article_paper_tex("a1", ADMIN, s)
    bib = await get_article_paper_bib("a1", ADMIN, s)
    assert tex.headers["content-type"].startswith("text/x-tex")
    assert bib.headers["content-type"].startswith("application/x-bibtex")
    assert tex.headers["content-disposition"].startswith('attachment; filename="')
    assert rb"\documentclass" in tex.body and rb"\bibliography{references}" in tex.body
    assert b"@article{ref1" in bib.body
    # The .tex asks for references.bib: that is the name the download carries.
    assert bib.headers["content-disposition"] == 'attachment; filename="references.bib"'


@pytest.mark.asyncio
async def test_filename_is_sanitised_against_header_injection():
    resp = await get_article_paper_tex("a1", ADMIN, _Session(_Article()))
    cd = resp.headers["content-disposition"]
    assert "\r" not in cd and "\n" not in cd and "/" not in cd and ".." not in cd
    assert cd.count('"') == 2 and cd.endswith('.tex"')
    assert "x-evil" not in {k.lower() for k in resp.headers}
    assert _download_name("", "tex") == "articulo.tex"


@pytest.mark.asyncio
async def test_not_found_and_forbidden_follow_the_paper_rules():
    with pytest.raises(HTTPException) as e:
        await get_article_paper_tex("a1", ADMIN, _Session(None))
    assert e.value.status_code == 404
    draft = _Article(status=ArticleStatus.DRAFT)
    with pytest.raises(HTTPException) as e:
        await get_article_paper_bib("a1", LECTOR, _Session(draft))
    assert e.value.status_code == 403
    # a lector can download a published article, as with /paper
    resp = await get_article_paper_bib("a1", LECTOR, _Session(_Article()))
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_404_when_project_does_not_declare_latex(monkeypatch):
    _formats(monkeypatch, ["html"])
    for handler in (get_article_paper_tex, get_article_paper_bib):
        with pytest.raises(HTTPException) as e:
            await handler("a1", ADMIN, _Session(_Article()))
        assert e.value.status_code == 404 and "LaTeX" in e.value.detail
    assert await get_article_exports("a1", ADMIN, _Session(_Article())) == {"formats": [], "figures": 0}


@pytest.mark.asyncio
async def test_empty_text_is_a_clear_error():
    with pytest.raises(HTTPException) as e:
        await get_article_paper_tex("a1", ADMIN, _Session(_Article(body="  \n")))
    assert e.value.status_code == 422
    assert await get_article_exports("a1", ADMIN, _Session(_Article(body=""))) == {"formats": [], "figures": 0}


@pytest.mark.asyncio
async def test_exports_lists_formats_of_the_project():
    out = await get_article_exports("a1", ADMIN, _Session(_Article()))
    # `mode`/`reasons` (SPEC-039 / AC4): un publicado con compuerta limpia es final.
    templates = out.pop("templates")   # catalogo del proyecto (T27.4): ver test_export_template_catalog.py
    assert [t["id"] for t in templates] == ["generic"] and out.pop("official_templates") == []
    assert out == {"formats": ["tex", "bib", "csl", "zip", "docx"], "figures": 0, "mode": "final", "reasons": []}


@pytest.mark.asyncio
async def test_no_llm_is_called(monkeypatch):
    import app.platform.llm as llm

    def boom(*a, **k):
        raise AssertionError("la exportacion no debe llamar al LLM")
    monkeypatch.setattr(llm, "call_llm", boom)
    s = _Session(_Article())
    await get_article_paper_tex("a1", ADMIN, s)
    await get_article_paper_bib("a1", ADMIN, s)


@pytest.mark.asyncio
async def test_figures_are_flagged_as_not_delivered(monkeypatch):
    import app.modules.agents.adapters.paper_latex as pl

    real = pl.build_latex_export

    def with_figure(**kw):
        out = real(**kw)
        out.figures = {"fig-abc.png": b"\x89PNG"}
        return out
    monkeypatch.setattr(pl, "build_latex_export", with_figure)
    s = _Session(_Article())
    tex = await get_article_paper_tex("a1", ADMIN, s)
    assert tex.headers["x-latex-figures-omitted"] == "1"
    assert (await get_article_exports("a1", ADMIN, s))["figures"] == 1
    bib = await get_article_paper_bib("a1", ADMIN, s)
    assert "x-latex-figures-omitted" not in bib.headers


@pytest.mark.asyncio
async def test_t742_author_falls_back_to_the_article_creator_not_empty():
    """Sin autores registrados, el autor del .tex lleva a quien creo el articulo (hecho del registro)."""
    art = _Article()
    art.authors = []

    class _User:
        full_name = "Persona Creadora"

    class _S(_Session):
        async def get(self, _model, ident):
            assert ident == "owner"
            return _User()

    tex = await get_article_paper_tex("a1", ADMIN, _S(art))
    assert rb"\author{Persona Creadora}" in tex.body
    assert rb"\author{}" not in tex.body
