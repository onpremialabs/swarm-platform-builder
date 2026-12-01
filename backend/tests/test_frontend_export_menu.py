"""SPEC-039 AC1, AC2 / T27.7 — el menú «Exportar» unifica la tarjeta «Descargas» de SPEC-044.

No hay test runner de frontend (ver `test_frontend_layers.py`): la lógica pura del menú
(`exportMenu.js`) se prueba con `node --test` y el resto son comprobaciones estructurales que
cruzan el JSX y los catálogos con el contrato del backend. Que el menú se vea y se maneje bien
(teclado, foco, ambos temas e idiomas) es una comprobación manual en el navegador.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PROYECTO = REPO / "frontend" / "src" / "projects" / "alejandria-magazine"
BACKEND_ARTICLES = REPO / "backend" / "app" / "routers" / "articles.py"


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="node no disponible")
def test_la_logica_del_menu_con_node():
    r = subprocess.run(["node", "--test", str(PROYECTO / "exportMenu.test.mjs")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


def test_el_detalle_usa_el_menu_y_no_conserva_la_tarjeta_descargas():
    detalle = _leer(PROYECTO / "pages" / "ArticleDetailPage.jsx")
    assert "<ExportMenu" in detalle
    for resto in ("exportsInfo", "cargarDescargas", "handleDownload", "detail.exportsTitle", "downloadExport"):
        assert resto not in detalle, f"queda rastro de la tarjeta antigua: {resto}"


def test_hay_un_solo_flujo_de_descarga_y_pasa_por_el_cliente():
    menu = _leer(PROYECTO / "components" / "ExportMenu.jsx")
    assert "articlesApi.downloadExport(" in menu
    assert "createObjectURL" not in menu and "<a href=\"/api" not in menu
    cliente = _leer(PROYECTO / "api" / "articles.js")
    assert cliente.count("createObjectURL") == 1


def test_los_formatos_del_menu_son_rutas_que_existen_en_el_backend():
    backend = _leer(BACKEND_ARTICLES)
    modulo = _leer(PROYECTO / "exportMenu.js")
    rutas = re.findall(r"path: '(paper\.[a-z.]+)'", modulo)
    assert {"paper.zip", "paper.tex", "paper.bib", "paper.csl.json", "paper.pdf", "paper.docx"} == set(rutas)
    for ruta in rutas:
        assert f'"/{{article_id}}/{ruta}"' in backend, ruta
    # Las cabeceras de aviso que lee el cliente son las que emite el backend.
    for cabecera in ("X-Docx-Figures-Omitted", "X-Export-Omitted-References"):
        assert cabecera in backend and cabecera.lower() in modulo


def test_el_menu_es_accesible_por_construccion():
    menu = _leer(PROYECTO / "components" / "ExportMenu.jsx")
    for pieza in ("aria-haspopup", "aria-expanded", "aria-controls", "'Escape'", "mousedown", "triggerRef.current?.focus()",
                  "'ArrowDown'", "rel=\"noopener noreferrer\""):
        assert pieza in menu, pieza


def test_el_menu_vive_en_el_proyecto_y_no_en_la_plataforma():
    assert not list((REPO / "frontend" / "src" / "platform").rglob("ExportMenu*"))
    assert "projects/" not in " ".join(re.findall(r"from '([^']+)'", _leer(PROYECTO / "exportMenu.js")))


def test_los_catalogos_no_conservan_claves_de_la_tarjeta_antigua():
    for idioma in ("es", "en"):
        cat = _leer(PROYECTO / "i18n" / f"{idioma}.json")
        for clave in ("exportsTitle", "downloadTex", "downloadBib", "downloadPdf\"", "downloadTexDraft", "downloadPdfAria"):
            assert f'"{clave.rstrip(chr(34))}"' not in cat, (idioma, clave)
        assert '"exportMenu"' in cat and '"exportFormat"' in cat
