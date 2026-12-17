"""SPEC-046 / T34.5: tipo de paper, componentes y oferta de candidatos en la interfaz."""
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"
PLATAFORMA = SRC / "platform"
PROYECTO = SRC / "projects" / "publicaciones"


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="node no disponible")
@pytest.mark.parametrize("prueba", [
    PLATAFORMA / "paperRun.test.mjs", PLATAFORMA / "lastRun.test.mjs", PROYECTO / "pipelineEvents.test.mjs",
], ids=lambda p: p.name)
def test_pruebas_de_node(prueba: Path):
    r = subprocess.run(["node", "--test", str(prueba)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


def test_el_selector_sale_de_lo_que_declara_el_proyecto_y_no_nombra_tipos():
    """Ni el modal ni sus ayudas nombran un tipo: los lee de `GET /flows/paper-types`."""
    fuentes = [
        _leer(PLATAFORMA / "paperRun.js"),
        _leer(PLATAFORMA / "components" / "flow" / "RunPaperFields.jsx"),
        _leer(PLATAFORMA / "pages" / "FlowDesignerPage.jsx"),
    ]
    for texto in fuentes:
        for tipo in ("design_proposal", "system_description", "empirical"):
            assert tipo not in texto, tipo
    assert "flowsApi.paperTypes()" in fuentes[2]


def test_lo_que_exige_el_tipo_se_comprueba_antes_de_crear_el_articulo():
    """AC8: pedir la lista antes de lanzar. `target.create` crea el artículo; va después."""
    texto = _leer(PLATAFORMA / "pages" / "FlowDesignerPage.jsx")
    assert texto.index("paperRunProblem(") < texto.index("target.create(")


def test_la_ejecucion_manda_el_tipo_y_los_componentes():
    for pagina in ("ExecutionPage.jsx", "TraceabilityPage.jsx"):
        texto = _leer(PROYECTO / "pages" / pagina)
        assert "paperRunFields(location.state)" in texto and "...paperFields" in texto, pagina
        assert "runErrorCode(" in texto, f"{pagina}: un 422 de tipo o lista no se explica"
    assert "paperRunRequest(" in _leer(PLATAFORMA / "pages" / "FlowDesignerPage.jsx")


def test_toda_pantalla_con_stream_trata_el_aviso_de_cobertura():
    """Misma lección que T22.12: dos pantallas, dos manejadores SSE, y una se queda atrás."""
    paginas = [p for p in SRC.rglob("*.jsx") if "new EventSource(" in _leer(p)]
    assert {p.name for p in paginas} >= {"ExecutionPage.jsx", "TraceabilityPage.jsx"}
    for pagina in paginas:
        texto = _leer(pagina)
        assert "isCoverageGapEvent(" in texto, f"{pagina.name} ignora `coverage_gap`"
        assert "<CoverageGapPanel" in texto, f"{pagina.name} no pinta la oferta"
        assert "setCoverageGaps([])" in texto, f"{pagina.name}: una reejecución arrastra secciones viejas"


def test_la_oferta_no_acepta_ni_cita_nada_por_su_cuenta():
    """AC10: el panel busca solo cuando la persona pulsa, y no cura ni acepta candidatos."""
    texto = _leer(PROYECTO / "components" / "CoverageGapPanel.jsx")
    assert "curateLibraryRecord" not in texto
    assert "searchLibrary(" in texto
    assert "onClick={() => search(item)}" in texto
    # no hay búsqueda automática al montar
    assert "useEffect(() => { search" not in texto
