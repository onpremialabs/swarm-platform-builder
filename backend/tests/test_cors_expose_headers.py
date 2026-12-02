"""CORS: las cabeceras de descarga que lee el cliente tienen que estar expuestas.

Con la API en otro origen (``VITE_API_URL``) el navegador solo deja leer a JavaScript las
cabeceras «seguras» salvo que el servidor las exponga con ``Access-Control-Expose-Headers``.
Sin eso, el menú «Exportar» (T27.7) no veía ``Content-Disposition`` —el fichero caía a
``articulo.<ext>``— ni los avisos ``X-*`` de la descarga. Estos tests lo fijan contra la app
real, y comprueban que cada cabecera que lee el cliente sigue en la lista.
"""
import re
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app import main as app_main

REPO = Path(__file__).resolve().parents[2]
EXPORT_MENU_JS = REPO / "frontend" / "src" / "projects" / "alejandria-magazine" / "exportMenu.js"
ARTICLES_API_JS = REPO / "frontend" / "src" / "projects" / "alejandria-magazine" / "api" / "articles.js"
ARTICLES_PY = REPO / "backend" / "app" / "routers" / "articles.py"


def _exposed(headers) -> set[str]:
    raw = headers.get("access-control-expose-headers", "")
    return {h.strip().lower() for h in raw.split(",") if h.strip()}


@pytest.mark.asyncio
async def test_la_app_real_expone_las_cabeceras_de_descarga():
    origin = app_main._allowed_origins[0]
    transport = ASGITransport(app=app_main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/health", headers={"Origin": origin})

    assert resp.headers.get("access-control-allow-origin") == origin
    exposed = _exposed(resp.headers)
    for header in app_main._EXPOSED_HEADERS:
        assert header.lower() in exposed, f"{header} no se expone al navegador"


def test_cada_cabecera_que_lee_el_cliente_esta_expuesta():
    """El cliente lee estas cabeceras de la descarga; si alguien añade otra, falla aquí."""
    leidas = {m.lower() for m in re.findall(r"'(x-[a-z-]+)'", EXPORT_MENU_JS.read_text(encoding="utf-8"), re.I)}
    leidas.add("content-disposition")  # la lee downloadExport para el nombre del fichero
    assert "content-disposition" in ARTICLES_API_JS.read_text(encoding="utf-8").lower()
    expuestas = {h.lower() for h in app_main._EXPOSED_HEADERS}
    assert leidas <= expuestas, f"el cliente lee cabeceras no expuestas: {sorted(leidas - expuestas)}"


def test_las_cabeceras_de_aviso_que_envia_el_backend_estan_expuestas():
    """Toda cabecera ``X-Export-*`` / ``X-*-Omitted`` del router de artículos llega al cliente."""
    enviadas = {
        h.lower()
        for h in re.findall(r'"(X-[A-Za-z-]+)"', ARTICLES_PY.read_text(encoding="utf-8"))
        if h.lower() not in {"x-content-type-options"}
    }
    expuestas = {h.lower() for h in app_main._EXPOSED_HEADERS}
    assert enviadas <= expuestas, f"cabeceras enviadas pero no expuestas: {sorted(enviadas - expuestas)}"


def test_no_se_expone_nada_sensible():
    """La lista es corta y explícita: nada de comodines ni de cabeceras de autenticación."""
    assert "*" not in app_main._EXPOSED_HEADERS
    for header in app_main._EXPOSED_HEADERS:
        assert header.lower() not in {"authorization", "set-cookie", "cookie"}
