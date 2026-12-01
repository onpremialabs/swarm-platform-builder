"""Solo borradores sin aprobacion, con marca de agua (SPEC-039 / AC4, T27.5).

Cubre la decision pura (`decide_export_mode`) y su aplicacion a `paper.tex`, `paper.bib`,
`paper.pdf` y `/exports`. Mismo estilo que `test_article_latex_export_api.py`: manejadores con
sesion falsa; el PDF se simula (no hay motor TeX aqui).
"""
import inspect

import pytest
from fastapi import HTTPException

from app.models import ArticleStatus
from app.platform import latex_compile as lc
from app.platform.publication_gate.decision import GateState
from app.platform.publication_gate.export_mode import (
    DRAFT, FINAL, GATE_BLOCKERS, GATE_STALE, NO_GATE_REPORT, NOT_APPROVED, decide_export_mode,
)
from app.routers import articles as router
from app.routers.articles import (
    get_article_exports, get_article_paper_bib, get_article_paper_pdf, get_article_paper_tex,
)
from tests.test_article_latex_export_api import (  # noqa: F401  (fixture autouse + helpers)
    ADMIN, LECTOR, _Article, _gate_sources, _Report, _Session, _formats,
)

OK = GateState(passed=True, current=True)


# --------------------------- la decision pura ---------------------------------
@pytest.mark.parametrize("status", list(ArticleStatus))
def test_solo_published_con_compuerta_limpia_es_final(status):
    m = decide_export_mode(status=status, gate_required=True, gate=OK)
    assert m.final is (status == ArticleStatus.PUBLISHED)
    assert m.mode == (FINAL if m.final else DRAFT)
    assert m.reasons == (() if m.final else (NOT_APPROVED,))


@pytest.mark.parametrize("gate, reason", [
    (None, NO_GATE_REPORT),
    (GateState(passed=True, current=False), GATE_STALE),
    (GateState(passed=False, current=True), GATE_BLOCKERS),
    (GateState(passed=False, current=False), GATE_STALE),
])
def test_published_con_compuerta_no_limpia_es_borrador(gate, reason):
    m = decide_export_mode(status=ArticleStatus.PUBLISHED, gate_required=True, gate=gate)
    assert m.draft and m.reasons == (reason,) and m.explain()


def test_sin_compuerta_declarada_solo_cuenta_la_aprobacion():
    assert decide_export_mode(status=ArticleStatus.PUBLISHED, gate_required=False, gate=None).final
    m = decide_export_mode(status=ArticleStatus.IN_REVIEW, gate_required=False, gate=None)
    assert m.reasons == (NOT_APPROVED,)


def test_no_aprobado_y_con_bloqueantes_acumula_motivos():
    m = decide_export_mode(status=ArticleStatus.DRAFT, gate_required=True,
                           gate=GateState(passed=False, current=True))
    assert m.reasons == (NOT_APPROVED, GATE_BLOCKERS)


def test_la_decision_no_acepta_una_peticion_de_final():
    assert set(inspect.signature(decide_export_mode).parameters) == {"status", "gate_required", "gate"}


# --------------------------- descargas ----------------------------------------
def _bloqueante(monkeypatch):
    class _Bad(_Report):
        criteria = {"passed": False}

    async def latest(_s, _i):
        return _Bad()
    monkeypatch.setattr("app.platform.publication_gate.service.latest_report", latest)


@pytest.mark.asyncio
async def test_aprobado_se_descarga_final_sin_marca():
    s = _Session(_Article())
    tex = await get_article_paper_tex("a1", ADMIN, s, draft=False)
    bib = await get_article_paper_bib("a1", ADMIN, s, draft=False)
    assert b"BORRADOR" not in tex.body and b"draftwatermark" not in tex.body
    assert b"BORRADOR" not in bib.body
    assert "borrador" not in tex.headers["content-disposition"]
    assert bib.headers["content-disposition"] == 'attachment; filename="references.bib"'
    assert rb"\bibliography{references}" in tex.body


@pytest.mark.asyncio
async def test_final_ignora_draft_true_y_no_lleva_marca():
    tex = await get_article_paper_tex("a1", ADMIN, _Session(_Article()), draft=True)
    assert b"BORRADOR" not in tex.body and "borrador" not in tex.headers["content-disposition"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fn", [get_article_paper_tex, get_article_paper_bib, get_article_paper_pdf])
@pytest.mark.parametrize("status", [s for s in ArticleStatus if s != ArticleStatus.PUBLISHED])
async def test_no_aprobado_sin_draft_es_409_con_motivo(monkeypatch, fn, status):
    _formats(monkeypatch, ["latex", "pdf"])
    with pytest.raises(HTTPException) as ei:
        await fn("a1", ADMIN, _Session(_Article(status=status)), draft=False)
    assert ei.value.status_code == 409
    d = ei.value.detail
    assert d["code"] == "draft_only" and NOT_APPROVED in d["reasons"] and "aprobado" in d["message"]


@pytest.mark.asyncio
async def test_no_aprobado_con_draft_lleva_marca_en_tex_bib_y_nombre():
    s = _Session(_Article(status=ArticleStatus.IN_REVIEW))
    tex = await get_article_paper_tex("a1", ADMIN, s, draft=True)
    bib = await get_article_paper_bib("a1", ADMIN, s, draft=True)
    t = tex.body.decode()
    assert "\\usepackage{draftwatermark}" in t and "\\SetWatermarkText{BORRADOR}" in t
    # La marca va en el preambulo, antes de \begin{document}: afecta a todas las paginas.
    assert t.index("draftwatermark") < t.index("\\begin{document}")
    assert bib.body.decode().startswith("% BORRADOR")
    assert "@article{ref1" in bib.body.decode()
    assert tex.headers["content-disposition"].endswith('-borrador.tex"')
    # El .tex apunta al .bib con el mismo nombre que se descarga: compila tal cual.
    assert "\\bibliography{references-borrador}" in t
    assert bib.headers["content-disposition"] == 'attachment; filename="references-borrador.bib"'


@pytest.mark.asyncio
async def test_published_con_compuerta_bloqueante_se_trata_como_borrador(monkeypatch):
    _bloqueante(monkeypatch)
    s = _Session(_Article(status=ArticleStatus.PUBLISHED))
    with pytest.raises(HTTPException) as ei:
        await get_article_paper_tex("a1", ADMIN, s, draft=False)
    assert ei.value.status_code == 409 and GATE_BLOCKERS in ei.value.detail["reasons"]
    tex = await get_article_paper_tex("a1", ADMIN, s, draft=True)
    assert b"draftwatermark" in tex.body


@pytest.mark.asyncio
async def test_published_con_texto_cambiado_tras_la_compuerta_es_borrador():
    s = _Session(_Article(status=ArticleStatus.PUBLISHED, body="## Intro\n\nTexto editado despues.\n"))
    with pytest.raises(HTTPException) as ei:
        await get_article_paper_tex("a1", ADMIN, s, draft=False)
    assert GATE_STALE in ei.value.detail["reasons"]


def test_no_hay_forma_de_pedir_final_por_parametro_ni_cabecera():
    # Las unicas entradas de cliente son token, sesion y `draft`; `draft` solo da consentimiento.
    # `template` (T27.4) elige la plantilla del catalogo del proyecto; no afecta a final/borrador.
    base = {"article_id", "token_data", "session", "draft"}
    for fn, extra in ((get_article_paper_tex, {"template"}), (get_article_paper_bib, set()),
                      (get_article_paper_pdf, {"template"})):
        assert set(inspect.signature(fn).parameters) == base | extra
    assert "request" not in inspect.signature(router._latex_export).parameters


def test_http_un_final_forzado_por_query_o_cabecera_no_cambia_nada():
    """Por HTTP real: `?final=true` y `X-Export-Mode: final` no existen para el servidor."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.routers.auth import get_current_user
    from app.core.database import get_session

    async def _user():
        return ADMIN

    async def _sess():
        yield _Session(_Article(status=ArticleStatus.IN_REVIEW))

    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_session] = _sess
    try:
        c = TestClient(app)
        for url, hdr in [("/api/v1/articles/00000000-0000-0000-0000-000000000001/paper.tex?final=true", {}),
                         ("/api/v1/articles/00000000-0000-0000-0000-000000000001/paper.tex",
                          {"X-Export-Mode": "final"})]:
            r = c.get(url, headers=hdr)
            assert r.status_code == 409, r.text
        r = c.get("/api/v1/articles/00000000-0000-0000-0000-000000000001/paper.tex?draft=true&final=true")
        assert r.status_code == 200 and "draftwatermark" in r.text
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_pdf_borrador_hereda_la_marca_y_el_nombre(monkeypatch):
    _formats(monkeypatch, ["latex", "pdf"])
    vistos = []
    monkeypatch.setattr(lc, "compile_pdf", lambda export: vistos.append(export) or b"%PDF-1.5 x")
    s = _Session(_Article(status=ArticleStatus.DRAFT))
    r = await get_article_paper_pdf("a1", ADMIN, s, draft=True)
    assert "draftwatermark" in vistos[0].tex and vistos[0].bib_name == "references-borrador"
    assert r.headers["content-disposition"].endswith('-borrador.pdf"')


@pytest.mark.asyncio
async def test_pdf_final_sin_marca(monkeypatch):
    _formats(monkeypatch, ["latex", "pdf"])
    vistos = []
    monkeypatch.setattr(lc, "compile_pdf", lambda export: vistos.append(export) or b"%PDF-1.5 x")
    r = await get_article_paper_pdf("a1", ADMIN, _Session(_Article()), draft=False)
    assert "draftwatermark" not in vistos[0].tex and "borrador" not in r.headers["content-disposition"]


@pytest.mark.asyncio
async def test_control_de_acceso_heredado_intacto():
    for fn in (get_article_paper_tex, get_article_paper_bib, get_article_paper_pdf):
        with pytest.raises(HTTPException) as e403:
            await fn("a1", LECTOR, _Session(_Article(status=ArticleStatus.DRAFT)), draft=True)
        assert e403.value.status_code == 403
        with pytest.raises(HTTPException) as e404:
            await fn("a1", ADMIN, _Session(None), draft=True)
        assert e404.value.status_code == 404


@pytest.mark.asyncio
async def test_exports_informa_del_modo(monkeypatch):
    _formats(monkeypatch, ["latex", "pdf"])
    monkeypatch.setattr(lc, "engine_status", lambda: lc.EngineStatus(True, ""))
    final = await get_article_exports("a1", ADMIN, _Session(_Article()))
    assert final["mode"] == "final" and final["reasons"] == []
    borrador = await get_article_exports("a1", ADMIN, _Session(_Article(status=ArticleStatus.IN_REVIEW)))
    assert borrador["mode"] == "draft" and borrador["reasons"] == [NOT_APPROVED]
    assert borrador["formats"] == ["tex", "bib", "csl", "zip", "pdf"]   # /exports no da 409: describe


@pytest.mark.asyncio
async def test_exports_solo_pdf_tambien_informa_el_modo(monkeypatch):
    _formats(monkeypatch, ["pdf"])
    monkeypatch.setattr(lc, "engine_status", lambda: lc.EngineStatus(True, ""))
    d = await get_article_exports("a1", ADMIN, _Session(_Article(status=ArticleStatus.DRAFT)))
    assert d["mode"] == "draft"


@pytest.mark.asyncio
async def test_tex_con_marca_sigue_siendo_valido_sin_inyeccion():
    # Un titulo hostil no puede colarse en la marca ni romper el preambulo.
    s = _Session(_Article(status=ArticleStatus.DRAFT, title="\\input{/etc/passwd} % {x}"))
    t = (await get_article_paper_tex("a1", ADMIN, s, draft=True)).body.decode()
    assert "\\input{/etc/passwd}" not in t
    assert t.count("\\usepackage{draftwatermark}") == 1 and t.count("\\begin{document}") == 1
    assert t.startswith("% BORRADOR") and t.rstrip().endswith("\\end{document}")
    assert t.count("\\SetWatermarkText{BORRADOR}") == 1
