"""Exportador .docx (SPEC-039 / AC2, AC3, AC4, AC5; T27.3).

Unitario sobre `docx_export` y de contrato sobre `GET /articles/{id}/paper.docx` con la misma
sesion falsa que `test_article_latex_export_api.py`. No hay Word ni LibreOffice aqui: el archivo se
valida como zip y con cada parte como XML bien formado (xml.etree); abrirlo en Word es manual.
"""
import io
import json
import re
import zipfile
from xml.etree import ElementTree as ET

import pytest
from fastapi import HTTPException

from app.models import ArticleStatus
from app.modules.agents.adapters.docx_export import MEDIA_TYPE, build_docx, xml_text
from app.modules.agents.adapters.paper_latex import build_latex_export
from app.platform.publication_gate.service import text_sha256
from app.routers.articles import get_article_exports, get_article_paper_docx
from tests.test_article_latex_export_api import (  # noqa: F401  (fixture autouse + helpers)
    ADMIN, LECTOR, SOURCES, _Article, _gate_sources, _Report, _Session, _formats,
)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
VERSION = "ab" * 32
SRC2 = SOURCES + [{"doc_id": "d2", "title": "Otro", "authors": "Lee, B.", "year": "2021",
                   "journal": "J", "doi": "10.1000/abc", "url": "https://doi.org/10.1000/abc"}]
BODY_IMRAD = (
    "## 1. Introduccion\n\nTexto con **negrita** y cita [1].\n\n"
    "## 2. Metodos\n\n- uno\n- dos\n\n### 2.1 Datos\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
    "## 3. Resultados\n\nHallazgo [2].\n\n## 4. Discusion\n\nFin.\n\n"
    "## Referencias\n\n[1] Autor, A. (2020). Un titulo. Revista.  \n[2] Lee, B. (2021). Otro. J.\n"
)
ALLOWED_TAGS = {
    "document", "body", "p", "pPr", "pStyle", "r", "rPr", "b", "i", "vertAlign", "rFonts", "t", "br",
    "tbl", "tblPr", "tblW", "tblBorders", "top", "left", "bottom", "right", "insideH", "insideV",
    "tblGrid", "gridCol", "tr", "tc", "tcPr", "sectPr", "pgSz", "pgMar", "headerReference",
}


def _export(body=BODY_IMRAD, sources=SRC2, unverified=None, style="ieee"):
    return build_latex_export(title="T", authors=[], abstract="", body_markdown=body,
                              scientific_format=style, sources=sources, unverified_indexes=unverified)


def _docx(body=BODY_IMRAD, *, title="Titulo", authors=None, abstract="Resumen del trabajo.", sources=SRC2,
          unverified=None, style="ieee", draft=False):
    e = _export(body, sources, unverified, style)
    return build_docx(e, title=title, authors=authors if authors is not None else [{"name": "Ana Autora"}],
                      abstract=abstract, body_markdown=body, scientific_format=style, date="2026-01-02",
                      version=VERSION, draft=draft)


def _parts(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.testzip() is None
    return {n: z.read(n) for n in z.namelist()}


def _doc(data):
    return ET.fromstring(_parts(data)["word/document.xml"])


def _paragraphs(root):
    """(estilo, texto) por parrafo de primer nivel."""
    out = []
    for p in root.iter(f"{W}p"):
        st = p.find(f"{W}pPr/{W}pStyle")
        out.append((st.get(f"{W}val") if st is not None else None, "".join(t.text or "" for t in p.iter(f"{W}t"))))
    return out


# ------------------------------ AC2: estructura, citas, referencias ------------
def test_conserva_la_estructura_imrad_como_estilos_de_word():
    paras = _paragraphs(_doc(_docx()))
    heads = [(s, t) for s, t in paras if s and s.startswith("Heading")]
    assert heads == [("Heading1", "Abstract"), ("Heading1", "Introduccion"), ("Heading1", "Metodos"),
                     ("Heading2", "Datos"), ("Heading1", "Resultados"), ("Heading1", "Discusion"),
                     ("Heading1", "Referencias")]
    assert paras[0] == ("Title", "Titulo") and paras[1] == ("Author", "Ana Autora")
    assert ("Abstract", "Resumen del trabajo.") in paras


def test_citas_literales_y_lista_de_referencias_en_el_estilo_elegido():
    paras = _paragraphs(_doc(_docx()))
    texts = [t for _s, t in paras]
    assert any("Texto con negrita y cita [1]." == t for t in texts)
    assert ("Reference", "[1] Autor, A. (2020). Un titulo. Revista.") in paras
    assert ("Reference", "[2] Lee, B. (2021). Otro. J.") in paras
    assert any(t == "Hallazgo [2]." for t in texts)
    # La lista de referencias va despues del cuerpo, en el orden impreso.
    assert texts.index("Fin.") < texts.index("Referencias") < texts.index("[1] Autor, A. (2020). Un titulo. Revista.")


def test_estilo_autor_anio_conserva_la_cita_y_el_encabezado_en_espanol():
    body = ("## Introduccion\n\nComo muestra (Autor, 2020) esto.\n\n## Referencias\n\n"
            "Autor, A. (2020). Un titulo. Revista.\n")
    paras = _paragraphs(_doc(_docx(body, sources=SOURCES, style="apa")))
    assert ("Heading1", "Resumen") in paras
    assert any(t == "Como muestra (Autor, 2020) esto." for _s, t in paras)
    assert ("Reference", "Autor, A. (2020). Un titulo. Revista.") in paras


def test_tablas_y_listas_minimas():
    root = _doc(_docx())
    cells = ["".join(t.text for t in tc.iter(f"{W}t")) for tc in root.iter(f"{W}tc")]
    assert cells == ["a", "b", "1", "2"]
    assert ("ListParagraph", "\u2022 uno") in _paragraphs(root)


def test_figuras_quedan_fuera_con_marcador_visible():
    paras = _paragraphs(_doc(_docx("## A\n\n![Mi figura](asset:ok)\n")))
    assert any(t == "[Figura: Mi figura]" for _s, t in paras)


def test_referencia_no_verificada_se_marca_y_no_se_inventa_entrada():
    e = _export(unverified={2})
    assert e.omitted == [2]
    paras = _paragraphs(_doc(_docx(unverified={2})))
    texts = [t for _s, t in paras]
    assert "Hallazgo [2][sin verificar]." in texts
    assert "[2] Lee, B. (2021). Otro. J. [sin verificar]" in texts
    assert "Texto con negrita y cita [1]." in texts          # la verificada no lleva marca


# ------------------------------ AC3: determinismo y version --------------------
def test_dos_exportaciones_identicas_dan_los_mismos_bytes():
    assert _docx() == _docx()
    assert _docx(draft=True) == _docx(draft=True)
    assert _docx() != _docx(draft=True)


def test_zip_sin_marcas_de_tiempo_ni_orden_variable():
    data = _docx(draft=True)
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.namelist() == ["[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml",
                            "word/_rels/document.xml.rels", "word/header1.xml", "docProps/core.xml",
                            "docProps/app.xml", "docProps/custom.xml"]
    for info in z.infolist():
        assert info.date_time == (1980, 1, 1, 0, 0, 0)
        assert info.external_attr >> 16 == 0o100644 and info.create_system == 3
    core = z.read("docProps/core.xml").decode()
    assert "1980-01-01T00:00:00Z" in core and not re.search(r"20[2-9]\d-\d\d-\d\dT", core)


def test_el_hash_de_version_viaja_en_las_propiedades_del_documento():
    custom = ET.fromstring(_parts(_docx())["docProps/custom.xml"])
    props = {p.get("name"): p[0].text for p in custom}
    assert props["ExportVersionSha256"] == VERSION and props["ExportMode"] == "final"


@pytest.mark.asyncio
async def test_endpoint_repetido_mismos_bytes_y_cabecera_de_version():
    a = await get_article_paper_docx("a1", ADMIN, _Session(_Article()))
    b = await get_article_paper_docx("a1", ADMIN, _Session(_Article()))
    assert a.body == b.body and a.media_type == MEDIA_TYPE.split(";")[0]
    assert a.headers["content-type"].startswith(MEDIA_TYPE)
    ver = a.headers["x-export-version"]
    assert len(ver) == 64 and ver == b.headers["x-export-version"]
    custom = ET.fromstring(_parts(a.body)["docProps/custom.xml"])
    assert {p.get("name"): p[0].text for p in custom}["ExportVersionSha256"] == ver
    assert a.headers["content-disposition"].endswith('.docx"') and "-borrador" not in a.headers["content-disposition"]


@pytest.mark.asyncio
async def test_misma_version_que_el_zip():
    from app.routers.articles import get_article_paper_zip
    d = await get_article_paper_docx("a1", ADMIN, _Session(_Article()))
    z = await get_article_paper_zip("a1", ADMIN, _Session(_Article()))
    assert d.headers["x-export-version"] == z.headers["x-export-version"]
    assert json.loads(zipfile.ZipFile(io.BytesIO(z.body)).read("MANIFEST.json"))["version_sha256"] == d.headers["x-export-version"]


@pytest.mark.asyncio
async def test_otro_texto_otra_version(monkeypatch):
    b = await get_article_paper_docx("a1", ADMIN, _Session(_Article()))
    monkeypatch.setattr(_Report, "text_sha256", text_sha256("otro"))
    a = await get_article_paper_docx("a1", ADMIN, _Session(_Article(body="otro")))
    assert a.headers["x-export-version"] != b.headers["x-export-version"]


# ------------------------------ AC4: borradores --------------------------------
@pytest.mark.asyncio
async def test_no_aprobado_da_409_y_con_draft_sale_marcado():
    s = _Session(_Article(status=ArticleStatus.IN_REVIEW))
    with pytest.raises(HTTPException) as e:
        await get_article_paper_docx("a1", ADMIN, s)
    assert e.value.status_code == 409 and e.value.detail["code"] == "draft_only"
    resp = await get_article_paper_docx("a1", ADMIN, s, draft=True)
    assert "-borrador.docx" in resp.headers["content-disposition"]
    parts = _parts(resp.body)
    assert "word/header1.xml" in parts and b"BORRADOR" in parts["word/header1.xml"]
    assert b'w:headerReference w:type="default"' in parts["word/document.xml"]
    assert _paragraphs(_doc(resp.body))[0][0] == "DraftBanner"
    props = {p.get("name"): p[0].text for p in ET.fromstring(parts["docProps/custom.xml"])}
    assert props["ExportMode"] == "draft"
    for part in parts.values():
        if part.startswith(b"<?xml"):
            ET.fromstring(part)


@pytest.mark.asyncio
async def test_con_bloqueantes_tambien_es_borrador(monkeypatch):
    class _Bad(_Report):
        criteria = {"passed": False}

    async def latest(_s, _i):
        return _Bad()
    monkeypatch.setattr("app.platform.publication_gate.service.latest_report", latest)
    with pytest.raises(HTTPException) as e:
        await get_article_paper_docx("a1", ADMIN, _Session(_Article()))
    assert e.value.status_code == 409


@pytest.mark.asyncio
async def test_draft_true_no_convierte_un_final_en_borrador():
    resp = await get_article_paper_docx("a1", ADMIN, _Session(_Article()), draft=True)
    assert "word/header1.xml" not in _parts(resp.body) and "-borrador" not in resp.headers["content-disposition"]


# ------------------------------ acceso, formatos y /exports --------------------
@pytest.mark.asyncio
async def test_404_sin_docx_declarado_y_422_sin_texto_y_acceso(monkeypatch):
    with pytest.raises(HTTPException) as e:
        await get_article_paper_docx("a1", ADMIN, _Session(_Article(body=" ")))
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        await get_article_paper_docx("a1", LECTOR, _Session(_Article(status=ArticleStatus.DRAFT)))
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        await get_article_paper_docx("a1", ADMIN, _Session(None))
    assert e.value.status_code == 404
    _formats(monkeypatch, ["html", "latex"])
    with pytest.raises(HTTPException) as e:
        await get_article_paper_docx("a1", ADMIN, _Session(_Article()))
    assert e.value.status_code == 404 and "docx" in e.value.detail


@pytest.mark.asyncio
async def test_exports_lista_docx_y_funciona_sin_latex(monkeypatch):
    out = await get_article_exports("a1", ADMIN, _Session(_Article()))
    assert out["formats"] == ["tex", "bib", "csl", "zip", "docx"]
    _formats(monkeypatch, ["html", "docx"])
    solo = await get_article_exports("a1", ADMIN, _Session(_Article()))
    assert solo["formats"] == ["docx"] and solo["mode"] == "final"
    resp = await get_article_paper_docx("a1", ADMIN, _Session(_Article()))   # no depende de LaTeX
    assert resp.status_code == 200
    _formats(monkeypatch, ["html", "latex"])
    assert "docx" not in (await get_article_exports("a1", ADMIN, _Session(_Article())))["formats"]


@pytest.mark.asyncio
async def test_cabeceras_de_aviso_de_figuras_y_referencias():
    resp = await get_article_paper_docx("a1", ADMIN, _Session(_Article()))
    assert resp.headers["x-docx-figures-omitted"] == "0" and resp.headers["x-export-omitted-references"] == "0"


# ------------------------------ AC5: contenido hostil --------------------------
HOSTILE = [
    "</w:t></w:r></w:p><w:p><w:r><w:t>INYECTADO",
    "<w:p><w:r><w:t>x</w:t></w:r></w:p>",
    "]]><w:body/>",
    "a & b < c > d \" e ' f &amp; &#0; &lt;",
    "nul\x00byte\x01\x02\x08\x0b\x0c\x1f\x7f fin",
    "<?xml version='1.0'?><!DOCTYPE x [<!ENTITY e SYSTEM 'file:///etc/passwd'>]>&e;",
    "\ufffe\uffff\ud800 lone",
    "<w:fldSimple w:instr=\"INCLUDETEXT c:\\secret\"/>",
    "../../etc/passwd.png",
]


def test_xml_text_descarta_lo_ilegal_y_escapa_el_resto():
    assert xml_text("a\x00b\x01c") == "abc"
    assert xml_text("\ufffe\uffff\ud800") == ""
    assert xml_text("<&>\"'") == "&lt;&amp;&gt;&quot;&apos;"
    assert xml_text("]]>") == "]]&gt;"
    assert xml_text(None) == "" and xml_text("a\nb\tc") == "a b c"
    assert xml_text("\u00f1\U0001f600") == "\u00f1\U0001f600"


@pytest.mark.parametrize("hostil", HOSTILE)
def test_texto_hostil_en_cualquier_campo_no_inyecta_xml(hostil):
    body = (f"## {hostil}\n\nParrafo {hostil} **{hostil}** `{hostil}` [{hostil}](https://e.com/{hostil})\n\n"
            f"![{hostil}](asset:x)\n\n| {hostil} | b |\n|---|---|\n| {hostil} | 2 |\n\n- {hostil}\n\n"
            f"## Referencias\n\n[1] {hostil}\n")
    src = [{**SOURCES[0], "title": hostil}]
    e = _export(body, src)
    data = build_docx(e, title=hostil, authors=[{"name": hostil, "affiliation": hostil, "email": hostil}],
                      abstract=hostil, body_markdown=body, scientific_format="ieee", date=hostil,
                      version=VERSION, draft=True)
    parts = _parts(data)
    for name, raw in parts.items():
        root = ET.fromstring(raw)                      # bien formado (si no, ParseError)
        assert b"\x00" not in raw and not re.search(rb"[\x01-\x08\x0b\x0c\x0e-\x1f]", raw)
        if name == "word/document.xml":
            tags = {el.tag.replace(W, "") for el in root.iter()}
            assert tags <= ALLOWED_TAGS, tags - ALLOWED_TAGS
    # El texto hostil es TEXTO: ningun elemento w:t contiene hijos y ninguno fue creado por el contenido.
    root = ET.fromstring(parts["word/document.xml"])
    assert all(len(t) == 0 for t in root.iter(f"{W}t"))
    # Rutas: el paquete tiene solo las partes fijas, ni una mas.
    assert set(parts) == {"[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml",
                          "word/_rels/document.xml.rels", "word/header1.xml", "docProps/core.xml",
                          "docProps/app.xml", "docProps/custom.xml"}


def test_la_estructura_no_depende_del_texto_hostil():
    """Mismo esqueleto con texto inocuo y con texto hostil: las mismas etiquetas, en el mismo orden."""
    def skeleton(txt):
        body = f"## {txt}\n\nHola {txt}.\n\n- {txt}\n\n## Referencias\n\n[1] {txt}\n"
        root = _doc(_docx(body, title=txt, abstract=txt, authors=[{"name": txt}], sources=[SOURCES[0]]))
        return [el.tag for el in root.iter() if el.tag != f"{W}t"]
    assert skeleton("texto") == skeleton("</w:t><w:p/><w:tbl>]]>&\x00<w:br/>")


@pytest.mark.asyncio
async def test_endpoint_con_titulo_y_cuerpo_hostiles(monkeypatch):
    hostil = "<w:p>&]]>\x00../x"
    body = f"## {hostil}\n\nTexto {hostil}\n"
    monkeypatch.setattr(_Report, "text_sha256", text_sha256(body))
    resp = await get_article_paper_docx("a1", ADMIN, _Session(_Article(body=body, title=hostil)))
    for raw in _parts(resp.body).values():
        ET.fromstring(raw)
    assert set(_parts(resp.body)) >= {"word/document.xml"} and not any(".." in n for n in _parts(resp.body))
    cd = resp.headers["content-disposition"]
    assert "\r" not in cd and "\n" not in cd and "/" not in cd.replace("attachment; filename=", "")
