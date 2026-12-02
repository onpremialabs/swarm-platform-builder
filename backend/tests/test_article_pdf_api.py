"""GET /articles/{id}/paper.pdf y el campo `pdf` de /exports (SPEC-044 / T32.6 / AC13).

Sin motor TeX real: `compile_pdf` / `engine_status` se sustituyen. Mismo estilo que
`test_article_latex_export_api.py` (manejadores con sesion falsa).
"""
import pytest
from fastapi import HTTPException

from app.platform import latex_compile as lc
from app.routers import articles as router
from app.routers.articles import get_article_exports, get_article_paper_pdf, get_article_paper_tex
from tests.test_article_latex_export_api import ADMIN, LECTOR, _Article, _Session, _gate_sources  # noqa: F401
from app.models import ArticleStatus

PDF = b"%PDF-1.5 fake"


def _formats(monkeypatch, formats):
    monkeypatch.setattr(router, "_declared_formats", lambda slug=None: tuple(formats))


def _engine(monkeypatch, available=True, reason=""):
    monkeypatch.setattr(lc, "engine_status", lambda: lc.EngineStatus(available, reason))


@pytest.mark.asyncio
async def test_pdf_se_sirve_con_cabeceras_saneadas(monkeypatch):
    _formats(monkeypatch, ["html", "latex", "pdf"])
    monkeypatch.setattr(lc, "compile_pdf", lambda export: PDF)
    r = await get_article_paper_pdf("a1", ADMIN, _Session(_Article()))
    assert r.body == PDF and r.media_type == "application/pdf"
    cd = r.headers["content-disposition"]
    assert cd.startswith('attachment; filename="') and cd.endswith('.pdf"')
    assert "\r" not in cd and "\n" not in cd and ".." not in cd
    assert r.headers["cache-control"] == "private, no-store"


@pytest.mark.asyncio
async def test_pdf_404_si_el_proyecto_no_lo_declara(monkeypatch):
    _formats(monkeypatch, ["html", "latex"])
    with pytest.raises(HTTPException) as ei:
        await get_article_paper_pdf("a1", ADMIN, _Session(_Article()))
    assert ei.value.status_code == 404


@pytest.mark.asyncio
async def test_pdf_mismo_control_de_acceso_que_tex(monkeypatch):
    _formats(monkeypatch, ["latex", "pdf"])
    monkeypatch.setattr(lc, "compile_pdf", lambda export: PDF)
    borrador = _Session(_Article(status=ArticleStatus.DRAFT))
    with pytest.raises(HTTPException) as e_tex:
        await get_article_paper_tex("a1", LECTOR, borrador)
    with pytest.raises(HTTPException) as e_pdf:
        await get_article_paper_pdf("a1", LECTOR, borrador)
    assert e_pdf.value.status_code == e_tex.value.status_code


@pytest.mark.asyncio
@pytest.mark.parametrize("exc, status", [
    (lc.PdfEngineUnavailable("Motor TeX no instalado"), 503),
    (lc.PdfBusy("demasiadas"), 503),
    (lc.PdfTimeout("excedio el limite"), 504),
    (lc.PdfCompileError("Fallo de pdflatex: ! Undefined control sequence."), 422),
])
async def test_fallos_con_motivo_y_estado(monkeypatch, exc, status):
    _formats(monkeypatch, ["latex", "pdf"])

    def boom(export):
        raise exc
    monkeypatch.setattr(lc, "compile_pdf", boom)
    with pytest.raises(HTTPException) as ei:
        await get_article_paper_pdf("a1", ADMIN, _Session(_Article()))
    assert ei.value.status_code == status and exc.reason in ei.value.detail


@pytest.mark.asyncio
async def test_el_tex_sigue_disponible_cuando_el_pdf_falla(monkeypatch):
    _formats(monkeypatch, ["latex", "pdf"])
    monkeypatch.setattr(lc, "compile_pdf", lambda e: (_ for _ in ()).throw(lc.PdfTimeout("t")))
    s = _Session(_Article())
    with pytest.raises(HTTPException):
        await get_article_paper_pdf("a1", ADMIN, s)
    assert rb"\documentclass" in (await get_article_paper_tex("a1", ADMIN, s)).body


@pytest.mark.asyncio
async def test_exports_indica_si_el_pdf_esta_disponible(monkeypatch):
    _formats(monkeypatch, ["html", "latex", "pdf"])
    _engine(monkeypatch, True)
    d = await get_article_exports("a1", ADMIN, _Session(_Article()))
    assert d["formats"] == ["tex", "bib", "csl", "zip", "pdf"] and d["pdf"] == {"available": True, "reason": ""}


@pytest.mark.asyncio
async def test_exports_sin_motor_desactiva_pdf_con_aviso_y_no_rompe_lo_demas(monkeypatch):
    _formats(monkeypatch, ["html", "latex", "pdf"])
    _engine(monkeypatch, False, "Motor TeX no instalado en este despliegue")
    d = await get_article_exports("a1", ADMIN, _Session(_Article()))
    assert d["formats"] == ["tex", "bib", "csl", "zip"]
    assert d["pdf"]["available"] is False and "no instalado" in d["pdf"]["reason"]


@pytest.mark.asyncio
async def test_exports_sin_pdf_declarado_no_trae_el_campo(monkeypatch):
    _formats(monkeypatch, ["html", "latex"])
    d = await get_article_exports("a1", ADMIN, _Session(_Article()))
    assert "pdf" not in d and d["formats"] == ["tex", "bib", "csl", "zip"]


@pytest.mark.asyncio
async def test_exports_solo_pdf(monkeypatch):
    _formats(monkeypatch, ["html", "pdf"])
    _engine(monkeypatch, True)
    d = await get_article_exports("a1", ADMIN, _Session(_Article()))
    assert d["formats"] == ["pdf"]
