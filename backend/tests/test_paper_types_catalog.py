"""SPEC-046 / T34.5: la interfaz lee los tipos de paper del proyecto, no los cablea."""
import os
import tempfile
from pathlib import Path
from uuid import uuid4

os.environ["DATABASE_URL"] = (
    "sqlite+aiosqlite:///" + (Path(tempfile.gettempdir()) / f"paper-types-{os.getpid()}.db").as_posix()
)

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.core.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.agent_run import MAX_COMPONENT_NAME, MAX_COMPONENTS, RunComponent  # noqa: E402
from app.modules.agents.domain import pipeline_templates  # noqa: E402
from app.platform import paper_run  # noqa: E402
from app.platform.projects.resolution import DEFAULT_SLUG  # noqa: E402
from app.routers.auth import get_current_user  # noqa: E402

# El proyecto por defecto (Publicaciones) no declara tipos; Paper científico sí.
CON_TIPOS = "paper-cientifico"
TIPOS = pipeline_templates.package(CON_TIPOS).paper_types


@pytest_asyncio.fixture
async def client():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    app.dependency_overrides[get_current_user] = lambda: {"user_id": str(uuid4()), "role": "admin"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        await engine.dispose()


def test_sin_paper_types_no_hay_tipos():
    assert paper_run.catalog(None)["types"] == []
    assert paper_run.catalog(None)["default"] is None


def test_el_catalogo_sale_de_la_plantilla_y_repite_las_reglas_de_la_ejecucion():
    cat = paper_run.catalog(TIPOS)
    assert cat["default"] == TIPOS.default
    assert [t["id"] for t in cat["types"]] == [t.id for t in TIPOS.types]
    for entrada, tipo in zip(cat["types"], TIPOS.types):
        assert entrada["name"] == tipo.name
        assert entrada["requires_components"] is tipo.requires_components
        # mismo criterio que `resolve`: solo el tipo por defecto corre sin descripción
        assert entrada["requires_description"] is (tipo.id != TIPOS.default)


def test_los_limites_son_los_de_la_peticion():
    cat = paper_run.catalog(None)
    assert (cat["max_components"], cat["max_component_name"]) == (MAX_COMPONENTS, MAX_COMPONENT_NAME)
    assert RunComponent(name="x" * MAX_COMPONENT_NAME).name
    with pytest.raises(ValueError):
        RunComponent(name="x" * (MAX_COMPONENT_NAME + 1))


@pytest.mark.asyncio
async def test_el_endpoint_sirve_el_catalogo_del_proyecto_activo(client, monkeypatch):
    async def _slug(session, project_id):
        return CON_TIPOS
    monkeypatch.setattr("app.routers.flows.slug_for_project", _slug)
    resp = await client.get("/api/v1/flows/paper-types")
    assert resp.status_code == 200
    cuerpo = resp.json()
    assert cuerpo == paper_run.catalog(TIPOS)
    assert any(t["requires_components"] for t in cuerpo["types"])


@pytest.mark.asyncio
async def test_un_proyecto_sin_tipos_responde_lista_vacia(client):
    # Sin cabecera, o con una inválida, vale el proyecto por defecto: Publicaciones.
    for headers in ({}, {"X-Project-Id": "no-es-un-uuid"}):
        resp = await client.get("/api/v1/flows/paper-types", headers=headers)
        assert resp.status_code == 200
        assert resp.json() == paper_run.catalog(pipeline_templates.package(DEFAULT_SLUG).paper_types)
        assert resp.json()["types"] == []
