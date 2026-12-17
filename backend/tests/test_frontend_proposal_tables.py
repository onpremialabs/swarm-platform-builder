"""SPEC-046 / T34.8 — la revisión de tablas de la interfaz y el contrato con el backend.

No hay test runner de componentes: la lógica pura (`proposalTables.js`) se prueba con `node --test`
y el resto son comprobaciones estructurales que cruzan el JSX y los catálogos con los códigos del
backend. Que el panel se vea y se maneje bien (ambos temas e idiomas) es una comprobación manual
en el navegador.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.platform import proposal_tables as pt

REPO = Path(__file__).resolve().parents[2]
PROYECTO = REPO / "frontend" / "src" / "projects" / "publicaciones"
PLATAFORMA = REPO / "frontend" / "src" / "platform"


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def _catalogo(idioma: str) -> dict:
    return json.loads(_leer(PROYECTO / "i18n" / f"{idioma}.json"))


@pytest.mark.skipif(shutil.which("node") is None, reason="node no disponible")
def test_la_logica_de_la_revision_con_node():
    r = subprocess.run(["node", "--test", str(PROYECTO / "proposalTables.test.mjs")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("idioma", ["es", "en"])
def test_cada_problema_y_error_del_backend_tiene_mensaje(idioma):
    textos = _catalogo(idioma)["proposalTables"]
    for problema in (pt.RAGGED, pt.UNSUPPORTED_LATEX, pt.EMPTY, pt.CELL_TOO_LONG, pt.TOO_LARGE):
        assert textos["problems"][problema], problema
    for codigo in ("too_many_tables", "too_many_cells"):
        assert textos["problem"][codigo]
    claves = set(re.findall(r"'(table_[a-z_]+)'", _leer(PROYECTO / "components" / "ProposalTablesPanel.jsx")))
    assert claves and claves <= set(textos["errors"]), claves - set(textos["errors"])
    for codigo in ("too_many_tables", "too_many_cells"):
        assert _catalogo(idioma)["execution"]["paperRunError"][codigo]


def test_los_codigos_de_tabla_que_manda_el_backend_los_explica_la_interfaz():
    panel = _leer(PROYECTO / "components" / "ProposalTablesPanel.jsx")
    for codigo in ("table_unreadable", "table_not_found", "table_invalid",
                   *(f"table_{p}" for p in (pt.RAGGED, pt.EMPTY, pt.CELL_TOO_LONG, pt.TOO_LARGE))):
        assert f"'{codigo}'" in panel
    run = _leer(PLATAFORMA / "paperRun.js")
    assert "'too_many_tables'" in run and "'too_many_cells'" in run


def test_las_rutas_que_llama_la_interfaz_existen_en_el_backend():
    cliente = _leer(PROYECTO / "api" / "articles.js")
    backend = _leer(REPO / "backend" / "app" / "routers" / "articles.py")
    for ruta in ("/proposal/tables", "/proposal/tables/{table_id}", "/proposal/tables/discard"):
        assert ruta in backend, ruta
    assert "/proposal/tables`" in cliente and "/proposal/tables/${tableId}`" in cliente
    assert "/proposal/tables/discard`" in cliente


def test_el_panel_cuelga_de_la_pagina_del_articulo_y_la_plataforma_no_lo_importa():
    pagina = _leer(PROYECTO / "pages" / "ArticleDetailPage.jsx")
    assert "<ProposalTablesPanel" in pagina and "onChange={setProposalInfo}" in pagina
    for f in PLATAFORMA.rglob("*.js*"):
        assert "ProposalTablesPanel" not in _leer(f), f


def test_el_panel_no_pinta_colores_ni_cadenas_a_mano():
    panel = _leer(PROYECTO / "components" / "ProposalTablesPanel.jsx")
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", panel)
