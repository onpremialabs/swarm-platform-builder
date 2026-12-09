"""#739 — las citas [F#] no deben llegar sin convertir cuando la ficha no trae autores/año."""
import pytest

from app.modules.agents.adapters import formateador
from app.modules.agents.adapters.doc_metadata import extract_doc_metadata, labeled_metadata
from app.platform.publication_gate import CriterionStatus
from app.platform.publication_gate.placeholders import check_placeholders

TEXTO_ROTULADO = "Estudio sobre dieta\nAutor: Soto. Anio: 2024\nContenido del documento."


def test_extrae_autor_y_anio_rotulados():
    assert labeled_metadata("Autor: Soto. Anio: 2024") == {"authors": "Soto", "year": "2024"}
    assert labeled_metadata("Autores: Ruiz M, Pérez A\nAño: 2021") == {
        "authors": "Ruiz M, Pérez A", "year": "2021"}
    assert labeled_metadata("Sin rótulos aquí") == {"authors": "", "year": ""}


def test_extract_doc_metadata_completa_autores_y_anio():
    meta = extract_doc_metadata("doc.txt", b"", TEXTO_ROTULADO)
    assert meta["authors"] == "Soto" and meta["year"] == "2024"


def _estado(authors, year):
    fuente = {"doc_id": "d1", "title": "Efecto de la dieta", "authors": authors, "year": year,
              "journal": "Diabetes Care", "url": "https://doi.org/10.1/a", "doi": "10.1/a"}
    return {"draft_text": "# Intro\n\nLa HbA1c bajó [F1].\n", "scientific_format": "apa",
            "sources": [fuente], "citation_map": {"F1": {"doc_id": "d1"}}, "agent_settings": {},
            "_log": lambda *a, **k: None}


@pytest.mark.asyncio
async def test_fuente_con_autores_convierte_la_cita():
    res = await formateador.run_formateador(_estado("Soto", "2024"))
    assert "[F1]" not in res["formatted_text"]


@pytest.mark.asyncio
async def test_fuente_sin_autores_deja_el_marcador_y_la_compuerta_bloquea():
    res = await formateador.run_formateador(_estado("", ""))
    assert "[F1]" in res["formatted_text"]
    r = check_placeholders(res["formatted_text"])
    assert r.status is CriterionStatus.FAILED and r.blocking
    assert r.evidence[0]["found"] == "[F1]"


def test_compuerta_bloquea_marcadores_multiples_y_respeta_codigo():
    assert check_placeholders("Dato [F1, F3].").status is CriterionStatus.FAILED
    assert check_placeholders("Marcador `[F1]` citado en código.").status is CriterionStatus.PASSED
