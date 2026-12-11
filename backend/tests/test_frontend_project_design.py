"""Interfaz del generador de proyectos (SPEC-045 / T33.8: AC12, AC13, AC18).

No hay tests de componente: la edición vive en `projectDesign.js` (pura, `node --test`) y aquí
se comprueba el cableado y que la interfaz tiene texto para todo lo que el catálogo y el
backend pueden pedir.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.platform.generator import get_catalog
from app.platform.generator.catalog import RISK_LEVELS
from app.platform.generator.designer import NEEDS
from app.platform.generator.risk import QUESTIONS

PLATAFORMA = Path(__file__).resolve().parents[2] / "frontend" / "src" / "platform"
COMPONENTES = PLATAFORMA / "components" / "generator"


def _txt(p: Path) -> str:
    return p.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="node no está instalado")
def test_logica_con_node():
    r = subprocess.run(["node", "--test", str(PLATAFORMA / "projectDesign.test.mjs")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("idioma", ["es", "en"])
def test_hay_texto_para_cada_control_riesgo_y_pregunta(idioma):
    textos = json.loads(_txt(PLATAFORMA / "i18n" / f"{idioma}.json"))["generator"]

    assert set(textos["control"]) == set(get_catalog().controls)
    assert set(textos["riskLevel"]) == set(RISK_LEVELS)
    assert set(textos["riskQuestion"]) == set(QUESTIONS)
    assert set(textos["need"]) == set(NEEDS)


def test_generar_solo_se_ofrece_si_el_backend_lo_permite():
    pagina = _txt(PLATAFORMA / "pages" / "ProjectSelectionPage.jsx")

    assert "user?.role === 'admin'" in pagina
    assert "f.project_generator === true" in pagina
    assert "onGenerate={canGenerate ?" in pagina


def test_aprobar_guarda_antes_lo_que_se_ve():
    revision = _txt(COMPONENTES / "DesignReview.jsx")

    assert revision.index("await save(latest.current)") < revision.index(
        "projectDesignsApi.approve(view.id)")
    assert "disabled={!validation.valid || approving}" in revision


def test_un_proyecto_generado_tiene_etiqueta_en_el_panel():
    assert "generated:           'dashboard.useCase.generated'" in _txt(
        PLATAFORMA / "pages" / "DashboardPage.jsx")
