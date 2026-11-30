"""Pantalla «Plan de redacción» (SPEC-043 / T31.7).

No hay tests de componente en el repo: la lógica de la pantalla vive en `planModel.js`
(pura, probada con `node --test`) y aquí se comprueba el cableado que un test de
componente habría cubierto: la ruta, el registro del proyecto y que el cliente use los
contratos reales de los endpoints.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "frontend" / "src"
PLATAFORMA = SRC / "platform"


def _txt(p: Path) -> str:
    return p.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="node no está instalado")
def test_logica_de_la_pantalla_con_node():
    r = subprocess.run(["node", "--test", str(PLATAFORMA / "planModel.test.mjs")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


def test_la_ruta_y_los_registros_del_proyecto_estan_cableados():
    app = _txt(SRC / "App.jsx")
    assert re.search(r'path="articles/:id/plan"\s+element=\{<PlanPage', app)
    main = _txt(SRC / "main.jsx")
    assert "setPlanRoutes(PLAN_ROUTES)" in main
    cat = _txt(SRC / "projects" / "alejandria-magazine" / "catalog.jsx")
    assert "export const PLAN_ROUTES" in cat


def test_la_pantalla_no_conoce_rutas_ni_agentes_del_proyecto():
    pagina = _txt(PLATAFORMA / "pages" / "PlanPage.jsx")
    assert "/dashboard/execution" not in pagina and "/dashboard/articles/" not in pagina
    assert "planRoutes()" in pagina


def test_el_cliente_usa_los_endpoints_del_backend():
    api = _txt(PLATAFORMA / "api" / "plans.js")
    agentes = _txt(REPO / "backend" / "app" / "routers" / "agents.py")
    for ruta in ("/context/turns", "/plan/{plan_id}/approve", "/plan/explain", "/plan/{plan_id}", "/plan"):
        assert f'"/{{article_id}}{ruta}"' in agentes, ruta
    assert "/context/turns" in api and "/plan/${planId}/approve" in api and "/plan/explain" in api
    # La traza unificada se compone en el cliente: nada escribe en agent_run_steps.
    assert "composeTrace" in api and "agent_run_steps" not in api


def test_el_lanzamiento_envia_plan_id_y_trata_el_409_con_motivos():
    ejec = _txt(SRC / "projects" / "alejandria-magazine" / "pages" / "ExecutionPage.jsx")
    assert "plan_id: planId" in ejec
    assert "detail?.reasons" in ejec and "launchDenied" in ejec
