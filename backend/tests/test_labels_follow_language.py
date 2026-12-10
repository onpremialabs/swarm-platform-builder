"""Los rótulos que pone la plataforma siguen el idioma del artículo, no el estilo de cita (#803)."""
import io
import zipfile

import pytest

from app.modules.agents.adapters import formateador
from app.modules.agents.adapters.docx_export import build_docx
from app.modules.agents.adapters.paper_latex import build_latex_export
from app.platform.publication_gate.structure import check_structure

SOURCE = {"doc_id": "d1", "title": "A title", "authors": "Smith, J.", "year": "2020",
          "journal": "Journal", "doi": "10.1000/x1", "url": "https://doi.org/10.1000/x1"}
BODY = ("## Introduction\n\nA claim [F1].\n\n## Methods\n\nText.\n\n## Results\n\nText.\n\n"
        "## Discussion\n\nText.\n")


async def _format(style, language):
    return (await formateador.run_formateador({
        "draft_text": BODY, "scientific_format": style, "sources": [dict(SOURCE)],
        "citation_map": {"F1": {"doc_id": "d1"}},
        "agent_settings": {"redactor": {"output_language": language}},
        "_log": lambda *a, **k: None,
    }))["formatted_text"]


@pytest.mark.asyncio
@pytest.mark.parametrize("style", ["apa", "vancouver", "ieee", "chicago"])
@pytest.mark.parametrize("language, heading", [("es", "## Referencias"), ("en", "## References")])
async def test_el_titulo_de_la_bibliografia_sigue_el_idioma(style, language, heading):
    assert f"\n{heading}\n" in await _format(style, language)


@pytest.mark.asyncio
async def test_un_paper_apa_en_ingles_cumple_la_estructura_de_la_compuerta():
    sections = ["introduction", "methods", "results", "discussion", "references"]
    english = {"introduction": ["Introduction"], "methods": ["Methods"], "results": ["Results"],
               "discussion": ["Discussion"], "references": ["References"]}
    result = check_structure(await _format("apa", "en"), sections, {"en": english})
    assert result.status.value == "passed", result.evidence


def _export(language, **kw):
    return build_latex_export(
        title="T", authors=[], abstract="Abstract text.", body_markdown="Claim [1].\n\n## References\n\n[1] a\n",
        scientific_format="apa", sources=[dict(SOURCE)], language=language, draft=True, **kw)


@pytest.mark.parametrize("language, watermark, other", [("es", "BORRADOR", "DRAFT"), ("en", "DRAFT", "BORRADOR")])
def test_la_marca_de_agua_del_tex_sigue_el_idioma(language, watermark, other):
    tex = _export(language).tex
    assert f"\\SetWatermarkText{{{watermark}}}" in tex
    assert f"\\SetWatermarkText{{{other}}}" not in tex


def test_en_ingles_las_marcas_de_no_verificada_van_en_ingles_aunque_el_estilo_sea_apa():
    tex = _export("en", unverified_indexes={1}).tex
    assert r"\textbf{[unverified]}" in tex and "sin verificar" not in tex
    assert r"\section*{References}" in tex


def _docx_text(language):
    export = _export(language, unverified_indexes={1})
    data = build_docx(export, title="T", authors=[], abstract="Abstract text.",
                      body_markdown="Claim (Smith, 2020).\n\n## References\n\nSmith, J. (2020).\n",
                      scientific_format="apa", version="0" * 64, draft=True)
    z = zipfile.ZipFile(io.BytesIO(data))
    return "".join(z.read(n).decode() for n in z.namelist())


def test_el_docx_en_ingles_no_lleva_rotulos_en_espanol():
    text = _docx_text("en")
    for expected in (">DRAFT<", ">Abstract<", "[unverified]", 'w:val="en-US"'):
        assert expected in text
    for spanish in ("BORRADOR", ">Resumen<", "sin verificar", "es-ES"):
        assert spanish not in text


def test_el_docx_en_espanol_conserva_los_suyos():
    text = _docx_text("es")
    for expected in (">BORRADOR<", ">Resumen<", "[sin verificar]", 'w:val="es-ES"'):
        assert expected in text
