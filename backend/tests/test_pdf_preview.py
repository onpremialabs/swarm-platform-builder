"""Vista previa en PDF de lo que se está editando."""
import pytest
from fastapi import HTTPException

from app.core.config import _disable_dev_only_flags, settings
from app.modules.agents.adapters.paper_latex import build_latex_export
from app.platform import latex_compile as lc
from app.routers import articles as router
from app.routers.articles import PaperPreviewDTO, preview_article_pdf
from tests.test_article_latex_export_api import ADMIN, LECTOR, _Article, _Session, _gate_sources  # noqa: F401

PDF = b"%PDF-1.5 fake"


def _montar(monkeypatch, formats=("latex",), activada=True):
    monkeypatch.setattr(router, "_declared_formats", lambda slug=None: tuple(formats))
    monkeypatch.setattr(settings, "PDF_PREVIEW_ENABLED", activada)
    visto = {}

    def compilar(export):
        visto["tex"] = export.tex
        return PDF

    monkeypatch.setattr(lc, "compile_pdf", compilar)
    return visto


@pytest.mark.asyncio
async def test_compila_los_cambios_sin_guardar_y_no_los_persiste(monkeypatch):
    visto = _montar(monkeypatch)
    articulo = _Article()
    antes = articulo.title
    r = await preview_article_pdf("a1", PaperPreviewDTO(title="Titulo sin guardar"), ADMIN, _Session(articulo))
    assert r.body == PDF and r.headers["content-disposition"] == "inline"
    assert "Titulo sin guardar" in visto["tex"]
    assert articulo.title == antes


@pytest.mark.asyncio
async def test_desactivada_y_sin_pdf_declarado_da_404(monkeypatch):
    _montar(monkeypatch, activada=False)
    with pytest.raises(HTTPException) as ei:
        await preview_article_pdf("a1", PaperPreviewDTO(), ADMIN, _Session(_Article()))
    assert ei.value.status_code == 404 and ei.value.detail["code"] == "pdf_preview_disabled"


@pytest.mark.asyncio
async def test_si_el_proyecto_declara_pdf_no_hace_falta_el_interruptor(monkeypatch):
    _montar(monkeypatch, formats=("latex", "pdf"), activada=False)
    r = await preview_article_pdf("a1", PaperPreviewDTO(), ADMIN, _Session(_Article()))
    assert r.body == PDF


@pytest.mark.asyncio
async def test_quien_solo_lee_no_puede_compilar(monkeypatch):
    _montar(monkeypatch)
    with pytest.raises(HTTPException) as ei:
        await preview_article_pdf("a1", PaperPreviewDTO(), LECTOR, _Session(_Article()))
    assert ei.value.status_code == 403


def test_el_interruptor_no_se_puede_encender_en_produccion():
    merged = {"DEBUG": False, "PDF_PREVIEW_ENABLED": True}
    _disable_dev_only_flags(merged)
    assert merged["PDF_PREVIEW_ENABLED"] is False


def _tex(theme=None):
    return build_latex_export(title="T", authors=[], abstract="", body_markdown="## A\n\nb",
                              scientific_format="apa", theme=theme).tex


def test_sin_estilo_elegido_el_tex_no_cambia():
    assert _tex() == _tex({}) == _tex({"columns": 1, "accent_color": "ink"})


def test_columnas_tipografia_y_color_llegan_al_tex():
    tex = _tex({"columns": 2, "font": "palatino", "accent_color": "blue"})
    assert "twocolumn" in tex and "mathpazo" in tex and "0176D3" in tex


def test_un_valor_fuera_de_la_lista_no_entra_en_el_tex():
    tex = _tex({"font": r"\input{secreto}", "accent_color": r"}\write18{x}", "columns": 7})
    assert tex == _tex()


@pytest.mark.skipif(not lc.engine_status().available, reason="sin motor TeX")
@pytest.mark.parametrize("theme", [
    {"columns": 2, "accent_color": "blue"}, {"font": "palatino"}, {"font": "times"},
    {"font": "helvetica"}, {"font": "georgia"},
])
def test_cada_estilo_compila_de_verdad(theme):
    export = build_latex_export(title="T", authors=[], abstract="", scientific_format="apa", theme=theme,
                                body_markdown="## A\n\nTexto.\n\n### B\n\n| x | y |\n|---|---|\n| 1 | 2 |")
    assert lc.compile_pdf(export).startswith(b"%PDF")
