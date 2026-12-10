"""#782: en estilos numericos, la bibliografia compilada usa el mismo numero que el texto.

El texto cita con el numero ``n`` que asigno el Formateador; ``unsrtnat`` numeraba por orden de
aparicion y sin dejar hueco por las referencias omitidas, asi que «[3]» podia ser otra fuente.
"""
import re
import shutil
import subprocess

import pytest

from app.modules.agents.adapters.paper_latex import build_latex_export
from app.platform import latex_compile as lc
from app.platform.projects import loader

NUMERICOS = ["ieee", "vancouver", "nature"]
TITULOS = {1: "Alfa", 2: "Beta", 3: "Gamma", 4: "Delta"}
APELLIDOS = {1: "Zeta", 2: "Yota", 3: "Xi", 4: "Omega"}
FUENTES = [{"title": t, "authors": f"{APELLIDOS[n]}, A.", "year": "2020", "journal": "Revista",
            "doi": f"10.1/{n}", "url": f"https://doi.org/10.1/{n}"} for n, t in TITULOS.items()]
CITAS = {"ieee": "[{}]", "vancouver": "({})", "nature": "{}"}
SUPER = {1: "¹", 2: "²", 3: "³", 4: "⁴"}


def _exportar(style, sin_verificar=(), template="generic"):
    def cita(n):
        return CITAS[style].format(SUPER[n] if style == "nature" else n)

    # Se citan en orden distinto al de su numero: es lo que destapaba el fallo.
    cuerpo = (f"## Texto\n\nGamma {cita(3)}. Delta {cita(4)}. Alfa {cita(1)}. Beta {cita(2)}.\n\n"
              "## Referencias\n\nx\n")
    return build_latex_export(title="Prueba", authors=[], abstract="", body_markdown=cuerpo,
                              scientific_format=style, sources=FUENTES, date="2026-12-10",
                              template=template, unverified_indexes=set(sin_verificar), language="es")


@pytest.mark.parametrize("style", NUMERICOS)
def test_cada_entrada_fija_su_numero_y_las_omitidas_dejan_hueco(style):
    tex = _exportar(style, sin_verificar={2}).tex
    fijados = dict(re.findall(r"\\@namedef\{platform@num@(ref\d)\}\{(\d)\}", tex))
    assert fijados == {"ref1": "1", "ref3": "3", "ref4": "4"}
    # La lista en orden de numero va antes de la primera cita del texto.
    assert tex.index(r"\nocite{ref1,ref3,ref4}") < tex.index(r"\citeas{ref3}")


@pytest.mark.parametrize("style", ["apa", "chicago", "acl"])
def test_los_estilos_autor_ano_no_cambian(style):
    tex = build_latex_export(title="Prueba", authors=[], abstract="", body_markdown="## Texto\n\nHola.\n",
                             scientific_format=style, sources=FUENTES).tex
    assert "platform@num@" not in tex
    assert r"\makeatletter" not in tex


@pytest.mark.skipif(not (shutil.which("pdflatex") and shutil.which("bibtex") and shutil.which("pdftotext")),
                    reason="No hay motor TeX o pdftotext en PATH: la compilacion real no se ejecuta aqui")
@pytest.mark.parametrize("style,plantilla", [(s, "generic") for s in NUMERICOS] + [("ieee", "two-column")])
def test_la_bibliografia_compilada_usa_el_numero_del_texto(tmp_path, style, plantilla):
    if plantilla != "generic":
        catalogo = loader.load("paper-cientifico").output.templates
        plantilla = next(t for t in catalogo if t.id == plantilla)
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(lc.compile_pdf(_exportar(style, sin_verificar={2}, template=plantilla), timeout=200))
    texto = subprocess.run(["pdftotext", "-raw", "-enc", "UTF-8", str(pdf), "-"],
                           capture_output=True, check=True).stdout.decode("utf-8", "replace")
    entradas = re.findall(r"^\[(\d)\][^\n]*?(Zeta|Yota|Xi|Omega)", texto, re.M)
    # 1, 3 y 4 verificadas en la bibliografia; la 2 aparte, en «sin verificar», con su numero.
    assert entradas[:3] == [("1", "Zeta"), ("3", "Xi"), ("4", "Omega")], texto
    assert len(re.findall(r"^\[2\]", texto, re.M)) == 1, texto
