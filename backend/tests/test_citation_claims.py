"""#777: las afirmaciones del mapa de citas son frases del cuerpo, enteras."""
import pytest

from app.platform import citations as c
from app.platform.publication_gate.citation_support import check_citation_support

FRAGS = [
    {"doc_id": "d1", "chunk_index": 0, "text": "NumPy provides arrays.", "filename": "a.pdf"},
    {"doc_id": "d2", "chunk_index": 0, "text": "SciPy provides algorithms.", "filename": "b.pdf"},
]
MAPA = c.assign_cite_ids(FRAGS)

CON_REFERENCIAS = (
    "## Introducción\n\nNumPy aporta matrices [F1].\n\n"
    "## Referencias\n\n"
    "[F1] Harris et al. (2020). Array programming with NumPy.\n\n"
    "[F2] Virtanen et al. (2020). SciPy 1.0.\n"
)


@pytest.mark.parametrize("cabecera", ["## Referencias", "**Referencias:**", "## References"])
def test_la_lista_de_referencias_no_genera_citas(cabecera):
    out = c.extract_citations(CON_REFERENCIAS.replace("## Referencias", cabecera), MAPA)
    assert [(x["cite_id"], x["claim"]) for x in out["citations"]] == [("F1", "NumPy aporta matrices.")]
    assert out["valid_citations"] == 1


def test_lo_que_va_despues_de_las_referencias_se_lee():
    out = c.extract_citations(CON_REFERENCIAS + "\n## Apéndice\n\nSciPy aporta algoritmos [F2].\n", MAPA)
    assert [x["cite_id"] for x in out["citations"]] == ["F1", "F2"]


def test_la_huella_sigue_siendo_la_del_texto_completo():
    assert c.extract_citations(CON_REFERENCIAS, MAPA)["text_hash"] == c.text_hash(CON_REFERENCIAS)


def test_la_compuerta_no_exige_mapa_para_los_marcadores_de_la_lista():
    filas = [{"citation_key": "F1", "claim_index": 0, "claim": "NumPy provides arrays",
              "doc_id": "d1", "excerpt": "NumPy provides arrays."}]
    resultado = check_citation_support(CON_REFERENCIAS, filas)
    assert not [e for e in resultado.evidence if e["reason"] == "unmapped"]


@pytest.mark.parametrize("frase", [
    "Como muestran Harris et al. (2020), NumPy aporta matrices",
    "Según Harris et al. y otros, NumPy aporta matrices",
    "Las bibliotecas, p. ej. NumPy, aportan matrices",
    "Several libraries, e.g. NumPy, provide arrays",
    "Una biblioteca, i.e. NumPy, aporta matrices",
    "La Fig. 2 muestra que NumPy aporta matrices",
    "NumPy vs. SciPy aportan cosas distintas",
])
def test_una_abreviatura_no_parte_la_afirmacion(frase):
    out = c.extract_citations(f"Contexto previo. {frase} [F1].", MAPA)
    assert [x["claim"] for x in out["citations"]] == [f"{frase}."]


def test_et_al_al_final_de_una_frase_si_la_cierra():
    out = c.extract_citations("Lo propusieron Harris et al. SciPy aporta algoritmos [F2].", MAPA)
    assert [x["claim"] for x in out["citations"]] == ["SciPy aporta algoritmos."]


def test_un_salto_de_parrafo_corta_aunque_haya_abreviatura():
    out = c.extract_citations("Lo propusieron Harris et al.\n\nademás hay algoritmos [F2].", MAPA)
    assert [x["claim"] for x in out["citations"]] == ["además hay algoritmos."]
