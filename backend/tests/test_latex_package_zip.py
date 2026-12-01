"""Paquete .zip reproducible (SPEC-039 / AC1, AC3, AC5; T27.1).

Unitario sobre `latex_package` y de contrato sobre `GET /articles/{id}/paper.zip` con la misma
sesion falsa que `test_article_latex_export_api.py`. No hay motor TeX aqui: el contenido del
zip no se compila en estos tests.
"""
import base64
import io
import json
import zipfile

import pytest
from fastapi import HTTPException

from app.models import ArticleStatus
from app.modules.agents.adapters.latex_package import (
    MANIFEST, PackageError, build_zip, version_hash,
)
from app.modules.agents.adapters.paper_latex import LatexExport
from app.platform.publication_gate.service import text_sha256
from app.routers.articles import get_article_paper_zip
from tests.test_article_latex_export_api import (  # noqa: F401  (fixture autouse + helpers)
    ADMIN, LECTOR, _Article, _gate_sources, _Report, _Session, _formats,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
BODY_FIG = ("## 1. Introduccion\n\nTexto.\n\n![Mi figura](asset:ok)\n\n"
            "## Referencias\n\n[1] Autor, A. (2020). Un titulo. Revista.\n")


def _zip(resp):
    return zipfile.ZipFile(io.BytesIO(resp.body))


def _export(**kw):
    tex = kw.pop("tex", "\\includegraphics{figures/fig-aaa.png}\n\\bibliography{references}\n")
    return LatexExport(tex=tex, bib="@article{ref1}\n", **kw)


@pytest.fixture
def con_figura(monkeypatch):
    uri = "data:image/png;base64," + base64.b64encode(PNG).decode()
    monkeypatch.setattr("app.platform.assets.make_project_resolver",
                        lambda _p: (lambda ref: uri if ref == "asset:ok" else None))
    monkeypatch.setattr(_Report, "text_sha256", text_sha256(BODY_FIG))


# ------------------------------ AC1: contenido ---------------------------------
@pytest.mark.asyncio
async def test_zip_trae_tex_bib_manifiesto_y_figuras(con_figura):
    resp = await get_article_paper_zip("a1", ADMIN, _Session(_Article(body=BODY_FIG)))
    assert resp.media_type.startswith("application/zip")
    z = _zip(resp)
    names = z.namelist()
    assert names[:3] == ["main.tex", "references.bib", MANIFEST]
    fig = [n for n in names if n.startswith("figures/")]
    assert len(fig) == 1 and z.read(fig[0]) == PNG
    tex = z.read("main.tex").decode()
    assert r"\documentclass" in tex and fig[0] in tex          # el .tex referencia la figura incluida
    assert r"\bibliography{references}" in tex and b"@article{ref1" in z.read("references.bib")
    assert "BORRADOR" not in tex
    assert resp.headers["content-disposition"].endswith('.zip"')
    assert "-borrador" not in resp.headers["content-disposition"]


@pytest.mark.asyncio
async def test_mismo_dato_sin_figuras_tambien_empaqueta():
    z = _zip(await get_article_paper_zip("a1", ADMIN, _Session(_Article())))
    assert z.namelist() == ["main.tex", "references.bib", MANIFEST, "references.csl.json"]


# ------------------------------ AC3: determinismo ------------------------------
@pytest.mark.asyncio
async def test_dos_exportaciones_identicas_dan_el_mismo_zip(con_figura):
    a = await get_article_paper_zip("a1", ADMIN, _Session(_Article(body=BODY_FIG)))
    b = await get_article_paper_zip("a1", ADMIN, _Session(_Article(body=BODY_FIG)))
    assert a.body == b.body
    assert a.headers["x-export-version"] == b.headers["x-export-version"]


def test_bytes_estables_y_sin_marcas_de_tiempo():
    e = _export(figures={"fig-aaa.png": PNG, "fig-bbb.png": PNG})
    e.tex += "\\includegraphics{figures/fig-bbb.png}"
    d1 = build_zip(e, version="v" * 64, template="generic", draft=False)
    d2 = build_zip(LatexExport(tex=e.tex, bib=e.bib, figures=dict(reversed(list(e.figures.items())))),
                   version="v" * 64, template="generic", draft=False)
    assert d1 == d2                                            # el orden de insercion no cuenta
    for info in zipfile.ZipFile(io.BytesIO(d1)).infolist():
        assert info.date_time == (1980, 1, 1, 0, 0, 0)
        assert info.external_attr >> 16 == 0o100644 and info.create_system == 3


@pytest.mark.asyncio
async def test_el_hash_de_version_esta_en_el_paquete_y_cambia_con_el_texto(con_figura):
    r1 = await get_article_paper_zip("a1", ADMIN, _Session(_Article(body=BODY_FIG)))
    man = json.loads(_zip(r1).read(MANIFEST))
    assert man["version_sha256"] == r1.headers["x-export-version"] and len(man["version_sha256"]) == 64
    assert man["template"] == "generic" and man["mode"] == "final"
    # hash por fichero verificable
    import hashlib
    z = _zip(r1)
    for name, h in man["files"].items():
        assert hashlib.sha256(z.read(name)).hexdigest() == h
    base = dict(title="T", abstract="A", body="B", authors=[], scientific_format="apa", template="generic")
    assert version_hash(**base) == version_hash(**base)
    assert version_hash(**{**base, "body": "B2"}) != version_hash(**base)
    # el manifiesto no lleva fechas ni nada de la ejecucion
    assert not any(k in man for k in ("created", "generated_at", "timestamp"))


# ------------------------------ AC4: misma regla de borradores -----------------
@pytest.mark.asyncio
async def test_no_aprobado_da_409_y_con_draft_sale_marcado():
    s = _Session(_Article(status=ArticleStatus.IN_REVIEW))
    with pytest.raises(HTTPException) as e:
        await get_article_paper_zip("a1", ADMIN, s)
    assert e.value.status_code == 409 and e.value.detail["code"] == "draft_only"
    resp = await get_article_paper_zip("a1", ADMIN, s, draft=True)
    assert "-borrador.zip" in resp.headers["content-disposition"]
    z = _zip(resp)
    assert "references-borrador.bib" in z.namelist()
    assert "BORRADOR" in z.read("main.tex").decode()
    assert "BORRADOR" in z.read("references-borrador.bib").decode()
    assert json.loads(z.read(MANIFEST))["mode"] == "draft"


@pytest.mark.asyncio
async def test_con_bloqueantes_tambien_es_borrador(monkeypatch):
    class _Bad(_Report):
        criteria = {"passed": False}

    async def latest(_s, _i):
        return _Bad()
    monkeypatch.setattr("app.platform.publication_gate.service.latest_report", latest)
    with pytest.raises(HTTPException) as e:
        await get_article_paper_zip("a1", ADMIN, _Session(_Article()))
    assert e.value.status_code == 409


@pytest.mark.asyncio
async def test_draft_true_no_convierte_un_final_en_borrador_ni_al_reves():
    resp = await get_article_paper_zip("a1", ADMIN, _Session(_Article()), draft=True)
    assert json.loads(_zip(resp).read(MANIFEST))["mode"] == "final"


# ------------------------------ acceso y formatos ------------------------------
@pytest.mark.asyncio
async def test_404_sin_latex_declarado_y_422_sin_texto(monkeypatch):
    with pytest.raises(HTTPException) as e:
        await get_article_paper_zip("a1", ADMIN, _Session(_Article(body=" ")))
    assert e.value.status_code == 422
    _formats(monkeypatch, ["html"])
    with pytest.raises(HTTPException) as e:
        await get_article_paper_zip("a1", ADMIN, _Session(_Article()))
    assert e.value.status_code == 404


@pytest.mark.asyncio
async def test_respeta_el_acceso_de_paper():
    with pytest.raises(HTTPException) as e:
        await get_article_paper_zip("a1", LECTOR, _Session(_Article(status=ArticleStatus.DRAFT)))
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        await get_article_paper_zip("a1", ADMIN, _Session(None))
    assert e.value.status_code == 404


# ------------------------------ AC5: no abre vias nuevas -----------------------
@pytest.mark.parametrize("nombre", [
    "../evil.png", "..\\evil.png", "/etc/passwd.png", "a/b.png", "fig..png/../x.png",
    "C:evil.png", "fig.png\x00.exe", "fig.svg", "fig.png\n", ".hidden.png", "x" * 200 + ".png",
    "figures/../../x.png", "fig.PNG ",
])
def test_nombres_de_figura_hostiles_se_rechazan(nombre):
    e = _export(figures={nombre: PNG}, tex=f"\\includegraphics{{figures/{nombre}}}")
    with pytest.raises(PackageError):
        build_zip(e, version="v", template="generic", draft=False)


def test_figura_no_referenciada_por_el_tex_no_entra():
    e = _export(figures={"fig-zzz.png": PNG})
    with pytest.raises(PackageError):
        build_zip(e, version="v", template="generic", draft=False)


@pytest.mark.parametrize("bib", ["../references", "a/b", "ref erences", "", "a.b"])
def test_nombre_de_bib_hostil_se_rechaza(bib):
    with pytest.raises(PackageError):
        build_zip(LatexExport(tex="x", bib="", bib_name=bib), version="v", template="generic", draft=False)


def test_ninguna_entrada_escapa_del_directorio():
    e = _export(figures={"fig-aaa.png": PNG})
    z = zipfile.ZipFile(io.BytesIO(build_zip(e, version="v", template="generic", draft=False)))
    for n in z.namelist():
        assert not n.startswith(("/", "\\")) and ".." not in n.split("/") and "\\" not in n and ":" not in n
        assert n in ("main.tex", "references.bib", MANIFEST, "references.csl.json") or n.startswith("figures/")


@pytest.mark.asyncio
async def test_titulo_con_comandos_latex_sigue_escapado_dentro_del_zip():
    a = _Article()
    a.title = r"\input{/etc/passwd} \write18{x} $\href{x}{y}$"
    tex = _zip(await get_article_paper_zip("a1", ADMIN, _Session(a))).read("main.tex").decode()
    assert r"\input{/etc/passwd}" not in tex and r"\write18{x}" not in tex
    assert r"\textbackslash" in tex
