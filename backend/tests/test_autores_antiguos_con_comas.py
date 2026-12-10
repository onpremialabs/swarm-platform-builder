"""Fuentes guardadas con los autores separados por comas: el PDF no compilaba."""
import pytest

from app.modules.agents.adapters.paper_latex import build_latex_export
from app.platform import latex_compile as lc
from app.platform.authors import split_authors

ANTIGUOS = "Pauli Virtanen, Ralf Gommers, Travis E. Oliphant, Stéfan J. van der Walt"
CON_MARCAS = "Pauli Virtanen1, Ralf Gommers2, *, Travis E. Oliphant3, 4, 5, Tyler"


def test_una_lista_separada_por_comas_se_reparte():
    assert split_authors(ANTIGUOS) == [
        "Pauli Virtanen", "Ralf Gommers", "Travis E. Oliphant", "Stéfan J. van der Walt"]


def test_las_marcas_de_afiliacion_no_son_autores():
    assert split_authors(CON_MARCAS) == ["Pauli Virtanen", "Ralf Gommers", "Travis E. Oliphant", "Tyler"]


def test_las_iniciales_siguen_con_su_apellido():
    assert split_authors("Smith, J., Doe, A. B.") == ["Smith, J.", "Doe, A. B."]


@pytest.mark.parametrize("texto, esperado", [
    ("Prince, Michael", ["Prince, Michael"]),
    ("Freeman, Scott; Eddy, Sarah L.", ["Freeman, Scott", "Eddy, Sarah L."]),
])
def test_el_formato_actual_no_cambia(texto, esperado):
    assert split_authors(texto) == esperado


def _export(autores):
    fuente = {"title": "Array programming", "authors": autores, "year": "2020",
              "doi": "10.1038/s41586-020-2649-2", "journal": "Nature"}
    return build_latex_export(title="T", authors=[], abstract="", body_markdown="## A\n\nTexto.",
                              scientific_format="apa", sources=[fuente])


def test_el_bib_separa_los_autores_con_and():
    assert "Pauli Virtanen and Ralf Gommers and" in _export(ANTIGUOS).bib


@pytest.mark.skipif(not lc.engine_status().available, reason="sin motor TeX")
@pytest.mark.parametrize("autores", [ANTIGUOS, CON_MARCAS])
def test_el_pdf_compila(autores):
    assert lc.compile_pdf(_export(autores)).startswith(b"%PDF")
