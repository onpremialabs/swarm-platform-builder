"""Contrato de autores unico (#759): «;» entre autores, «A and B» en el .bib, y el 422 con el motivo real."""
import shutil
from types import SimpleNamespace

import pytest

from app.modules.agents.adapters.investigador import _autores
from app.modules.agents.adapters.paper_latex import build_latex_export, references_to_bibtex
from app.platform import latex_compile as lc
from app.platform.authors import join_authors, split_authors

AUTORES = ["Freeman, Scott", "Eddy, Sarah L.", "McDonough, Miles"]


def _src(**kw):
    s = {"doc_id": 1, "title": "Active learning", "authors": join_authors(AUTORES), "year": "2014",
         "journal": "PNAS", "url": "https://example.org/1"}
    s.update(kw)
    return s


def test_investigador_entrega_autores_separados_por_punto_y_coma():
    doc = SimpleNamespace(authors=AUTORES + ["  "])
    assert _autores(doc) == "Freeman, Scott; Eddy, Sarah L.; McDonough, Miles"
    assert _autores(SimpleNamespace(authors=None)) == ""


def test_join_y_split_son_inversos():
    assert split_authors(join_authors(AUTORES)) == AUTORES


def test_bib_une_con_and_y_no_deja_comas_de_mas():
    bib = references_to_bibtex([_src()])
    assert "author = {Freeman, Scott and Eddy, Sarah L. and McDonough, Miles}" in bib


def test_referencia_omitida_del_paper_separa_sin_ambiguedad():
    ex = build_latex_export(title="T", authors=[], abstract="", body_markdown="Texto [1].",
                            scientific_format="ieee", sources=[_src()], unverified_indexes={1})
    assert "Freeman, Scott; Eddy, Sarah L.; McDonough, Miles" in ex.tex


def test_resumen_de_bibtex_incluye_el_mensaje_real():
    blg = ("This is BibTeX, Version 0.99e\nThe top-level auxiliary file: a.aux\n"
           "The style file: unsrtnat.bst\nDatabase file #1: references.bib\n"
           'Too many commas in name 1 of "Freeman, Scott, Eddy" for entry ref2\n'
           "while executing---line 1233 of file unsrtnat.bst\nWarning--empty journal in ref2\n"
           "You've used 1 entry,\n(There was 1 error message)\n")
    msg = lc.summarize_bibtex_log(blg)
    assert "Too many commas in name 1" in msg and "ref2" in msg
    assert "sin mensaje" not in msg


@pytest.mark.skipif(not (shutil.which("pdflatex") and shutil.which("bibtex")),
                    reason="No hay motor TeX en PATH")
def test_compilacion_real_con_fuente_de_varios_autores():
    ex = build_latex_export(title="Prueba", authors=[{"name": "A. Autor"}], abstract="Resumen.",
                            body_markdown="## 1. Introduccion\n\nTexto [1].\n", scientific_format="ieee",
                            sources=[_src()], date="2026-12-01", template="generic")
    assert lc.compile_pdf(ex).startswith(b"%PDF")


@pytest.mark.skipif(not (shutil.which("pdflatex") and shutil.which("bibtex")),
                    reason="No hay motor TeX en PATH")
def test_compilacion_real_con_bib_roto_informa_el_error_de_bibtex():
    ex = build_latex_export(title="Prueba", authors=[{"name": "A. Autor"}], abstract="Resumen.",
                            body_markdown="## 1. Introduccion\n\nTexto [1].\n", scientific_format="ieee",
                            sources=[_src(authors="Freeman, Scott, Eddy, Sarah L., McDonough, Miles")],
                            date="2026-12-01", template="generic")
    ex.bib = ex.bib.replace("Freeman, Scott and Eddy, Sarah L. and McDonough, Miles",
                            "Freeman, Scott, Eddy, Sarah L., McDonough, Miles")
    with pytest.raises(lc.PdfCompileError) as e:
        lc.compile_pdf(ex)
    assert "Too many commas" in str(e.value)
