"""Bloque `output:` de template.yaml (SPEC-044 / T32.5, AC12): se valida al cargar el proyecto."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.platform.projects import loader  # noqa: E402
from app.platform.projects.output import OutputConfig, OutputConfigError, parse_output  # noqa: E402
from tests.test_project_template import _escribir_proyecto, _plantilla_minima  # noqa: E402


def _cargar(tmp_path, **extra):
    plantilla = _plantilla_minima()
    plantilla.update(extra)
    return loader.load_from(_escribir_proyecto(tmp_path, plantilla))


def test_un_bloque_valido_se_carga(tmp_path):
    p = _cargar(tmp_path, output={"formats": ["html", "latex"], "template": "generic"})
    assert p.output == OutputConfig(formats=("html", "latex"), template="generic")


def test_sin_bloque_solo_html(tmp_path):
    p = _cargar(tmp_path)
    assert p.output.formats == ("html",)
    assert p.output.template == "generic"


def test_formatos_duplicados_se_normalizan():
    assert parse_output({"formats": ["latex", "LaTeX", "html"]}).formats == ("latex", "html")


def test_docx_es_valido_desde_t27_3(tmp_path):
    # SPEC-039/T27.3: `docx` es un formato propio de `output.formats` (no derivado de `latex`).
    p = _cargar(tmp_path, output={"formats": ["html", "docx"]})
    assert p.output.formats == ("html", "docx")


def test_pdf_es_valido_desde_t32_6(tmp_path):
    # T32.6 (ADR-0014): `pdf` deja de estar reservado. Antes de #701 este caso exigía un
    # TemplateError «aún no está disponible»; ahora el formato carga. Que haya o no motor TeX se
    # decide en tiempo de ejecución (platform/latex_compile.py), no al cargar el proyecto.
    p = _cargar(tmp_path, output={"formats": ["html", "pdf"]})
    assert p.output.formats == ("html", "pdf")


@pytest.mark.parametrize("bloque, fragmento", [
    ({"template": "fancy"}, "plantilla desconocida 'fancy'"),
    ({"formats": ["odt"]}, "formato desconocido 'odt'"),
    ({"formatos": ["html"]}, "claves que no se reconocen: formatos"),
    ({"formats": []}, "no puede estar vacía"),
    ({"formats": "html"}, "debe ser una lista"),
    ({"formats": [1]}, "solo admite textos"),
    ({"template": 3}, "debe ser un texto"),
    ("html", "debe ser un mapa"),
    (["html"], "debe ser un mapa"),
])
def test_valores_invalidos_fallan_al_cargar(tmp_path, bloque, fragmento):
    with pytest.raises(loader.TemplateError, match=fragmento):
        _cargar(tmp_path, output=bloque)


def test_parse_directo_lanza_output_config_error():
    with pytest.raises(OutputConfigError):
        parse_output({"template": "otra"})


def test_alejandria_declara_html_latex_y_docx():
    p = loader.load_from(loader.PROJECTS_ROOT / "alejandria-magazine")
    assert p.output.formats == ("html", "latex", "docx")
    assert p.output.template == "generic"
